# Large-Scale Data Management — Project Design & Brainstorming Notes

## 1. Mandatory Syllabus Constraints (R1–R8)

- **Big Data Vs (R1):** Must address at least one V and prove how it shapes the technical challenge (merely using a large or multi-format dataset is insufficient).
- **Role of Distribution (R2 & R5):** Compare a distributed multi-node setup against a *reasonable* single-node baseline (same per-node limits or same total resources) across two workload scales or cluster configurations, measuring execution time, throughput, or latency.
- **Course Module Integration (R3):** Requires **at least 2** meaningfully integrated modules (where design, implementation, or experimental results depend on their interaction). Keep scope tight—do not over-engineer 3+ subsystems.
- **Execution Environment (R6):** All configurations **must** be reproducible via resource-limited Docker containers (mandatory, not optional), explicitly documenting single-host container contention caveats.
- **Proposal & Oral Defense (R7 & R8):** Requires instructor approval before implementation, explicit disclosure of AI tool usage on a dedicated presentation slide, and individual mastery of all architectural and experimental choices.

---

## 2. Project Scope, Dataset & Big Data Framing

- **Project Format:** **Individual Project** (single student responsible for full design, implementation, and experimental evaluation).
- **Domain Theme & Core Question:** **Market Prediction Accuracy Analysis on Polymarket Data** — measuring how accurately prediction-market prices anticipate real-world outcomes across categories (*Politics, Sports, Crypto, Finance, Tech, Culture, Weather*). By using 5-minute OHLCV candles (`ohlcv_5m`) instead of raw tick-by-tick trades, we smooth out short-term quote oscillation (with acceptable data reduction), compute each winning outcome's average price and prediction error (`1.0 - avg_price`) prior to close, and rank which categories achieve the highest prediction accuracy rate.
- **Selected Dataset:** [**`vgregoire/polymarket-users`**](https://huggingface.co/datasets/vgregoire/polymarket-users) (companion dataset to *Who Wins and Who Loses In Prediction Markets? Evidence from Polymarket*, 2026).
  - **Total Repository Scale:** ~243 GB total Parquet storage (~3.12 billion rows across all 19 subsets) spanning Nov 2022 – Mar 2026.
  - **Selected Source Tables (3 Normalized Lakehouse Tables):**
    1. `ohlcv_5m/year=YYYY/month=MM/day=DD/data.parquet` (**65.07M rows** / 1.13 GB compressed / 3.25 GB uncompressed): 5-minute conditional-token price bars (`prediction_id`, `timestamp`, `market_id`, `outcome`, `open`, `high`, `low`, `close`, `volume`, `trade_count`).
    2. `predictions.parquet` (**1.46M rows** / 119.7 MB compressed / 248.5 MB uncompressed): Conditional token-to-market lookup (`prediction_id`, `market_id` as `int64`, `outcome`, `outcome_idx`, `n_outcomes`, `negative_token`, `winner`).
    3. `markets.parquet` (**729K rows** / 22.6 MB compressed / 61.0 MB uncompressed): Market metadata (`market_id` as `int64`, `question`, `category`, `event_id`, `outcome_yes`, `market_start_time`, `close_time`, `expiration_time`, `can_close_early`, `taker_base_fee`, `has_fee`).
- **Target Big Data Vs (R1):**
  - **Volume (Primary):** 65.07 million 5-minute price bars spanning 3.5 years of Polymarket history joined against 1.46M conditional tokens and 729K markets, scaled across two deterministic benchmark tiers (1-year slice vs. full 2022–2026 history).
- **Methodological Safeguards (Oral Defense Ready):**
  - **Eliminating Post-Event Settlement Bias:** Markets often continue trading near `0.99` after a real-world event concludes while awaiting formal resolution (`close_time`). Computing `hours_to_close = (close_time - timestamp) / 3600` and excluding the final hour (`hours_to_close >= 1`)—plus bucketing into `>7d`, `1d–7d`, and `1h–24h`—keeps the metric simple while preventing artificial inflation.
  - **Two-Level Aggregation (Fair Market Weighting):** Averaging bars *per winning market* first before averaging *by category* prevents long-lived, high-frequency markets (e.g., multi-month elections) from dominating shorter markets.

---

## 3. Finalized Architecture — Normalized 3-Table Lakehouse: Garage (S3) + Apache Iceberg + Apache Spark (Templates D & A)

- **Why 3 Separate Normalized Iceberg Tables Instead of One Pre-Joined Table:**
  - Rather than duplicating `markets` and `predictions` metadata across all 65M `ohlcv_5m` rows in a wide Silver table, we store **`ohlcv_5m`**, **`predictions`**, and **`markets`** as **3 separate normalized Iceberg tables** in Garage S3, and materialize only compact aggregated **Gold** result tables.
  - **Query & Join Advantages:**
    1. **Zero Redundant Storage:** Price bars are stored once (`replication_factor = 1` in Garage S3), and the entire 2022–2026 history downloads in just ~1.27 GB compressed.
    2. **Pre-Join Filtering & Iceberg Pruning:** Spark pushes filters (`winner = True`, date ranges, target categories) down to Iceberg manifests and partitions *before* joining—pruning `.parquet` files on `ohlcv_5m` and broadcasting/joining filtered `predictions` and `markets`.
    3. **Clean ACID `MERGE INTO`:** When markets resolve (`winner` changes from `NULL` to `True`/`False`), `MERGE INTO` updates only the small `predictions` and `markets` tables cleanly without rewriting 65M price bars.
- **Course Modules Integrated (R3):**
  1. **Large-Scale Analytical Data Management:** Organizing the 3 normalized tables and Gold outputs in a decoupled Lakehouse on S3-compatible object storage using **Parquet** + **Apache Iceberg** (hidden partitioning, manifest pruning, ACID `MERGE INTO` updates, and snapshot time travel).
  2. **Batch Processing:** **Apache Spark / Spark SQL** executing schema normalization, pre-join filtering, distributed 3-table joins, two-level market/category aggregations, and time-horizon bucketing across the Iceberg tables.
- **Open-Source Technology Choices & 2026 Ecosystem Rationale:**
  - **Object Storage — Garage S3 (`dxflrs/garage`):** Lightweight Rust S3-compatible object store (~50–150 MB RAM, AGPLv3, zero JVM overhead, `replication_factor = 1`), chosen over archived MinIO Community Edition (Feb 2026). Garage stores both `.parquet` data files and Iceberg metadata objects (`metadata/*.json`, `*.avro`).
    - *Important Configuration Note:* Garage strictly uses **path-style addressing** (`http://garage:3900/<bucket>`), so both Spark Hadoop (`spark.hadoop.fs.s3a.path.style.access=true`) and Iceberg `S3FileIO` (`s3.path-style-access=true`, `s3.region=garage`) must explicitly enable path-style access, with a lightweight init script setting up the single-node layout/bucket/key on startup.
  - **Iceberg Catalog — Official Apache Iceberg REST Catalog (`apache/iceberg-rest-fixture`):** 100% Apache 2.0 open source under the Apache Software Foundation, tracking metadata pointers for all Lakehouse tables.
  - **Compute Engine — Apache Spark (Master + Configurable Workers):** Evaluates single-node vs. multi-worker distributed execution (R2 & R5) without storage-layer JVM contention.

---

## 4. 4-Stage Lakehouse Analytical Pipeline

1. **Stage 1 — Curated 3-Table Ingestion & Normalization (`lakehouse.ohlcv_5m`, `predictions`, `markets`):**
   - Load raw Parquet slices into 3 separate Iceberg tables stored on Garage S3 (`ohlcv_5m` partitioned by `months(timestamp)`, plus `predictions` and `markets` lookup tables).
   - Resolve source schema inconsistencies during ingestion: cast string `market_id` in `ohlcv_5m` to `int64`, validate price bounds (`0 <= close <= 1`, `0 <= open <= 1`), and compute per-bar representative price `bar_price = (open + close) / 2`.
2. **Stage 2 — Iceberg ACID Table Management (`MERGE INTO` + Snapshot Time Travel):**
   - Demonstrate Template D table management on the normalized tables: load an initial pre-settlement snapshot where recent markets are unresolved (`predictions.winner IS NULL`, `markets.outcome_yes IS NULL` — Snapshot S₁), then execute an ACID **`MERGE INTO` on `predictions` and `markets`** as market outcomes settle (Snapshot S₂) without rewriting `ohlcv_5m`.
   - Execute Iceberg **Time Travel (`VERSION AS OF S₁` vs. `VERSION AS OF S₂`)** queries against `predictions` and `markets` to compare resolved-market coverage and category accuracy before vs. after settlement.
3. **Stage 3 — Pre-Join Filtering & 3-Table Spark Join:**
   - Push early filters (`predictions.winner = True`, target date windows/categories) down to Iceberg manifests and partitions so Spark skips irrelevant `.parquet` files before reading.
   - Join `ohlcv_5m` with filtered `predictions` (on `prediction_id`) and `markets` (on `market_id`), compute `hours_to_close = (close_time - timestamp) / 3600`, filter out final-hour post-event settlement noise (`hours_to_close >= 1`), and assign time-to-close horizon buckets (`>7d`, `1d–7d`, `1h–24h`).
4. **Stage 4 — Two-Level Aggregation into Gold Tables (`gold.market_accuracy`, `gold.category_accuracy_summary`):**
   - **Level 1 (Per Winning Market × Horizon):** Distributed group-by over `(market_id, prediction_id, category, horizon_bucket)` computing each winning market's simple and volume-weighted average price (`avg_price`, `vwap`), `prediction_error = 1.0 - avg_price`, and price volatility (`stddev(close)`).
   - **Level 2 (By Category & Horizon):** Aggregate per-market accuracy and prediction error by `category` (*Politics, Sports, Crypto, Finance, Tech, Culture, Weather*) and `horizon_bucket`, ranking which Polymarket categories achieve the highest prediction accuracy rate.

---

## 5. Experimental Evaluation Design (R5 & R6)

- **Equal-Total-Resources Cluster Comparison (Docker Resource-Capped, Evaluated at Both Volume Scales):**
  1. **Single-Node Baseline:** 1 Spark Worker container (`4 vCPU, 8 GB RAM`).
  2. **Distributed Cluster:** 2 Spark Worker containers (`2 × [2 vCPU, 4 GB RAM]` = `4 vCPU, 8 GB RAM` total).
  - *Justification (R5):* Matching the exact total CPU and RAM budget (`4 vCPU, 8 GB RAM`) isolates the trade-offs of distributed execution—concurrent scanning of month-partitioned Iceberg `.parquet` files vs. inter-worker network shuffle, serialization, and per-worker memory partitioning—while interpreting results with respect to shared single-host Docker disk and network I/O.
- **Two Deterministic Dataset Volume Tiers:**
  - **Scale S₁ (1-Year Slice):** ~15–20M `ohlcv_5m` bars + matching `predictions` and `markets`. Fits comfortably in memory to expose coordination and inter-worker shuffle overhead.
  - **Scale S₂ (Full 2022–2026 Dataset):** All ~65.07M `ohlcv_5m` bars (3.25 GB uncompressed) + all 1.46M `predictions` and 729K `markets`. Scales up scan, 3-table join, and per-market shuffle volume to evaluate how distributed execution and potential per-worker disk spilling behave under full workload volume.
- **Performance Metrics Collected:**
  - Per-stage and total **wall-clock execution time (seconds)** and **speedup ratio** (`T_single / T_distributed`).
  - **Throughput** (processed 5-minute bars / second).
  - Iceberg **pruned file counts** and Spark stage telemetry via Spark REST API / History Server: **shuffle write/read volume (MB)** and **disk-spill volume (MB)**, interpreted with respect to shared single-host Docker disk and network I/O.

---

## 6. Resolved Decisions Summary & AI Tool Disclosure Log (R8)

### All Design Decisions Resolved

1. **Project Format:** Individual project.
2. **Scope & Core Goal:** **Market Prediction Accuracy Analysis on Polymarket Data** — computing each winning outcome's average (and volume-weighted) price and prediction error (`1.0 - avg_price`) from 5-minute OHLCV candles to rank which categories (*Politics, Sports, Crypto, Finance, Tech, Culture, Weather*) Polymarket predicts most accurately.
3. **Dataset & Storage Model:** `vgregoire/polymarket-users` stored as **3 separate normalized Iceberg tables** (`ohlcv_5m`, `predictions`, `markets`) + compact **Gold** summary tables (avoiding tick-by-tick oscillation noise and redundant Silver storage while enabling pre-join Iceberg filtering).
4. **Big Data V (R1):** **Volume** (65.07M 5-minute bars across 3.5 years, benchmarked at 1-year vs. full-dataset scales).
5. **Course Modules (R3):** **Large-Scale Analytical Data Management (Parquet + Apache Iceberg)** + **Batch Processing (Apache Spark / Spark SQL)** (Templates D & A).
6. **Lakehouse Storage & Catalog Topology:** **Garage S3 (`dxflrs/garage`, `replication_factor = 1`)** + **Official Apache Iceberg REST Catalog (`apache/iceberg-rest-fixture`)** + **Apache Spark**.
7. **Iceberg Table-Management Capability (Template D):** **Transactional Updates (`MERGE INTO` on `predictions`/`markets`) + Snapshot Time Travel (`VERSION AS OF`)**.
8. **Spark Pipeline Stages:** 4-stage normalized Lakehouse workflow (Curated 3-Table Ingestion → `MERGE INTO` & Time Travel → Filtered 3-Table Join & Horizon Assignment → Two-Level Market & Category Accuracy Aggregation).
9. **R5 Experimental Matrix:** 2 Equal-Total-Resource Configurations (`Single-Node Baseline: 1×[4 vCPU, 8 GB RAM]` vs. `Distributed Cluster: 2×[2 vCPU, 4 GB RAM]`) × 2 Volume Scales (S₁: 1-year slice / ~15–20M bars vs. S₂: full 2022–2026 / ~65M bars).

### AI Tool Disclosure Log (Maintained for R8 Presentation Slide)

- **Google Antigravity (Gemini):** Used as a collaborative assistant for discussing architectural trade-offs (`/grill-me`), verifying syllabus alignment (R1–R8, Templates D & A), comparing open-source Lakehouse storage/catalog options (Garage S3 vs. SeaweedFS / archived MinIO CE; 3-table normalized Iceberg layout), and polishing documentation. A dedicated slide in the final presentation will detail all AI tools used and their scope.
