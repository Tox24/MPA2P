# Project Proposal

**Title:** Market Prediction Accuracy Analysis on Polymarket Data
**Format:** Individual Project | **Templates:** D (Analytical Data Management) & A (Batch Processing)

---

## 1. Problem & Big Data Characteristic
- **Problem:** Prediction market shares trade between `0.00` and `1.00` USDC, reflecting the market's implied probability that an outcome will occur. Using 5-minute OHLCV price candles (`ohlcv_5m`) to smooth out tick-by-tick quote oscillation (with acceptable data reduction), the goal is to measure **Polymarket's prediction accuracy rate by category**: for every winning outcome (`winner = True`), we compute its average (and volume-weighted) price prior to settlement and its prediction error (`1.0 - avg_price`), excluding final-hour post-event settlement noise, and aggregate across event categories (*Politics, Sports, Crypto, Finance, Tech, Culture, Weather*) and time horizons to find which categories are predicted most accurately.
- **Big Data V — Volume:** The source dataset ([`vgregoire/polymarket-users`](https://huggingface.co/datasets/vgregoire/polymarket-users)) spans **~3.12B rows (~243 GB Parquet)** overall. Our three selected tables contain **65.07M 5-minute OHLCV bars** (`ohlcv_5m`, 3.25 GB uncompressed across 2022–2026), **1.46M conditional tokens** (`predictions`), and **729K markets** (`markets`), requiring large-scale filtering, joining, and two-stage grouping across tens of millions of bars and hundreds of thousands of markets.

## 2. Dataset & Intended Workload
- **Source Tables (`vgregoire/polymarket-users` — 3 Separate Normalized Iceberg Tables):** `ohlcv_5m` (5-minute price & volume candles), `predictions` (conditional token lookup & `winner` flag), and `markets` (categories & close times).
- **4-Stage Analytical Lakehouse Workload:**
  1. **Curated 3-Table Ingestion:** Load raw Parquet files into 3 separate Iceberg tables in Garage S3 (`ohlcv_5m` partitioned by `months(timestamp)`, plus `predictions` and `markets`), align `market_id` types (`str` → `int64`), validate price bounds, and compute `bar_price = (open + close) / 2`.
  2. **Iceberg Table Management (`MERGE INTO` + Time Travel):** Simulate asynchronous market settlement via transactional `MERGE INTO` on `predictions` and `markets` (Snapshot S₁ → S₂) without rewriting `ohlcv_5m`, then run `VERSION AS OF` time-travel queries comparing pre- vs. post-settlement coverage and accuracy.
  3. **Pre-Join Filtering & 3-Table Spark Join:** Push early filters (`winner = True`, date windows, categories) down to Iceberg manifests/partitions so Spark prunes `.parquet` files before reading, join `ohlcv_5m` with filtered `predictions` and `markets`, exclude final-hour settlement noise (`hours_to_close >= 1`), and assign horizon buckets (`>7d`, `1d–7d`, `1h–24h`).
  4. **Two-Level Gold Aggregation:** Group 65M bars per `(market_id, prediction_id, category, horizon_bucket)` to compute each winning market's average price, volume-weighted average price (`vwap`), prediction error (`1.0 - avg_price`), and volatility (`stddev`), then aggregate across categories to materialize `gold.market_accuracy` and `gold.category_accuracy_summary`.

## 3. Course Modules Integrated
1. **Large-Scale Analytical Data Management (Parquet + Apache Iceberg):** Stores `.parquet` data files and metadata across 3 normalized Iceberg tables on S3 object storage, providing hidden partitioning, manifest pruning, ACID `MERGE INTO` upserts, and snapshot time travel.
2. **Batch Processing (Apache Spark / Spark SQL):** Executes pre-join filtering, 3-table distributed joins, and two-level market/category aggregations over Iceberg tables.
- **Integration:** Keeping the 3 tables separated in Iceberg allows Spark to push filters down to Iceberg manifests and partitions before shuffling data, while `MERGE INTO` updates small resolution tables cleanly and Spark commits atomic Gold snapshots.

## 4. Distributed Architecture & Motivation
- **Docker Compose Stack:** **Garage S3** (`dxflrs/garage`, lightweight Rust S3 store with `replication_factor = 1` and path-style addressing, ~50–150 MB RAM) + **Apache Iceberg REST Catalog** (`apache/iceberg-rest-fixture`) + **Apache Spark** (Master + configurable Workers).
- **Why Distribution:** Partitioning `ohlcv_5m` by month (`months(timestamp)`) in Iceberg creates independent `.parquet` files that multiple Spark workers can scan concurrently, allowing us to evaluate how distributing the 3-table join and 65M-row per-market shuffle compares against a single node with the same total resources.

## 5. Experimental Evaluation Plan
- **Configurations (Docker resource-capped, equal total resources):**
  - **Single-Node Baseline:** 1 Spark Worker (`4 vCPU, 8 GB RAM`).
  - **Distributed Cluster:** 2 Spark Workers (`2 × [2 vCPU, 4 GB RAM]` = `4 vCPU, 8 GB RAM` total), isolating the trade-offs of distributed execution and inter-worker shuffle overhead under the same total compute budget.
- **Two Volume Scales:** **S₁ (1-year slice, ~15–20M 5m bars)** vs. **S₂ (Full 2022–2026 dataset, ~65M 5m bars)**.
- **Metrics:** Per-stage and total execution time (s), speedup (`T_single / T_distributed`), throughput (bars/s), Iceberg pruned file counts, and Spark shuffle/disk-spill volume (MB), interpreting results with respect to shared single-host Docker disk and network I/O.

## 6. AI Disclosure
Google Antigravity (Gemini) was used as a collaborative assistant for discussing architectural trade-offs and polishing documentation; a dedicated slide in the final presentation will detail all AI tools used and their scope.
