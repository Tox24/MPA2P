"""Stage 3: Iceberg pruning audit, pre-join filtering, 3-table join, and Level-1 aggregation."""

from __future__ import annotations

import argparse
import time
from typing import Any

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

from src.pipeline.common import (
    CANONICAL_CATEGORIES,
    TABLE_GOLD_MARKET_ACCURACY,
    TABLE_MARKETS,
    TABLE_OHLCV_5M,
    TABLE_PREDICTIONS,
    build_spark_session,
    build_stage_telemetry,
    ensure_namespaces,
    get_latest_snapshot_id,
    get_scale_window,
    write_stage_telemetry,
)

AUDIT_START = "2024-09-01 00:00:00"
AUDIT_END = "2024-12-01 00:00:00"
AUDIT_CATEGORY = "Politics"


def _run_pruning_audit(spark: SparkSession) -> dict[str, Any]:
    """Audit Iceberg manifest/partition pruning on ohlcv_5m for a 3-month Politics slice."""
    files_df = spark.sql(f"SELECT partition, readable_metrics FROM {TABLE_OHLCV_5M}.files")
    total_files = files_df.count()

    scanned_files = files_df.filter(
        (F.col("readable_metrics.timestamp.upper_bound") >= F.to_timestamp(F.lit(AUDIT_START)))
        & (F.col("readable_metrics.timestamp.lower_bound") < F.to_timestamp(F.lit(AUDIT_END)))
    ).count()

    if scanned_files == 0 and total_files > 0:
        # Fallback to Iceberg months(timestamp) integer partition id if column bounds are absent.
        sep_2024_month_idx = (2024 - 1970) * 12 + 8
        nov_2024_month_idx = (2024 - 1970) * 12 + 10
        partition_fields = files_df.schema["partition"].dataType.names
        if partition_fields:
            part_col = F.col(f"partition.{partition_fields[0]}").cast("bigint")
            scanned_files = files_df.filter(
                (part_col >= F.lit(sep_2024_month_idx))
                & (part_col <= F.lit(nov_2024_month_idx))
            ).count()

    pruned_files = max(total_files - scanned_files, 0)
    pruned_pct = round((100.0 * pruned_files / total_files), 2) if total_files > 0 else 0.0

    targeted_politics_rows = (
        spark.table(TABLE_OHLCV_5M)
        .filter(
            (F.col("timestamp") >= F.to_timestamp(F.lit(AUDIT_START)))
            & (F.col("timestamp") < F.to_timestamp(F.lit(AUDIT_END)))
        )
        .join(
            spark.table(TABLE_PREDICTIONS)
            .filter(F.col("winner") == F.lit(True))
            .select("prediction_id", "market_id"),
            on="prediction_id",
            how="inner",
        )
        .join(
            spark.table(TABLE_MARKETS)
            .filter(F.col("category") == F.lit(AUDIT_CATEGORY))
            .select("market_id"),
            on="market_id",
            how="inner",
        )
        .count()
    )

    return {
        "audit_window_start": AUDIT_START,
        "audit_window_end": AUDIT_END,
        "audit_category": AUDIT_CATEGORY,
        "total_files": int(total_files),
        "targeted_scanned_files": int(scanned_files),
        "targeted_pruned_files": int(pruned_files),
        "pruned_pct": pruned_pct,
        "targeted_politics_rows": int(targeted_politics_rows),
    }


def _compute_market_accuracy(spark: SparkSession) -> None:
    """Execute early-filtered 3-table join and Level-1 per-winning-market aggregation."""
    ohlcv_sel = spark.table(TABLE_OHLCV_5M).select(
        "prediction_id", "timestamp", "close", "volume", "bar_price"
    )
    pred_sel = (
        spark.table(TABLE_PREDICTIONS)
        .filter(F.col("winner") == F.lit(True))
        .select("prediction_id", "market_id")
    )
    mkt_sel = (
        spark.table(TABLE_MARKETS)
        .filter(
            F.col("close_time").isNotNull()
            & F.col("category").isin(list(CANONICAL_CATEGORIES))
        )
        .select("market_id", "category", "close_time")
    )

    winning_tokens = pred_sel.join(mkt_sel, on="market_id", how="inner")

    joined = ohlcv_sel.join(winning_tokens, on="prediction_id", how="inner").withColumn(
        "hours_to_close",
        (F.unix_timestamp(F.col("close_time")) - F.unix_timestamp(F.col("timestamp")))
        / F.lit(3600.0),
    )

    bars_filtered = joined.filter(F.col("hours_to_close") >= F.lit(1.0))

    specific_horizon = (
        F.when(F.col("hours_to_close") > F.lit(168.0), F.lit(">7d"))
        .when(F.col("hours_to_close") > F.lit(24.0), F.lit("1d-7d"))
        .otherwise(F.lit("1h-24h"))
    )

    bars_expanded = bars_filtered.withColumn(
        "horizon_bucket",
        F.explode(F.array(specific_horizon, F.lit("ALL"))),
    )

    avg_price_expr = F.avg("bar_price")
    total_vol_expr = F.sum("volume")
    vwap_expr = F.when(
        total_vol_expr > F.lit(0.0),
        F.sum(F.col("bar_price") * F.col("volume")) / total_vol_expr,
    ).otherwise(avg_price_expr)

    market_accuracy = (
        bars_expanded.groupBy("market_id", "prediction_id", "category", "horizon_bucket")
        .agg(
            avg_price_expr.alias("avg_price"),
            vwap_expr.alias("vwap"),
            F.stddev_samp("close").alias("price_volatility"),
            F.count(F.lit(1)).alias("bar_count"),
            total_vol_expr.alias("total_volume"),
        )
        .withColumn("prediction_error", F.lit(1.0) - F.col("avg_price"))
        .withColumn("vwap_prediction_error", F.lit(1.0) - F.col("vwap"))
        .select(
            "market_id",
            "prediction_id",
            "category",
            "horizon_bucket",
            "avg_price",
            "vwap",
            "prediction_error",
            "vwap_prediction_error",
            "price_volatility",
            "bar_count",
            "total_volume",
        )
    )

    (
        market_accuracy.writeTo(TABLE_GOLD_MARKET_ACCURACY)
        .using("iceberg")
        .createOrReplace()
    )


def run_stage3(scale: str, metrics_out: str | None) -> dict[str, Any]:
    """Execute Stage 3 pruning audit and Level-1 market accuracy materialization."""
    window = get_scale_window(scale)
    spark = build_spark_session(f"mpa2p_stage3_join_filter_{window.name}")
    t0 = time.monotonic()
    try:
        ensure_namespaces(spark)
        pruning_stats = _run_pruning_audit(spark)
        _compute_market_accuracy(spark)

        gold_df = spark.table(TABLE_GOLD_MARKET_ACCURACY)
        horizon_stats = (
            gold_df.groupBy("horizon_bucket")
            .agg(
                F.count(F.lit(1)).alias("rows"),
                F.sum("bar_count").alias("bars"),
            )
            .collect()
        )
        horizon_row_counts = {
            row["horizon_bucket"]: int(row["rows"]) for row in horizon_stats
        }
        matched_bars_ge_1h = next(
            (int(row["bars"]) for row in horizon_stats if row["horizon_bucket"] == "ALL"),
            0,
        )
        total_gold_rows = sum(horizon_row_counts.values())
        distinct_winning_markets = (
            gold_df.filter(F.col("horizon_bucket") == F.lit("ALL"))
            .select("market_id")
            .distinct()
            .count()
        )

        row_counts = {
            "matched_bars_ge_1h": matched_bars_ge_1h,
            "gold_market_accuracy_rows": total_gold_rows,
            "distinct_winning_markets": int(distinct_winning_markets),
        }
        snapshot_ids = {
            "gold_market_accuracy": get_latest_snapshot_id(
                spark, TABLE_GOLD_MARKET_ACCURACY
            )
        }

        wall_time = time.monotonic() - t0
        telemetry = build_stage_telemetry(
            spark=spark,
            stage="stage3_join_filter",
            scale=window.name,
            wall_time_sec=wall_time,
            row_counts=row_counts,
            snapshot_ids=snapshot_ids,
            pruning_stats=pruning_stats,
            extra={"horizon_row_counts": horizon_row_counts},
        )
        write_stage_telemetry(metrics_out, telemetry)
        return telemetry
    finally:
        spark.stop()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="MPA2P Stage 3: Iceberg Pruning Audit & 3-Table Join"
    )
    parser.add_argument("--scale", required=True, choices=["S1", "S2"])
    parser.add_argument("--metrics-out", default=None)
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    run_stage3(scale=args.scale, metrics_out=args.metrics_out)
