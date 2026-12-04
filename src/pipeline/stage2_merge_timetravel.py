"""Stage 2: Iceberg ACID MERGE INTO settlement updates and snapshot Time Travel."""

from __future__ import annotations

import argparse
import time
from typing import Any

from pyspark.sql import SparkSession

from src.pipeline.common import (
    CANONICAL_CATEGORIES,
    TABLE_MARKETS,
    TABLE_OHLCV_5M,
    TABLE_PREDICTIONS,
    TABLE_SETTLEMENT_MARKETS,
    TABLE_SETTLEMENT_PREDICTIONS,
    build_spark_session,
    build_stage_telemetry,
    get_latest_snapshot_id,
    get_scale_window,
    write_stage_telemetry,
)


def _query_snapshot_coverage(
    spark: SparkSession, predictions_snapshot_id: int, markets_snapshot_id: int
) -> dict[str, Any]:
    """Compare resolved market and winning token coverage at a given snapshot pair."""
    mkt_rows = spark.sql(
        f"""
        SELECT
            category,
            COUNT(*) AS total_markets,
            SUM(CASE WHEN outcome_yes IS NOT NULL THEN 1 ELSE 0 END) AS resolved_markets
        FROM {TABLE_MARKETS} VERSION AS OF {markets_snapshot_id}
        GROUP BY category
        """
    ).collect()

    pred_rows = spark.sql(
        f"""
        SELECT
            m.category AS category,
            COUNT(*) AS winning_predictions
        FROM {TABLE_PREDICTIONS} VERSION AS OF {predictions_snapshot_id} p
        INNER JOIN {TABLE_MARKETS} VERSION AS OF {markets_snapshot_id} m
            ON p.market_id = m.market_id
        WHERE p.winner = true
        GROUP BY m.category
        """
    ).collect()

    pred_by_cat = {row["category"]: int(row["winning_predictions"]) for row in pred_rows}
    by_category: dict[str, dict[str, int]] = {}
    total_markets = 0
    total_resolved = 0
    total_winning = 0

    for row in mkt_rows:
        cat = row["category"] or "Unknown"
        n_total = int(row["total_markets"])
        n_resolved = int(row["resolved_markets"] or 0)
        n_winning = pred_by_cat.get(row["category"], 0)
        total_markets += n_total
        total_resolved += n_resolved
        total_winning += n_winning
        if cat in CANONICAL_CATEGORIES:
            by_category[cat] = {
                "total_markets": n_total,
                "resolved_markets": n_resolved,
                "winning_predictions": n_winning,
            }

    return {
        "total_markets": total_markets,
        "resolved_markets": total_resolved,
        "winning_predictions": total_winning,
        "by_canonical_category": dict(sorted(by_category.items())),
    }


def run_stage2(scale: str, metrics_out: str | None) -> dict[str, Any]:
    """Execute Stage 2 ACID MERGE INTO and Time Travel comparison."""
    window = get_scale_window(scale)
    spark = build_spark_session(f"mpa2p_stage2_merge_timetravel_{window.name}")
    t0 = time.monotonic()
    try:
        ohlcv_s1 = get_latest_snapshot_id(spark, TABLE_OHLCV_5M)
        predictions_s1 = get_latest_snapshot_id(spark, TABLE_PREDICTIONS)
        markets_s1 = get_latest_snapshot_id(spark, TABLE_MARKETS)

        if ohlcv_s1 is None or predictions_s1 is None or markets_s1 is None:
            raise RuntimeError(
                "Missing initial S1 snapshots; Stage 1 must complete before Stage 2."
            )

        settlement_pred_cnt = spark.table(TABLE_SETTLEMENT_PREDICTIONS).count()
        settlement_mkt_cnt = spark.table(TABLE_SETTLEMENT_MARKETS).count()

        spark.sql(
            f"""
            MERGE INTO {TABLE_PREDICTIONS} AS t
            USING {TABLE_SETTLEMENT_PREDICTIONS} AS s
            ON t.prediction_id = s.prediction_id
            WHEN MATCHED THEN UPDATE SET t.winner = s.winner
            """
        )

        spark.sql(
            f"""
            MERGE INTO {TABLE_MARKETS} AS t
            USING {TABLE_SETTLEMENT_MARKETS} AS s
            ON t.market_id = s.market_id
            WHEN MATCHED THEN UPDATE SET t.outcome_yes = s.outcome_yes
            """
        )

        ohlcv_s2 = get_latest_snapshot_id(spark, TABLE_OHLCV_5M)
        predictions_s2 = get_latest_snapshot_id(spark, TABLE_PREDICTIONS)
        markets_s2 = get_latest_snapshot_id(spark, TABLE_MARKETS)

        if ohlcv_s2 != ohlcv_s1:
            raise RuntimeError(
                f"Expected ohlcv_5m snapshot to remain unchanged ({ohlcv_s1}), got {ohlcv_s2}"
            )
        if predictions_s2 is None or markets_s2 is None:
            raise RuntimeError("Missing post-merge S2 snapshot IDs.")

        pre_settlement = _query_snapshot_coverage(spark, predictions_s1, markets_s1)
        post_settlement = _query_snapshot_coverage(spark, predictions_s2, markets_s2)

        row_counts = {
            "settlement_updates_predictions": settlement_pred_cnt,
            "settlement_updates_markets": settlement_mkt_cnt,
            "pre_settlement_resolved_markets": pre_settlement["resolved_markets"],
            "post_settlement_resolved_markets": post_settlement["resolved_markets"],
            "pre_settlement_winning_predictions": pre_settlement["winning_predictions"],
            "post_settlement_winning_predictions": post_settlement["winning_predictions"],
            "newly_settled_markets_delta": (
                post_settlement["resolved_markets"] - pre_settlement["resolved_markets"]
            ),
            "newly_settled_predictions_delta": (
                post_settlement["winning_predictions"] - pre_settlement["winning_predictions"]
            ),
        }
        snapshot_ids = {
            "ohlcv_s1": ohlcv_s1,
            "ohlcv_s2": ohlcv_s2,
            "ohlcv_unchanged": ohlcv_s2 == ohlcv_s1,
            "predictions_s1": predictions_s1,
            "predictions_s2": predictions_s2,
            "markets_s1": markets_s1,
            "markets_s2": markets_s2,
        }

        wall_time = time.monotonic() - t0
        telemetry = build_stage_telemetry(
            spark=spark,
            stage="stage2_merge_timetravel",
            scale=window.name,
            wall_time_sec=wall_time,
            row_counts=row_counts,
            snapshot_ids=snapshot_ids,
            extra={
                "time_travel_pre_settlement": pre_settlement,
                "time_travel_post_settlement": post_settlement,
            },
        )
        write_stage_telemetry(metrics_out, telemetry)
        return telemetry
    finally:
        spark.stop()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="MPA2P Stage 2: Iceberg MERGE INTO & Time Travel"
    )
    parser.add_argument("--scale", required=True, choices=["S1", "S2"])
    parser.add_argument("--metrics-out", default=None)
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    run_stage2(scale=args.scale, metrics_out=args.metrics_out)
