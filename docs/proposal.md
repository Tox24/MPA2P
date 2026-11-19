# Large-Scale Data Management — Project Proposal (R7)

**Project Title:** Market Prediction Accuracy Analysis on Polymarket Data
**Format:** Individual Project
**Reference Templates:** Template D (Large-Scale Analytical Data Management) & Template A (Large-Scale Batch Data Processing)

---

## 1. Application Problem and Big Data Characteristics (R1)

### 1.1 Problem Statement
Prediction market shares trade between `0.00` and `1.00` USDC, representing the market's implied probability that an outcome will occur. A clear empirical question is **market prediction accuracy across domains**: *for outcomes that actually win (`winner = True`), how close was Polymarket's average share price to `1.00` prior to settlement—and which event categories (Politics, Sports, Crypto, Finance, Tech, Culture, Weather) exhibit the highest prediction accuracy and lowest error (`1.0 - avg_price`)?*

Using 5-minute OHLCV price candles (`ohlcv_5m`) smooths out noisy tick-by-tick quote oscillation with acceptable data reduction while preserving full multi-year market dynamics. Answering this question rigorously from raw records presents concrete data management challenges:
1. Price bars (`ohlcv_5m`), outcome resolution flags (`predictions`), and category/lifecycle metadata (`markets`) live across separate tables that must be kept normalized for efficient pre-join filtering, joined across tens of millions of bars, filtered for post-event settlement bias (`hours_to_close >= 1`), and aggregated in two stages (first per winning market, then by category) so long-lived markets do not outweigh shorter ones.
2. Markets trade while unresolved (`winner` is null) and settle asynchronously later, requiring transactional in-place updates (`MERGE INTO`) on resolution tables and reproducible historical snapshots (time travel) without rewriting tens of millions of historical price bars.

### 1.2 Addressed Big Data V: Volume
The project primarily addresses **Volume**:
- The source dataset ([`vgregoire/polymarket-users`](https://huggingface.co/datasets/vgregoire/polymarket-users)) spans **~3.12 billion rows (~243 GB total Parquet storage)** from November 2022 to March 2026.
- Our three selected tables comprise **65.07 million 5-minute OHLCV bars** (`ohlcv_5m`, 3.25 GB uncompressed), **1.46 million conditional tokens** (`predictions`), and **729 thousand markets** (`markets`). Evaluating prediction accuracy across the full 3.5-year history requires filtering, joining, and two-stage grouping tens of millions of fine-grained candle records across hundreds of thousands of markets.

---

## 2. Dataset and Intended Workload (R4 & R5)

### 2.1 Data Source
We ingest three unaggregated tables from the open academic dataset [**`vgregoire/polymarket-users`**](https://huggingface.co/datasets/vgregoire/polymarket-users) (Akey, Grégoire, Harvie, & Martineau, 2026, CC-BY-4.0) as **three separate normalized Iceberg tables**:

| Iceberg Table | Granularity & Size | Key Attributes Used |
| :--- | :--- | :--- |
| **`ohlcv_5m`** | 5-minute conditional-token price bars (`ohlcv_5m/year=YYYY/month=MM/day=DD/data.parquet`; 65.07M rows, 1.13 GB compressed / 3.25 GB uncompressed) | `prediction_id`, `timestamp`, `market_id`, `open`, `high`, `low`, `close`, `volume`, `trade_count` |
| **`predictions`** | Conditional token lookup (1.46M rows, 119.7 MB compressed) | `prediction_id`, `market_id` (`int64`), `outcome`, `outcome_idx`, `n_outcomes`, `winner` |
| **`markets`** | Market-level reference metadata (729K rows, 22.6 MB compressed) | `market_id` (`int64`), `event_id`, `category`, `outcome_yes`, `market_start_time`, `close_time`, `expiration_time`, `has_fee` |

### 2.2 Intended Analytical Lakehouse Workload
1. **Stage 1 — Curated 3-Table Ingestion & Normalization:** Load raw Parquet files into **3 separate Iceberg tables** (`ohlcv_5m`, `predictions`, `markets`) stored on Garage S3 (`ohlcv_5m` partitioned by `months(timestamp)`). Align `market_id` types (`str` → `int64`), validate price bounds (`0 <= open, close <= 1`), and compute per-bar representative price `bar_price = (open + close) / 2`.
2. **Stage 2 — Iceberg ACID Table Management (`MERGE INTO` & Time Travel):** Simulate asynchronous market settlement by loading an initial snapshot with unresolved markets (`winner IS NULL`, Snapshot S₁), then executing a transactional `MERGE INTO` on `predictions` and `markets` as outcomes settle (Snapshot S₂)—updating only the small lookup tables without rewriting `ohlcv_5m`. Execute `VERSION AS OF` time-travel queries to compare pre-settlement vs. post-settlement coverage and category accuracy.
3. **Stage 3 — Pre-Join Filtering & Distributed 3-Table Join:** Push early filters (`predictions.winner = True`, target date windows/categories) into Iceberg manifests and partitions so Spark skips irrelevant `.parquet` files before reading. Join `ohlcv_5m` with filtered `predictions` (on `prediction_id`) and `markets` (on `market_id`), compute `hours_to_close = (close_time - timestamp) / 3600`, exclude final-hour post-event settlement noise (`hours_to_close >= 1`), and assign horizon buckets (`>7d`, `1d–7d`, `1h–24h`).
4. **Stage 4 — Two-Level Aggregation into Gold Tables (`gold.market_accuracy`, `gold.category_accuracy_summary`):**
   - **Level 1 (Per Winning Market × Horizon):** Group 5-minute bars by `(market_id, prediction_id, category, horizon_bucket)` to compute each winning market's simple and volume-weighted average price (`avg_price`, `vwap`), `prediction_error = 1.0 - avg_price`, and price volatility (`stddev(close)`), ensuring long-lived markets do not dominate shorter ones.
   - **Level 2 (By Category & Horizon):** Aggregate per-market accuracy and error across categories (*Politics, Sports, Crypto, Finance, Tech, Culture, Weather*) and time horizons to rank which categories Polymarket predicts most accurately.

---

## 3. Course Modules Integrated (R3)

The project integrates two core course modules whose interaction shapes both the system design and experimental behavior:

1. **Large-Scale Analytical Data Management (Core — Template D):**
   - Data is stored as **`.parquet` data files + Iceberg metadata** across **3 normalized Apache Iceberg tables** (plus compact Gold result tables) over S3-compatible object storage (**Garage**, `replication_factor = 1`), exposed via the official **Apache Iceberg REST Catalog**.
   - Exploits Iceberg hidden partitioning (`months(timestamp)`), manifest-based file pruning, ACID transactional updates (`MERGE INTO`), and snapshot isolation (time-travel queries via `VERSION AS OF`).
2. **Batch Processing (Second Module — Template A):**
   - **Apache Spark / Spark SQL** serves as the distributed processing engine executing pre-join filtering, 3-table distributed joins, and two-level market/category aggregations across the Iceberg tables.
   - **Module Interaction:** Keeping the 3 tables normalized in Iceberg lets Spark push predicates down to Iceberg manifests and partitions *before* shuffling data—pruning `.parquet` files on `ohlcv_5m` and joining filtered `predictions`/`markets`—while `MERGE INTO` updates small resolution tables cleanly and Spark commits atomic Gold accuracy snapshots back to S3.

---

## 4. Proposed Distributed Architecture & Motivation for Distribution (R2, R4, R6)

### 4.1 Containerized Lakehouse Topology (Docker Compose)
All components run in reproducible, resource-limited Docker containers configured via `docker-compose.yml` and `.env`:
- **Object Storage Layer (`garage`):** Lightweight, actively maintained open-source S3-compatible object store written in Rust (`dxflrs/garage`, `replication_factor = 1`, ~50–150 MB RAM footprint, path-style S3 access enabled, zero JVM overhead) storing `.parquet` data files and Iceberg metadata objects.
- **Catalog Layer (`iceberg-rest`):** Official `apache/iceberg-rest-fixture` container managing atomic Iceberg table commits and snapshot metadata against Garage S3.
- **Compute Layer (`spark-master` + configurable `spark-worker` nodes):** Apache Spark cluster with explicit Docker CPU and memory limits executing the PySpark / Spark SQL pipeline.

### 4.2 Aspects Motivating Distribution (R2)
- **Parallel Scan & Partition Pruning:** Iceberg splits `ohlcv_5m` (65M rows) into independent month-partitioned `.parquet` files tracked by manifest lists, allowing multiple Spark workers to prune and read disjoint partitions concurrently.
- **Distributed Shuffle & Two-Level Grouping:** Joining 65M 5-minute bars against 1.46M tokens and 729K markets and executing a high-cardinality hash aggregation across hundreds of thousands of `(market_id, prediction_id, horizon_bucket)` groups requires large shuffle buffers. Distributing execution across multiple workers pools memory (`2 × 4 GB` vs. `1 × 4 GB`), reducing disk spill overhead during shuffle-heavy stages.

---

## 5. Planned Experimental Evaluation (R5)

### 5.1 System Configurations & Resource Constraints Justification
To evaluate both **horizontal scale-out speedup** and **iso-resource distribution overhead** on a single physical host, we compare three Docker resource configurations across two dataset scales:

| Configuration | Spark Worker Topology | Per-Worker Limits | Total Compute Budget | Analytical Purpose (R5 Justification) |
| :--- | :--- | :--- | :--- | :--- |
| **Config A — Single-Node Baseline (Per-Node Match)** | 1 Spark Worker | `2 vCPU, 4 GB RAM` | `2 vCPU, 4 GB RAM` | Reasonable single-node baseline matching the exact per-node limits of one cluster worker. |
| **Config B — Distributed Cluster (Scale-Out)** | 2 Spark Workers | `2 vCPU, 4 GB RAM` each | `4 vCPU, 8 GB RAM` | Evaluates horizontal scale-out benefits (`Config A vs. Config B`) when data and shuffle buffers are partitioned across two nodes. |
| **Config C — Single-Node Equal-Total (Iso-Resource)** | 1 Fat Spark Worker | `4 vCPU, 8 GB RAM` | `4 vCPU, 8 GB RAM` | Matches the total CPU/RAM of Config B (`Config C vs. Config B`) to isolate inter-container network shuffle and serialization overhead. |

### 5.2 Workload Scales (Volume Tiers)
- **Scale S₁ (Medium — 1-Year Slice):** ~15–20 million `ohlcv_5m` bars + matching `predictions` and `markets`. Fits comfortably in memory on a single node to highlight coordination and shuffle startup costs.
- **Scale S₂ (Large — Full 2022–2026 Dataset):** All ~65.07 million `ohlcv_5m` bars (3.25 GB uncompressed) + all 1.46M `predictions` and 729K `markets`. Induces memory pressure and shuffle spilling on Config A (`4 GB RAM`), demonstrating how distributed execution (Config B) scales with volume.

### 5.3 Evaluation Metrics
1. **Execution Time & Speedup:** Wall-clock time (seconds) per pipeline stage (Stage 1 Ingestion, Stage 2 `MERGE INTO` + Time Travel, Stage 3 Filtered 3-Table Join, Stage 4 Two-Level Gold Aggregation) and overall speedup (`T_single / T_distributed`).
2. **Throughput:** Processed 5-minute bars per second.
3. **Shuffle & Spill Telemetry:** Total shuffle write/read bytes (MB), disk spill bytes (MB), and Iceberg pruned file counts recorded from the Spark History Server / REST API.
4. **Single-Host Caveat Analysis (R2 & R6):** Explicit interpretation of container contention on shared host storage I/O and loopback networking.

---

## 6. Use of AI Tools Disclosure (R8)

In accordance with **R8**, Google Antigravity (Gemini) was used as a collaborative assistant for discussing architectural trade-offs, verifying syllabus compliance, scaffolding Docker/Spark configurations, and polishing documentation. A dedicated slide in the final presentation will detail all AI tools used and their exact scope.
