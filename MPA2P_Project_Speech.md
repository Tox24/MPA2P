# MPA2P — Oral Presentation Script & Defense Guide

**Presenter:** Torresi Flavio (Matricola `2044116`)  
**Course:** Large-Scale Data Management — A.Y. 2026–2027 (Sapienza Università di Roma)  
**Presentation Pack:** `MPA2P_Project_Presentation.pptx` (10 slides) + `MPA2P_Project_Presentation.pdf`  
**Target Speaking Time:** ~12 minutes (leaves ~8 minutes for oral examination Q&A in a 20-minute slot)  
**Data Synchronization:** Synchronized 100% with the committed benchmark artifacts in `results/benchmark_summary.json`, `results/benchmark_table.csv`, and `results/distributed_S2/category_accuracy.csv`.

---

## Slide 1 — Cover (`MPA2P: Market Prediction Accuracy Analysis on Polymarket Data`)
**Timing:** `[0:00 – 0:45]` *(45 seconds)*

Good morning, everyone. My name is Flavio Torresi, student ID 2044116, and today I am presenting **MPA2P**: *Market Prediction Accuracy Analysis on Polymarket Data*.

This individual project integrates two core modules of the course: **Large-Scale Analytical Data Management** (Template D) and **Large-Scale Batch Data Processing** (Template A).

Using **Apache Spark 3.5.4**, **Apache Iceberg 1.7.1**, and **Garage S3** running entirely inside resource-capped Docker containers, I built a normalized analytical lakehouse over **65.07 million** 5-minute OHLCV price candles with two goals:
1. From a **systems perspective**, to compare single-node versus distributed Spark execution across two dataset scales under an identical **4 vCPU, 8 GB** worker budget.
2. From an **empirical perspective**, to measure how accurately Polymarket prices predict real-world winners across **394,934 resolved markets** and **$20.38 billion** in trading volume.

*[Advance to Slide 2]*

---

## Slide 2 — Research Question & Data Management Challenges
**Timing:** `[0:45 – 2:00]` *(1 minute 15 seconds)*

Let's start with the problem definition. On Polymarket, conditional shares in real-world events trade between **0.00 and 1.00 USDC**, directly encoding the market's implied probability that an outcome will happen. Our research question is: **for outcomes that actually win, how close are pre-close market prices to `1.00`—and which domains are calibrated best?**

Answering that question rigorously from the academic `vgregoire/polymarket-users` dataset introduces three data-management challenges driven primarily by Big Data **Volume**:

1. **Multi-Table Volume:** Our three selected tables span November 2022 to March 2026 and hold **65.07 million** 5-minute OHLCV candles (**3.25 GB** uncompressed), **1.46 million** conditional outcome tokens, and **729.1 thousand** markets. Joining and aggregating across tens of millions of bars is computationally heavy.
2. **Late Asynchronous Settlements:** Markets trade actively while unresolved (`winner = NULL`) and settle days or weeks later. Flattening everything into a single wide table would duplicate metadata 65 million times and force rewriting tens of millions of historical price bars on every settlement batch.
3. **Selective Scans & Measurement Bias:** Scoped queries over a single domain or time window risk scanning all **41 months** of Parquet data without file-level metadata bounds. At the same time, naive price averages are distorted by final-hour `0.99` post-event settlement drift and over-weight multi-month elections relative to 1-day contracts.

*[Advance to Slide 3]*

---

## Slide 3 — Normalized Lakehouse & Anti-Bias Methodology
**Timing:** `[2:00 – 3:15]` *(1 minute 15 seconds)*

Our architecture addresses each of those three challenges directly while linking our two course modules in a technically meaningful way:

- **For Volume:** Instead of a wide denormalized table, we store `ohlcv_5m`, `predictions`, and `markets` as **three normalized Iceberg tables** on Garage S3 (**1.27 GB** compressed) and use distributed **Apache Spark** joins to materialize compact Gold summaries.
- **For Asynchronous Updates:** When held-out markets resolve, Spark runs transactional **Iceberg `MERGE INTO`** statements on the small `predictions` and `markets` tables in-place—requiring **zero rewrites** of the 65.07 million price bars while preserving immutable snapshots for Time Travel audits.
- **For Selective Scans:** We partition `ohlcv_5m` using Iceberg hidden monthly partitioning (`months(timestamp)`) and sort within partitions by `(prediction_id, timestamp)`, allowing Spark to prune irrelevant Parquet files via manifest bounds before reading S3.

*[Point to right burgundy panel]* On the right are our **three methodological safeguards**:
1. Using the candle midpoint `bar_price = (open + close) / 2` to dampen single-trade bid-ask bounce (`0` rows outside `[0, 1]`).
2. Enforcing `hours_to_close >= 1.0` to strip out final-hour `0.99` post-event drift while awaiting formal on-chain settlement.
3. **Two-level equal-market weighting**: averaging bars per winning market first (Level 1), and then averaging across markets per category (Level 2) so multi-month markets never drown out shorter ones.

*[Advance to Slide 4]*

---

## Slide 4 — Decoupled Spark Compute, Iceberg Catalog & Rust S3
**Timing:** `[3:15 – 4:30]` *(1 minute 15 seconds)*

Slide 4 illustrates the containerized topology inside our Docker bridge network under a strict **13.5 GB RAM and 8.5 vCPU** total container cap:

- **Left (`Raw Parquet`):** Source files in `data/raw/` mounted read-only into the cluster.
- **Center (`Apache Spark 3.5.4`):** The **Spark Master** (`2 vCPU, 3 GB`) coordinates either **1 Worker** (`4 vCPU, 8 GB` in our single-node baseline) or **2 Workers** (`2 × [2 vCPU, 4 GB]` in our distributed overlay), while the **Spark History Server** (`:18080`) parses shared event logs to extract exact shuffle, memory-spill, and disk-spill telemetry.
- **Right (Decoupled Lakehouse Storage & Catalog):**
  - Top right: the official **Apache Iceberg 1.7.1 REST Catalog** (`:8181`, backed by SQLite), managing atomic metadata commits and manifest bounds.
  - Bottom right: **Garage S3 v2.6.0** (`:3900`), an actively maintained Rust S3 object store consuming only **~50–150 MB RAM** with **zero JVM overhead**, selected over archived MinIO Community Edition and accessed via path-style S3A and Iceberg `S3FileIO`.

*[Advance to Slide 5]*

---

## Slide 5 — Four-Stage Analytical Lakehouse Pipeline
**Timing:** `[4:30 – 5:50]` *(1 minute 20 seconds)*

Every benchmark run executes four sequential PySpark stages with Adaptive Query Execution enabled and 32 shuffle partitions:

1. **Stage 1 — Ingest & Mask:** Reads raw Parquet (converting `TIMESTAMP(NANOS)` epoch integers to UTC microsecond timestamps and string `market_id` to `int64`), verifies zero prices outside `[0, 1]`, masks the final 30 days of resolutions (`winner = NULL`, `outcome_yes = NULL`), and writes **3 normalized Iceberg tables**, sorting `ohlcv_5m` within monthly partitions.
2. **Stage 2 — MERGE & Audit:** Applies the held-out 30-day outcomes via transactional `MERGE INTO` on `predictions` and `markets`—settling **+54.3K binary markets** with **0 price-bar rewrites**—and runs `VERSION AS OF` Time Travel comparisons.
3. **Stage 3 — Prune & Level-1 Join:** Runs our 3-month Politics pruning audit, pushes `winner = true` and the 7 canonical domain filters into the 3-table join, enforces `hours_to_close >= 1.0`, and aggregates **21.41 million valid bars** into Level-1 accuracy metrics across **394,934 winning markets** and four horizon buckets (`>7d`, `1d–7d`, `1h–24h`, `ALL`).
4. **Stage 4 — Gold Summary:** Computes Level-2 equal-weight category × horizon averages—simple accuracy, VWAP, prediction error, and volatility—committing the **ranked 7×4 Gold Iceberg table** and deterministic CSV/JSON exports.

*[Advance to Slide 6]*

---

## Slide 6 — Why Apache Iceberg? ACID Updates, Time Travel & Pruning
**Timing:** `[5:50 – 7:05]` *(1 minute 15 seconds)*

Slide 6 presents our empirical Template D verification explaining why Apache Iceberg is essential over raw Parquet folders:

1. **Zero Price-Bar Rewrites (`MERGE INTO`):** In Stage 2 at full S2 scale, Iceberg merges **54,343** newly settled binary markets and **392,996** prediction updates in **29.9 seconds** on our distributed cluster. Because lookup tables are normalized, the `ohlcv_5m` snapshot ID stays **100% unchanged**—all 65.07 million price bars remain untouched.
2. **Snapshot Time Travel (`VERSION AS OF`):** Looking at the bottom-left table, querying Snapshot S1 (pre-settlement) versus Snapshot S2 (post-settlement) confirms resolved binary markets grow from `163,757` to `218,100` (`+54,343`) and winning predictions rise from `471,296` to `667,794` (**`+196,498`**), enabling reproducible historical audits.
3. **Manifest & Month-Partition Pruning:** Looking at the stacked column chart on the right, when we execute a 3-month Politics audit query (`Sep–Dec 2024`), Iceberg manifest bounds prune **9 of 12 Parquet files (75.0%)** at S1 and **38 of 41 Parquet files (92.7%)** at S2—scanning just **3 files** (`687,016` rows) at both scales.

*[Advance to Slide 7]*

---

## Slide 7 — Two Workload Scales × Two Equal-Budget Topologies
**Timing:** `[7:05 – 8:15]` *(1 minute 10 seconds)*

To evaluate distribution rigorously without biasing the baseline, we run a **2 × 2 experimental matrix**—four automated end-to-end runs starting from freshly wiped S3 and catalog volumes:

- **Workload Scale S1 (1-Year Slice, Jul 2024 – Jun 2025):** **18.37 million** bars and **41.0K** markets across 12 monthly files. Fits inside a single `6g` JVM heap with **0 MB spill**, isolating baseline coordination and shuffle cost.
- **Workload Scale S2 (Full History, Nov 2022 – Mar 2026):** **65.07 million** bars, **1.46M** tokens, and **729.1K** markets across 41 monthly files—a **3.54×** volume increase that puts real pressure on joins, sorting, and executor memory.

Both cluster topologies receive an **identical total worker budget of 4.0 vCPUs and 8.0 GB RAM**:
- **Single-Node Baseline:** `1 Worker × [4 vCPU, 8 GB]` with a single unified `6g` executor heap.
- **Distributed Cluster:** `2 Workers × [2 vCPU, 4 GB]` with two `2560m` executor heaps.

Holding total compute and RAM strictly equal isolates the pure architectural trade-offs of distributing data and tasks across containers.

*[Advance to Slide 8]*

---

## Slide 8 — System Performance & Distribution Trade-Offs
**Timing:** `[8:15 – 9:40]` *(1 minute 25 seconds)*

Slide 8 shows the per-stage runtime chart on the left and Spark History Server root-cause telemetry on the right:

- At **Scale S1**, Single-Node finished in **147.9 seconds** (`124.3k bars/s`) versus **166.0 seconds** (`110.7k bars/s`) on 2 Workers—a **0.89×** speedup.
- At **Scale S2**, throughput jumped by **+48%** to **184.5k bars/s** (`352.7s` single-node) as fixed Spark startup costs amortized over 65.07 million bars. Crucially, on the 2-Worker cluster (`364.6s`, `178.5k bars/s`), overall speedup improved from `0.89×` to **0.97×**—closing within **3.4%** of the single-node baseline—and **Stage 2 `MERGE INTO` actually ran 1.31× faster distributed** (`29.9s` vs. `39.3s`). Stage 1 ingestion and month-sorting dominates runtime (65–73%).

Why does equal-budget distribution on one host run 3–11% slower end-to-end? Spark telemetry identifies three mechanisms:
1. **JVM Heap Split & `+40.1%` Disk Spill:** Splitting one `6g` JVM into two `2560m` JVMs shrinks unified sort/join memory, raising S1 disk spill from `0 → 86.2 MB` and S2 disk spill from **1.19 GB → 1.66 GB** (`+47.8%` memory spill, `5.89 → 8.70 GB`).
2. **6.72 GB Bridge-Network Shuffle:** Both S2 topologies shuffle `6,716.7 MB`, but two containers must serialize and transmit blocks over Docker TCP instead of local JVM memory.
3. **Single-Host SSD Contention:** All containers share one physical SSD and host CPU scheduler, so adding a container cannot add disk IOPS. Across independent physical machines with separate disks and NICs, parallel partition I/O would push speedup well above `1.0×`. Meanwhile, all **10 automated QA tests** pass, confirming **`< 1e-6` numerical parity** across all 28 Gold cells.

*[Advance to Slide 9]*

---

## Slide 9 — Polymarket Prediction Accuracy Across 7 Domains
**Timing:** `[9:40 – 11:00]` *(1 minute 20 seconds)*

Turning to our empirical domain results across **394,934 distinct winning markets**, **21.41 million valid bars** (`>= 1h` before close), and **$20.38 billion** in volume, the clustered horizontal bar chart compares **Simple Mean Price** against **Volume-Weighted VWAP** across all seven canonical categories:

- **#1 Weather** leads at **86.4%** simple mean accuracy and **91.9% VWAP** (`n = 18,475`), anchored by physical numerical weather prediction models.
- **#2 Tech (83.9% mean / 86.1% VWAP)** and **#3 Culture (83.7% / 86.3%)** form a tight top tier.
- **#4 Finance (78.8% / 80.9%)** and **#5 Politics (78.3% / 82.1%**, with **$6.11B** in volume) sit in the middle tier.
- **#6 Sports (71.7% / 73.4%)** and **#7 Crypto (64.7% / 66.2%)** rank lowest.

Three key empirical insights emerge:
1. **Capital Calibration (`7 / 7` domains):** VWAP exceeds simple mean price in **every single domain** (`73.6%` vs. `71.6%` globally), demonstrating that larger trading liquidity enters at sharper probabilities.
2. **Near-Close Convergence (`1h–24h`):** Structured domains sharpen dramatically in the final day before settlement—**Tech reaches 91.1%**, **Weather 89.4%**, **Culture 89.4%**, and **Politics 84.0%**.
3. **High-Turnover Tail (`81.7%` of markets):** Sports (`213.7K`) and Crypto (`109.0K`) account for over four-fifths of all resolved contracts, dominated by live in-game outcomes and short-horizon price targets where genuine uncertainty persists until close.

*[Advance to Slide 10]*

---

## Slide 10 — Collaborative Use of AI Tools (R8 Disclosure)
**Timing:** `[11:00 – 12:00]` *(1 minute 00 seconds)*

Finally, in compliance with requirement **R8**, Slide 10 explicitly discloses how generative AI was used during development.

MPA2P was developed iteratively with **Google Antigravity (powered by Gemini)** under a human-steered workflow across three areas:
1. **Architecture & Stack:** The assistant helped explore Lakehouse trade-offs and verify course module integration, while I steered the key architectural decisions—choosing the 3-table normalized Iceberg layout, the equal-budget `4 vCPU / 8 GB` evaluation matrix, and pivoting from archived MinIO Community Edition to Rust **Garage S3**.
2. **Pipeline & QA Code:** The assistant scaffolded the Docker Compose overlays, 4-stage PySpark SQL jobs, and `unittest` checks under my direction, while I resolved `TIMESTAMP(NANOS)` Parquet ingestion, path-style S3A/`S3FileIO` settings, and container memory limits.
3. **Telemetry & Deck:** The assistant drafted Spark History collectors, report tables, and slide scripts, while I executed all four benchmark runs, audited the raw shuffle/spill JSON logs and `< 1e-6` equivalence tests, and retain full ownership of every design choice and analytical claim.

Thank you very much for your attention—I am happy to take any questions.

---

## Oral Defense Q&A Cheat-Sheet

1. **Q: Why does Stage 2 report `218,100` resolved markets while Stage 3/4 evaluates `394,934` winning markets?**  
   **A:** In `markets.parquet`, `outcome_yes` is only populated for binary Yes/No markets (`218,100` post-settlement at S2). Multi-outcome markets leave `outcome_yes = NULL` and record resolution via `predictions.winner = true`. Stage 3 joins on `predictions.winner = true` across the 7 canonical categories (excluding `Untagged`) and retains markets with at least one bar `>= 1h` before close, yielding `394,934` distinct winning markets.

2. **Q: Does the full Stage 3 Gold pipeline skip `92.7%` of Parquet files?**  
   **A:** No—the `92.68%` (`38 / 41` files pruned) figure comes from our dedicated **3-month Politics pruning audit** (`2024-09-01` to `2024-12-01`), which proves Iceberg's `months(timestamp)` manifest bounds eliminate irrelevant partitions on selective analytical queries. The full-history Gold aggregation intentionally scans all 41 monthly files to compute complete 2022–2026 rankings.

3. **Q: Why did Stage 2 `MERGE INTO` run faster on Distributed S2 (`29.9s` vs. `39.3s`, `1.31×`), even though total S2 runtime was `0.97×`?**  
   **A:** Stage 2 updates the compact `predictions` (`1.46M` rows) and `markets` (`729K` rows) lookup tables without touching the 65.07M-row `ohlcv_5m` table, so its working set fits inside the two `2560m` heaps without heavy disk spill (`1.31×` parallel gain). By contrast, Stage 1 month-sorting over 65.07M bars overflows the smaller per-executor heaps (`1.66 GB` vs. `1.19 GB` disk spill), slightly outweighing Stage 2's speedup on a single shared host SSD.

4. **Q: Why read Parquet timestamps as `LongType` in Stage 1 (`OHLCV_RAW_SCHEMA`)?**  
   **A:** Hugging Face exports timestamps as Arrow `TIMESTAMP(NANOS, true)`, which Spark 3.5's default vectorized Parquet reader rejects. Reading them as 64-bit integer epoch nanoseconds and applying `timestamp_micros(DIV(ts, 1000L))` converts them losslessly to Spark `TIMESTAMP_MICROS`.

5. **Q: Why exclude `hours_to_close < 1.0` and use two-level aggregation?**  
   **A:** Two anti-bias safeguards: (1) after a real-world match or election is already decided, contracts often trade at `0.99` while waiting for formal on-chain resolution (`close_time`), which would artificially inflate accuracy; (2) aggregating per `(market_id, prediction_id, category, horizon_bucket)` first before averaging across markets per category ensures a 6-month election with 50,000 bars has the exact same weight as a 1-day weather market with 200 bars.
