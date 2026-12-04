"""Shared Spark/Iceberg configuration, scale constants, and telemetry helpers."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pyspark.sql import SparkSession

CANONICAL_CATEGORIES: tuple[str, ...] = (
    "Sports",
    "Crypto",
    "Finance",
    "Politics",
    "Tech",
    "Culture",
    "Weather",
)

HORIZON_BUCKETS: tuple[str, ...] = (">7d", "1d-7d", "1h-24h", "ALL")

CATALOG_NAME = "lakehouse"
SILVER_NAMESPACE = f"{CATALOG_NAME}.lakehouse"
GOLD_NAMESPACE = f"{CATALOG_NAME}.gold"

TABLE_OHLCV_5M = f"{SILVER_NAMESPACE}.ohlcv_5m"
TABLE_PREDICTIONS = f"{SILVER_NAMESPACE}.predictions"
TABLE_MARKETS = f"{SILVER_NAMESPACE}.markets"
TABLE_SETTLEMENT_PREDICTIONS = f"{SILVER_NAMESPACE}.settlement_updates_predictions"
TABLE_SETTLEMENT_MARKETS = f"{SILVER_NAMESPACE}.settlement_updates_markets"
TABLE_GOLD_MARKET_ACCURACY = f"{GOLD_NAMESPACE}.market_accuracy"
TABLE_GOLD_CATEGORY_SUMMARY = f"{GOLD_NAMESPACE}.category_accuracy_summary"


@dataclass(frozen=True)
class ScaleWindow:
    """Deterministic time bounds and holdout cutoff for a benchmark scale."""

    name: str
    start: str
    end: str
    holdout_cutoff: str
    year_months: tuple[tuple[str, tuple[str, ...]], ...] | None = None


SCALE_WINDOWS: dict[str, ScaleWindow] = {
    "S1": ScaleWindow(
        name="S1",
        start="2024-07-01 00:00:00",
        end="2025-06-30 23:59:59",
        holdout_cutoff="2025-06-01 00:00:00",
        year_months=(
            ("2024", ("07", "08", "09", "10", "11", "12")),
            ("2025", ("01", "02", "03", "04", "05", "06")),
        ),
    ),
    "S2": ScaleWindow(
        name="S2",
        start="2022-11-11 00:00:00",
        end="2026-03-29 23:59:59",
        holdout_cutoff="2026-02-27 00:00:00",
        year_months=None,
    ),
}


def get_scale_window(scale: str) -> ScaleWindow:
    """Validate and return the ScaleWindow configuration for S1 or S2."""
    key = scale.upper()
    if key not in SCALE_WINDOWS:
        raise ValueError(f"Unsupported scale '{scale}'. Expected one of: {tuple(SCALE_WINDOWS)}")
    return SCALE_WINDOWS[key]


def build_spark_session(app_name: str) -> SparkSession:
    """Create a SparkSession configured for Apache Iceberg REST + Garage S3."""
    iceberg_rest_uri = os.environ.get("ICEBERG_REST_URI", "http://iceberg-rest:8181")
    warehouse = os.environ.get("ICEBERG_WAREHOUSE", "s3://lakehouse/warehouse")
    garage_endpoint = os.environ.get("GARAGE_ENDPOINT", "http://garage:3900")
    garage_access_key = os.environ.get("GARAGE_ACCESS_KEY", "")
    garage_secret_key = os.environ.get("GARAGE_SECRET_KEY", "")
    garage_region = os.environ.get("GARAGE_REGION", "garage")
    event_log_dir = os.environ.get("SPARK_EVENT_LOG_DIR", "file:/opt/spark-events")

    builder = (
        SparkSession.builder.appName(app_name)
        .config(
            "spark.sql.extensions",
            "org.apache.iceberg.spark.extensions.IcebergSparkSessionExtensions",
        )
        .config("spark.sql.defaultCatalog", CATALOG_NAME)
        .config(f"spark.sql.catalog.{CATALOG_NAME}", "org.apache.iceberg.spark.SparkCatalog")
        .config(f"spark.sql.catalog.{CATALOG_NAME}.type", "rest")
        .config(f"spark.sql.catalog.{CATALOG_NAME}.uri", iceberg_rest_uri)
        .config(f"spark.sql.catalog.{CATALOG_NAME}.warehouse", warehouse)
        .config(
            f"spark.sql.catalog.{CATALOG_NAME}.io-impl",
            "org.apache.iceberg.aws.s3.S3FileIO",
        )
        .config(f"spark.sql.catalog.{CATALOG_NAME}.s3.endpoint", garage_endpoint)
        .config(f"spark.sql.catalog.{CATALOG_NAME}.s3.path-style-access", "true")
        .config(f"spark.sql.catalog.{CATALOG_NAME}.s3.access-key-id", garage_access_key)
        .config(
            f"spark.sql.catalog.{CATALOG_NAME}.s3.secret-access-key",
            garage_secret_key,
        )
        .config(f"spark.sql.catalog.{CATALOG_NAME}.client.region", garage_region)
        .config("spark.hadoop.fs.s3a.endpoint", garage_endpoint)
        .config("spark.hadoop.fs.s3a.access.key", garage_access_key)
        .config("spark.hadoop.fs.s3a.secret.key", garage_secret_key)
        .config("spark.hadoop.fs.s3a.path.style.access", "true")
        .config(
            "spark.hadoop.fs.s3a.aws.credentials.provider",
            "org.apache.hadoop.fs.s3a.SimpleAWSCredentialsProvider",
        )
        .config("spark.hadoop.fs.s3a.connection.ssl.enabled", "false")
        .config("spark.hadoop.fs.s3a.endpoint.region", garage_region)
        .config("spark.hadoop.fs.s3a.impl", "org.apache.hadoop.fs.s3a.S3AFileSystem")
        .config("spark.eventLog.enabled", "true")
        .config("spark.eventLog.dir", event_log_dir)
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.adaptive.enabled", "true")
        .config("spark.sql.iceberg.vectorization.enabled", "false")
        .config("spark.sql.parquet.outputTimestampType", "TIMESTAMP_MICROS")
    )
    return builder.getOrCreate()


def ensure_namespaces(spark: SparkSession) -> None:
    """Create the lakehouse and gold Iceberg namespaces if they do not exist."""
    spark.sql(f"CREATE NAMESPACE IF NOT EXISTS {SILVER_NAMESPACE}")
    spark.sql(f"CREATE NAMESPACE IF NOT EXISTS {GOLD_NAMESPACE}")


def get_latest_snapshot_id(spark: SparkSession, table_name: str) -> int | None:
    """Return the most recently committed Iceberg snapshot ID for a table."""
    rows = spark.sql(
        f"SELECT snapshot_id FROM {table_name}.snapshots ORDER BY committed_at DESC LIMIT 1"
    ).collect()
    if not rows:
        return None
    return int(rows[0]["snapshot_id"])


def build_stage_telemetry(
    spark: SparkSession,
    stage: str,
    scale: str,
    wall_time_sec: float,
    row_counts: dict[str, int] | None = None,
    snapshot_ids: dict[str, int | None] | None = None,
    pruning_stats: dict[str, Any] | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Construct a structured telemetry payload for a completed pipeline stage."""
    payload: dict[str, Any] = {
        "app_id": spark.sparkContext.applicationId,
        "app_name": spark.sparkContext.appName,
        "stage": stage,
        "scale": scale.upper(),
        "wall_time_sec": round(wall_time_sec, 4),
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "row_counts": row_counts or {},
        "snapshot_ids": snapshot_ids or {},
        "pruning_stats": pruning_stats or {},
    }
    if extra:
        payload["extra"] = extra
    return payload


def write_stage_telemetry(metrics_out: str | None, payload: dict[str, Any]) -> Path | None:
    """Persist structured JSON stage telemetry to disk and log it to stdout."""
    serialized = json.dumps(payload, indent=2, sort_keys=False)
    print(f"[TELEMETRY:{payload.get('stage')}] {serialized}", flush=True)
    if not metrics_out:
        return None
    out_path = Path(metrics_out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(serialized + "\n", encoding="utf-8")
    return out_path
