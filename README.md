# MPA2P — Market Prediction Accuracy Analysis on Polymarket Data

**MPA2P** is a containerized Apache Spark + Apache Iceberg + Garage S3 Lakehouse pipeline for large-scale empirical evaluation of prediction-market calibration across **65.07 million** 5-minute OHLCV price bars from Polymarket (`vgregoire/polymarket-users`, Nov 2022 – Mar 2026).

---

## 1. Architecture Overview

MPA2P implements a **3-table normalized Lakehouse** (`lakehouse.lakehouse`) feeding compact **Gold** analytical tables (`lakehouse.gold`), integrating **Large-Scale Analytical Data Management** (Parquet + Apache Iceberg) and **Batch Processing** (Apache Spark 3.5.4 / Spark SQL):

```text
Raw Parquet (data/raw/)
  ├── ohlcv_5m/**/*.parquet  (65.07M rows)
  ├── predictions.parquet    (1.46M rows)
  └── markets.parquet        (729.1K rows)
         │
         ▼  [Stage 1: Ingest, Cast, Price Validation, Holdout Mask]
  Garage S3 (s3://lakehouse/warehouse) + Apache Iceberg REST Catalog (:8181)
  ├── lakehouse.ohlcv_5m     (partitioned by months(timestamp), sorted by prediction_id, timestamp)
  ├── lakehouse.predictions  (masked 30-day holdout: winner = NULL)
  └── lakehouse.markets      (masked 30-day holdout: outcome_yes = NULL)
         │
         ▼  [Stage 2: ACID MERGE INTO + Snapshot Time Travel]
  Updates predictions & markets in-place (ohlcv_5m snapshot unchanged)
  Compares VERSION AS OF S1 (pre-settlement) vs VERSION AS OF S2 (post-settlement)
         │
         ▼  [Stage 3: Iceberg Pruning Audit & Pre-Filtered 3-Table Join]
  Filters winner=true & 7 canonical categories, joins 3 tables, enforces hours_to_close >= 1.0
  ──► lakehouse.gold.market_accuracy (Level 1: per winning market x horizon_bucket)
         │
         ▼  [Stage 4: Level-2 Category x Horizon Aggregation & Export]
  ──► lakehouse.gold.category_accuracy_summary
  ──► results/<run_id>/{category_accuracy.csv, market_accuracy_stats.json}
```

### Technology Stack

| Component | Image / Version | Role |
| :--- | :--- | :--- |
| **Object Storage** | `dxflrs/garage:v2.6.0` | Lightweight Rust S3-compatible store (`replication_factor = 1`, path-style access at `:3900`) |
| **Metadata Catalog** | `apache/iceberg-rest-fixture:latest` | Iceberg REST Catalog backed by SQLite (`/iceberg-data/catalog.db` at `:8181`) |
| **Compute Engine** | `apache/spark:3.5.4-python3` + Iceberg `1.7.1` + `hadoop-aws:3.3.4` | Spark Standalone Master (`:7077`, UI `:8080`), configurable Workers (`:8081`, `:8082`), and History Server (`:18080`) |

---

## 2. Repository Layout

```text
├── docker/
│   ├── garage/garage.toml          # Single-node Garage S3 configuration
│   └── spark/Dockerfile            # Spark 3.5.4 + Iceberg 1.7.1 + S3A runtime JARs
├── docker-compose.yml              # Base stack: garage, garage-init, iceberg-rest, spark-master, spark-history
├── docker-compose.single.yml       # Single-node overlay: 1x [4 vCPU, 8 GB RAM] worker
├── docker-compose.distributed.yml  # Distributed overlay: 2x [2 vCPU, 4 GB RAM] workers
├── src/pipeline/
│   ├── common.py                   # SparkSession/Iceberg S3 config, scale windows, telemetry helpers
│   ├── stage1_ingest.py            # 3-table ingestion, normalization, and 30-day holdout masking
│   ├── stage2_merge_timetravel.py  # ACID MERGE INTO settlement & VERSION AS OF Time Travel
│   ├── stage3_join_filter.py       # Pruning audit, 3-table join, hours_to_close >= 1 filter, L1 agg
│   └── stage4_gold_aggregate.py    # L2 category x horizon aggregation, ranking, CSV/JSON export
├── scripts/
│   ├── download_data.py            # Parallel, resumable Hugging Face dataset downloader
│   ├── garage-init.sh              # Initializes Garage layout, bucket, and S3 credentials
│   ├── collect_spark_metrics.py    # Queries Spark History Server REST API for shuffle/spill metrics
│   ├── run_benchmarks.py           # Runs the 2x2 benchmark matrix & emits summary JSON/CSV
│   └── generate_charts.py          # Generates 300-DPI charts in results/charts/
├── tests/
│   └── test_pipeline_validation.py # Automated QA suite (unittest / pytest compatible)
├── docs/
│   └── experimental_report.md      # Full empirical benchmark, accuracy, and R8 disclosure report
└── results/                        # Per-run metrics, Spark telemetry, Gold exports, and charts
```

---

## 3. Resource Specifications & Experimental Matrix (R5 / R6)

Both cluster topologies receive an **equal total compute/memory container budget (`4 vCPU, 8 GB RAM`)** across two deterministic dataset scales:

### Cluster Topologies

| Topology | Compose Overlay | Workers | Worker Container Limits | Spark Worker Env | Executor Config (`spark-submit`) |
| :--- | :--- | :---: | :--- | :--- | :--- |
| **Single-Node Baseline** | `docker-compose.single.yml` | `1` | `1 × [4.0 vCPU, 8g RAM]` | `4` cores, `7g` RAM | `--total-executor-cores 4 --executor-cores 4 --executor-memory 6g --driver-memory 1536m` |
| **Distributed Cluster** | `docker-compose.distributed.yml` | `2` | `2 × [2.0 vCPU, 4g RAM]` | `2` cores, `3500m` RAM each | `--total-executor-cores 4 --executor-cores 2 --executor-memory 2560m --driver-memory 1536m` |

- Shared infrastructure limits: `garage` (`1.0 vCPU, 512m`), `iceberg-rest` (`1.0 vCPU, 1g`), `spark-master` (`2.0 vCPU, 3g`), `spark-history` (`0.5 vCPU, 1g`).
- All benchmark runs use `spark.sql.shuffle.partitions=32` and `spark.sql.adaptive.enabled=true`.

### Workload Scales

| Scale | Time Window | Holdout Cutoff | `ohlcv_5m` Bars | `predictions` Rows | `markets` Rows |
| :--- | :--- | :--- | :---: | :---: | :---: |
| **S1 (1-Year Slice)** | `2024-07-01` – `2025-06-30` | `2025-06-01 00:00:00` | `18,373,077` | `81,932` | `40,966` |
| **S2 (Full History)** | `2022-11-11` – `2026-03-29` | `2026-02-27 00:00:00` | `65,072,748` | `1,458,223` | `729,133` |

---

## 4. Reproduction Steps (R6)

### Prerequisites
- Docker Desktop / Docker Engine with Docker Compose v2
- **Total Memory:**
  - *Actual container cap sum:* **13.5 GB RAM** (`8.0 GB` Spark Worker(s) + `3.0 GB` `spark-master` + `1.0 GB` `iceberg-rest` + `1.0 GB` `spark-history` + `0.5 GB` `garage`, identical across single-node and distributed topologies)
  - *Suggested host memory:* **>= 16 GB RAM** on the host, with at least **14–16 GB** allocated to Docker Engine / WSL2 (**24+ GB** host RAM recommended on Windows/macOS with Docker Desktop)
- **Total CPU:**
  - *Actual container cap sum:* **8.5 vCPU** (`4.0 vCPU` Spark Worker(s) + `2.0 vCPU` `spark-master` + `1.0 vCPU` `iceberg-rest` + `1.0 vCPU` `garage` + `0.5 vCPU` `spark-history`)
  - *Suggested host CPU:* **>= 8 vCPUs (logical cores)** recommended for undistorted benchmark timings (**>= 4 vCPUs** functional minimum)
- Python 3.12+ on the host (`matplotlib` required only if regenerating charts; `unittest` validation uses zero external dependencies)

### Step 1: Configure Environment
```bash
cp .env.example .env
```

### Step 2: Download Raw Dataset
Downloads `markets.parquet`, `predictions.parquet`, and all `ohlcv_5m/` Parquet partitions from `vgregoire/polymarket-users` into `data/raw/`:
```bash
python scripts/download_data.py
```

### Step 3: Run the Automated 2×2 Benchmark Matrix
Executes `single_S1`, `distributed_S1`, `single_S2`, and `distributed_S2` in sequence—resetting `garage-data` and `iceberg-catalog-data` volumes between runs, launching the target Compose topology (`docker-compose.yml` + `docker-compose.single.yml` or `docker-compose.distributed.yml`), submitting Stages 1–4, and collecting Spark History Server telemetry:
```bash
python scripts/run_benchmarks.py
```
*(To inspect commands without running containers: `python scripts/run_benchmarks.py --dry-run`.)*

### Step 4: Manual Cluster Launch (Optional)
To bring up either topology interactively:
```bash
# Single-node cluster
docker compose -f docker-compose.yml -f docker-compose.single.yml up -d

# Distributed 2-worker cluster
docker compose -f docker-compose.yml -f docker-compose.distributed.yml up -d
```

### Step 5: Generate Charts & Run Automated QA Validation
```bash
python scripts/generate_charts.py
python -m unittest -v tests/test_pipeline_validation.py
```

---

## 5. Key Results Snapshot

- **Runtime & Speedup:** Single-node completed S1 in **138.94 s** (`132,240 bars/s`) and S2 in **317.67 s** (`204,842 bars/s`), while the 2-worker distributed cluster completed S1 in **151.56 s** (**0.9167×**) and S2 in **354.59 s** (**0.8959×**).
- **Iceberg Pruning:** On a 3-month Politics audit window (`2024-09-01` to `2024-12-01`), Iceberg manifest/partition pruning skipped **75.0%** (`9/12` files) at S1 and **92.68%** (`38/41` files) at S2.
- **Prediction Accuracy (S2, `394,934` winning markets, `21,414,824` bars >= 1h):** **Weather** ranked #1 (**86.44%** mean winning-outcome price, `n=18,475`), followed by **Tech** (**83.92%**), **Culture** (**83.71%**), **Finance** (**78.80%**), **Politics** (**78.27%**), **Sports** (**71.72%**), and **Crypto** (**64.67%**).

See [docs/experimental_report.md](docs/experimental_report.md) for full tables and analysis.

---

## 6. Oral-Defense Methodological Notes

1. **Why `bar_price = (open + close) / 2`:** Using the midpoint of each 5-minute candle reduces bid-ask bounce and single-trade endpoint jitter on the closing tick while guaranteeing `bar_price ∈ [0, 1]`.
2. **Why `hours_to_close >= 1.0`:** Prediction markets frequently trade near `0.99` after an outcome is already known in the real world but before formal on-chain resolution (`close_time`). Filtering out the final hour before close—and bucketing remaining bars into `>7d`, `1d-7d`, `1h-24h`, and `ALL`—prevents post-event settlement inflation.
3. **Why Two-Level Market Weighting:** Stage 3 first aggregates bars per `(market_id, prediction_id, category, horizon_bucket)`, and Stage 4 averages across markets within each category. This gives every resolved market equal weight rather than letting long-lived, high-frequency markets (e.g., multi-month elections) dominate short-duration markets.
4. **Single-Host Docker I/O Caveat:** Because Garage S3, Iceberg REST, Spark Master, and both Spark Workers run on one physical host, distributed execution shares host disk I/O and Docker bridge bandwidth while splitting the 8 GB RAM budget into two `2560m` JVMs—triggering earlier memory/disk spill (`8,704.0 MB` memory / `1,659.1 MB` disk at S2) and explaining the sub-linear `0.90×` speedup vs. a single `6g` executor.
