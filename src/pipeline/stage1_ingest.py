"""Stage 1: Curated 3-table Iceberg ingestion, normalization, and holdout masking."""

from __future__ import annotations

import argparse
import time
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import (
    BooleanType,
    DoubleType,
    LongType,
    StringType,
    StructField,
    StructType,
)

from src.pipeline.common import (
    TABLE_MARKETS,
    TABLE_OHLCV_5M,
    TABLE_PREDICTIONS,
    TABLE_SETTLEMENT_MARKETS,
    TABLE_SETTLEMENT_PREDICTIONS,
    ScaleWindow,
    build_spark_session,
    build_stage_telemetry,
    ensure_namespaces,
    get_latest_snapshot_id,
    get_scale_window,
    write_stage_telemetry,
)

# Explicit schemas read TIMESTAMP(NANOS, true) columns as BIGINT epoch nanoseconds
# because Spark 3.5's Parquet schema converter rejects TIMESTAMP(NANOS).
OHLCV_RAW_SCHEMA = StructType(
    [
        StructField("prediction_id", StringType(), True),
        StructField("timestamp", LongType(), True),
        StructField("market_id", StringType(), True),
        StructField("outcome", StringType(), True),
        StructField("open", DoubleType(), True),
        StructField("high", DoubleType(), True),
        StructField("low", DoubleType(), True),
        StructField("close", DoubleType(), True),
        StructField("volume", DoubleType(), True),
        StructField("trade_count", LongType(), True),
    ]
)

MARKETS_RAW_SCHEMA = StructType(
    [
        StructField("market_id", LongType(), True),
        StructField("question", StringType(), True),
        StructField("category", StringType(), True),
        StructField("category_original", StringType(), True),
        StructField("event_id", StringType(), True),
        StructField("outcome_yes", BooleanType(), True),
        StructField("market_start_time", LongType(), True),
        StructField("close_time", LongType(), True),
        StructField("expiration_time", LongType(), True),
        StructField("can_close_early", BooleanType(), True),
        StructField("taker_base_fee", LongType(), True),
        StructField("has_fee", BooleanType(), True),
    ]
)


def _nanos_to_timestamp(df: DataFrame, *cols: str) -> DataFrame:
    """Convert BIGINT epoch-nanosecond columns into UTC Spark TIMESTAMP_MICROS."""
    for col_name in cols:
        df = df.withColumn(
            col_name,
            F.expr(f"timestamp_micros(CAST(DIV({col_name}, 1000L) AS BIGINT))"),
        )
    return df


def _resolve_ohlcv_paths(data_dir: str, window: ScaleWindow) -> list[str]:
    """Resolve explicit Parquet input directories for S1 or full root for S2."""
    ohlcv_root = Path(data_dir) / "ohlcv_5m"
    if window.year_months is None:
        if not ohlcv_root.exists():
            raise FileNotFoundError(f"OHLCV directory not found: {ohlcv_root}")
        return [ohlcv_root.as_posix()]

    selected: list[str] = []
    for year, months in window.year_months:
        for month in months:
            candidate = ohlcv_root / f"year={year}" / f"month={month}"
            if candidate.exists():
                selected.append(candidate.as_posix())
    if not selected:
        raise FileNotFoundError(
            f"No S1 OHLCV month directories found under {ohlcv_root} for {window.year_months}"
        )
    return selected


def _read_and_normalize_ohlcv(
    spark: SparkSession, data_dir: str, window: ScaleWindow
) -> tuple[DataFrame, int, int]:
    """Read ohlcv_5m Parquet files, validate prices, cast market_id, and compute bar_price."""
    input_paths = _resolve_ohlcv_paths(data_dir, window)
    ohlcv_raw = (
        spark.read.schema(OHLCV_RAW_SCHEMA)
        .option("recursiveFileLookup", "true")
        .option("pathGlobFilter", "*.parquet")
        .parquet(*input_paths)
    )
    ohlcv_raw = _nanos_to_timestamp(ohlcv_raw, "timestamp").filter(
        (F.col("timestamp") >= F.to_timestamp(F.lit(window.start)))
        & (F.col("timestamp") <= F.to_timestamp(F.lit(window.end)))
    )

    valid_price_cond = (
        F.col("open").isNotNull()
        & F.col("close").isNotNull()
        & ~F.isnan("open")
        & ~F.isnan("close")
        & (F.col("open") >= F.lit(0.0))
        & (F.col("open") <= F.lit(1.0))
        & (F.col("close") >= F.lit(0.0))
        & (F.col("close") <= F.lit(1.0))
    )

    stats = (
        ohlcv_raw.select("open", "close")
        .agg(
            F.count(F.lit(1)).alias("raw_count"),
            F.sum(F.when(~valid_price_cond, F.lit(1)).otherwise(F.lit(0))).alias("invalid_count"),
        )
        .first()
    )
    raw_count = int(stats["raw_count"] or 0)
    invalid_count = int(stats["invalid_count"] or 0)

    ohlcv_clean = (
        ohlcv_raw.filter(valid_price_cond)
        .withColumn("market_id", F.col("market_id").cast("bigint"))
        .withColumn("bar_price", (F.col("open") + F.col("close")) / F.lit(2.0))
        .select(
            "prediction_id",
            "timestamp",
            "market_id",
            "outcome",
            "open",
            "high",
            "low",
            "close",
            "volume",
            "trade_count",
            "bar_price",
        )
    )
    return ohlcv_clean, raw_count, invalid_count


def _ingest_metadata_with_holdout(
    spark: SparkSession,
    data_dir: str,
    window: ScaleWindow,
    scale: str,
) -> dict[str, int]:
    """Load predictions and markets, filter for S1 if needed, and split 30-day holdout."""
    pred_path = (Path(data_dir) / "predictions.parquet").as_posix()
    mkt_path = (Path(data_dir) / "markets.parquet").as_posix()

    predictions_df = spark.read.parquet(pred_path).withColumn(
        "market_id", F.col("market_id").cast("bigint")
    )
    markets_df = _nanos_to_timestamp(
        spark.read.schema(MARKETS_RAW_SCHEMA).parquet(mkt_path),
        "market_start_time",
        "close_time",
        "expiration_time",
    ).withColumn("market_id", F.col("market_id").cast("bigint"))

    if scale.upper() == "S1":
        ingested_markets = spark.table(TABLE_OHLCV_5M).select("market_id").distinct()
        predictions_df = predictions_df.join(ingested_markets, on="market_id", how="left_semi")
        markets_df = markets_df.join(ingested_markets, on="market_id", how="left_semi")

    predictions_df = predictions_df.cache()
    markets_df = markets_df.cache()

    cutoff_ts = F.to_timestamp(F.lit(window.holdout_cutoff))
    end_ts = F.to_timestamp(F.lit(window.end))

    heldout_markets_window = markets_df.filter(
        (F.col("close_time") >= cutoff_ts) & (F.col("close_time") <= end_ts)
    )

    settlement_markets = heldout_markets_window.filter(F.col("outcome_yes").isNotNull())
    heldout_market_ids = heldout_markets_window.select("market_id").distinct()
    settlement_predictions = predictions_df.join(
        heldout_market_ids, on="market_id", how="left_semi"
    ).filter(F.col("winner").isNotNull())

    settlement_markets.writeTo(TABLE_SETTLEMENT_MARKETS).using("iceberg").createOrReplace()
    settlement_predictions.writeTo(TABLE_SETTLEMENT_PREDICTIONS).using("iceberg").createOrReplace()

    settled_mkt_ids = settlement_markets.select("market_id").distinct().withColumn(
        "_mask_mkt", F.lit(True)
    )
    markets_s1 = (
        markets_df.join(settled_mkt_ids, on="market_id", how="left")
        .withColumn(
            "outcome_yes",
            F.when(F.col("_mask_mkt").isNotNull(), F.lit(None).cast("boolean")).otherwise(
                F.col("outcome_yes")
            ),
        )
        .drop("_mask_mkt")
    )

    settled_pred_ids = settlement_predictions.select("prediction_id").distinct().withColumn(
        "_mask_pred", F.lit(True)
    )
    predictions_s1 = (
        predictions_df.join(settled_pred_ids, on="prediction_id", how="left")
        .withColumn(
            "winner",
            F.when(F.col("_mask_pred").isNotNull(), F.lit(None).cast("boolean")).otherwise(
                F.col("winner")
            ),
        )
        .drop("_mask_pred")
    )

    markets_s1.writeTo(TABLE_MARKETS).using("iceberg").createOrReplace()
    predictions_s1.writeTo(TABLE_PREDICTIONS).using("iceberg").createOrReplace()

    counts = {
        "predictions": spark.table(TABLE_PREDICTIONS).count(),
        "markets": spark.table(TABLE_MARKETS).count(),
        "settlement_updates_predictions": spark.table(TABLE_SETTLEMENT_PREDICTIONS).count(),
        "settlement_updates_markets": spark.table(TABLE_SETTLEMENT_MARKETS).count(),
    }

    predictions_df.unpersist()
    markets_df.unpersist()
    return counts


def run_stage1(scale: str, data_dir: str, metrics_out: str | None) -> dict:
    """Execute Stage 1 ingestion and return structured telemetry."""
    window = get_scale_window(scale)
    spark = build_spark_session(f"mpa2p_stage1_ingest_{window.name}")
    t0 = time.monotonic()
    try:
        ensure_namespaces(spark)

        ohlcv_clean, raw_ohlcv_count, invalid_price_count = _read_and_normalize_ohlcv(
            spark, data_dir, window
        )
        month_key = F.date_trunc("month", F.col("timestamp"))
        (
            ohlcv_clean.repartition(month_key)
            .sortWithinPartitions(month_key, F.col("prediction_id"), F.col("timestamp"))
            .writeTo(TABLE_OHLCV_5M)
            .using("iceberg")
            .partitionedBy(F.months("timestamp"))
            .option("fanout-enabled", "true")
            .createOrReplace()
        )
        ohlcv_valid_count = spark.table(TABLE_OHLCV_5M).count()

        meta_counts = _ingest_metadata_with_holdout(spark, data_dir, window, window.name)

        row_counts = {
            "ohlcv_raw": raw_ohlcv_count,
            "ohlcv_invalid_price_filtered": invalid_price_count,
            "ohlcv_5m": ohlcv_valid_count,
            **meta_counts,
        }
        snapshot_ids = {
            "ohlcv_s1": get_latest_snapshot_id(spark, TABLE_OHLCV_5M),
            "predictions_s1": get_latest_snapshot_id(spark, TABLE_PREDICTIONS),
            "markets_s1": get_latest_snapshot_id(spark, TABLE_MARKETS),
        }

        wall_time = time.monotonic() - t0
        telemetry = build_stage_telemetry(
            spark=spark,
            stage="stage1_ingest",
            scale=window.name,
            wall_time_sec=wall_time,
            row_counts=row_counts,
            snapshot_ids=snapshot_ids,
        )
        write_stage_telemetry(metrics_out, telemetry)
        return telemetry
    finally:
        spark.stop()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="MPA2P Stage 1: Curated 3-Table Ingestion")
    parser.add_argument("--scale", required=True, choices=["S1", "S2"])
    parser.add_argument("--data-dir", default="/data/raw")
    parser.add_argument("--metrics-out", default=None)
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    run_stage1(scale=args.scale, data_dir=args.data_dir, metrics_out=args.metrics_out)
