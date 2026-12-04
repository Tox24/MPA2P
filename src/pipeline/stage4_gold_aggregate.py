"""Stage 4: Level-2 Gold category x horizon aggregation and result export."""

from __future__ import annotations

import argparse
import csv
import json
import time
from pathlib import Path
from typing import Any

from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

from src.pipeline.common import (
    TABLE_GOLD_CATEGORY_SUMMARY,
    TABLE_GOLD_MARKET_ACCURACY,
    build_spark_session,
    build_stage_telemetry,
    ensure_namespaces,
    get_latest_snapshot_id,
    get_scale_window,
    write_stage_telemetry,
)


def _export_category_csv(rows: list[dict[str, Any]], out_path: Path) -> None:
    """Write the category x horizon summary rows to a single deterministic CSV file."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "category",
        "horizon_bucket",
        "n_markets",
        "mean_avg_price",
        "mean_vwap",
        "mean_prediction_error",
        "median_prediction_error",
        "accuracy_rate_pct",
        "mean_volatility",
        "total_bars",
        "total_volume",
        "accuracy_rank",
    ]
    with out_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k) for k in fieldnames})


def _aggregate_accuracy(
    df: DataFrame, group_cols: list[str], distinct_alias: str
) -> DataFrame:
    """Aggregate market accuracy metrics separately from COUNT(DISTINCT) to avoid Expand+Quantile blowup."""
    metrics_df = (
        df.groupBy(*group_cols)
        .agg(
            F.count(F.lit(1)).alias("n_rows"),
            F.avg("avg_price").alias("mean_avg_price"),
            F.avg("vwap").alias("mean_vwap"),
            F.avg("prediction_error").alias("mean_prediction_error"),
            F.percentile_approx("prediction_error", [0.25, 0.50, 0.75], 2000).alias(
                "_err_quantiles"
            ),
            (F.avg("avg_price") * F.lit(100.0)).alias("accuracy_rate_pct"),
            F.avg("price_volatility").alias("mean_volatility"),
            F.sum("bar_count").alias("total_bars"),
            F.sum("total_volume").alias("total_volume"),
        )
        .withColumn("p25_prediction_error", F.col("_err_quantiles").getItem(0))
        .withColumn("median_prediction_error", F.col("_err_quantiles").getItem(1))
        .withColumn("p75_prediction_error", F.col("_err_quantiles").getItem(2))
        .drop("_err_quantiles")
    )
    distinct_df = df.groupBy(*group_cols).agg(
        F.countDistinct("market_id").alias(distinct_alias)
    )
    return metrics_df.join(distinct_df, on=group_cols, how="inner")


def run_stage4(
    scale: str,
    run_id: str,
    results_dir: str,
    metrics_out: str | None,
) -> dict[str, Any]:
    """Execute Stage 4 Level-2 aggregation, Iceberg write, and CSV/JSON export."""
    window = get_scale_window(scale)
    spark = build_spark_session(f"mpa2p_stage4_gold_aggregate_{window.name}")
    t0 = time.monotonic()
    try:
        ensure_namespaces(spark)
        mkt_acc = spark.table(TABLE_GOLD_MARKET_ACCURACY).cache()

        rank_window = Window.partitionBy("horizon_bucket").orderBy(F.desc("mean_avg_price"))

        category_summary = (
            _aggregate_accuracy(mkt_acc, ["category", "horizon_bucket"], "n_markets")
            .select(
                "category",
                "horizon_bucket",
                "n_markets",
                "mean_avg_price",
                "mean_vwap",
                "mean_prediction_error",
                "median_prediction_error",
                "accuracy_rate_pct",
                "mean_volatility",
                "total_bars",
                "total_volume",
            )
            .withColumn("accuracy_rank", F.dense_rank().over(rank_window))
            .orderBy("horizon_bucket", "accuracy_rank", "category")
        )

        (
            category_summary.writeTo(TABLE_GOLD_CATEGORY_SUMMARY)
            .using("iceberg")
            .createOrReplace()
        )

        summary_rows_raw = (
            spark.table(TABLE_GOLD_CATEGORY_SUMMARY)
            .orderBy("horizon_bucket", "accuracy_rank", "category")
            .collect()
        )
        summary_rows: list[dict[str, Any]] = []
        for r in summary_rows_raw:
            summary_rows.append(
                {
                    "category": r["category"],
                    "horizon_bucket": r["horizon_bucket"],
                    "n_markets": int(r["n_markets"]),
                    "mean_avg_price": round(float(r["mean_avg_price"]), 6),
                    "mean_vwap": round(float(r["mean_vwap"]), 6),
                    "mean_prediction_error": round(float(r["mean_prediction_error"]), 6),
                    "median_prediction_error": round(
                        float(r["median_prediction_error"]), 6
                    ),
                    "accuracy_rate_pct": round(float(r["accuracy_rate_pct"]), 4),
                    "mean_volatility": (
                        round(float(r["mean_volatility"]), 6)
                        if r["mean_volatility"] is not None
                        else None
                    ),
                    "total_bars": int(r["total_bars"]),
                    "total_volume": round(float(r["total_volume"]), 4),
                    "accuracy_rank": int(r["accuracy_rank"]),
                }
            )

        global_horizon_rows = (
            _aggregate_accuracy(mkt_acc, ["horizon_bucket"], "n_distinct_markets")
            .orderBy("horizon_bucket")
            .collect()
        )
        mkt_acc.unpersist()

        horizon_stats = {
            r["horizon_bucket"]: {
                "n_rows": int(r["n_rows"]),
                "n_distinct_markets": int(r["n_distinct_markets"]),
                "mean_avg_price": round(float(r["mean_avg_price"]), 6),
                "mean_vwap": round(float(r["mean_vwap"]), 6),
                "mean_prediction_error": round(float(r["mean_prediction_error"]), 6),
                "p25_prediction_error": round(float(r["p25_prediction_error"]), 6),
                "median_prediction_error": round(float(r["median_prediction_error"]), 6),
                "p75_prediction_error": round(float(r["p75_prediction_error"]), 6),
                "mean_volatility": (
                    round(float(r["mean_volatility"]), 6)
                    if r["mean_volatility"] is not None
                    else None
                ),
                "total_bars": int(r["total_bars"]),
                "total_volume": round(float(r["total_volume"]), 4),
            }
            for r in global_horizon_rows
        }

        run_out_dir = Path(results_dir) / run_id
        run_out_dir.mkdir(parents=True, exist_ok=True)
        csv_path = run_out_dir / "category_accuracy.csv"
        stats_path = run_out_dir / "market_accuracy_stats.json"

        _export_category_csv(summary_rows, csv_path)

        stats_payload = {
            "run_id": run_id,
            "scale": window.name,
            "horizon_stats": horizon_stats,
            "category_accuracy_summary": summary_rows,
        }
        stats_path.write_text(
            json.dumps(stats_payload, indent=2) + "\n", encoding="utf-8"
        )

        all_stats = horizon_stats.get("ALL", {})
        row_counts = {
            "gold_category_accuracy_summary_rows": len(summary_rows),
            "overall_distinct_markets": int(all_stats.get("n_distinct_markets", 0)),
            "overall_total_bars": int(all_stats.get("total_bars", 0)),
        }
        snapshot_ids = {
            "gold_category_accuracy_summary": get_latest_snapshot_id(
                spark, TABLE_GOLD_CATEGORY_SUMMARY
            )
        }

        wall_time = time.monotonic() - t0
        telemetry = build_stage_telemetry(
            spark=spark,
            stage="stage4_gold_aggregate",
            scale=window.name,
            wall_time_sec=wall_time,
            row_counts=row_counts,
            snapshot_ids=snapshot_ids,
            extra={
                "run_id": run_id,
                "category_accuracy_csv": csv_path.as_posix(),
                "market_accuracy_stats_json": stats_path.as_posix(),
                "overall_stats": all_stats,
            },
        )
        write_stage_telemetry(metrics_out, telemetry)
        return telemetry
    finally:
        spark.stop()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="MPA2P Stage 4: Gold Category Accuracy Aggregation & Export"
    )
    parser.add_argument("--scale", required=True, choices=["S1", "S2"])
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--results-dir", default="/opt/mpa2p/results")
    parser.add_argument("--metrics-out", default=None)
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    run_stage4(
        scale=args.scale,
        run_id=args.run_id,
        results_dir=args.results_dir,
        metrics_out=args.metrics_out,
    )
