# MPA2P — Oral Presentation Speech

**Presenter:** Torresi Flavio (2044116)  
**Course:** Large-Scale Data Management — A.Y. 2026–2027 (Sapienza Università di Roma)  
**Deck:** `MPA2P_Presentation.pptx` (10 slides, Guy Kawasaki 10/20/30 style)  
**Target Speaking Time:** ~12 minutes (leaves ~8 minutes for Q&A inside a 20-minute slot)

---

## Slide 0 — Cover (`MPA2P: Polymarket Prediction Accuracy Lakehouse`)
**Timing:** `[0:00 – 0:45]` *(45 seconds)*

Good morning, everyone. My name is Flavio Torresi, and today I am presenting **MPA2P**: *Market Prediction Accuracy Analysis on Polymarket Data*.

This is an individual project that combines two core modules of the course: **Large-Scale Analytical Data Management**—following Template D—and **Large-Scale Batch Processing**—following Template A.

Using **Apache Spark**, **Apache Iceberg**, and **Garage S3** running entirely inside resource-capped Docker containers, I built a small-scale analytical lakehouse with two complementary goals: first, from a systems perspective, to measure how a distributed Spark setup compares against a single-node baseline under identical total resources; and second, from an empirical perspective, to quantify how accurately Polymarket prices actually predict real-world outcomes across seven domains.

*[Advance to Slide 1]*

---

## Slide 1 — The Problem
**Timing:** `[0:45 – 2:00]` *(1 minute 15 seconds)*

Let's start by defining the problem clearly.

On Polymarket, users trade conditional shares priced between **0.00 and 1.00 USDC**. That share price acts as the market's implied probability that a given outcome will happen—if a share trades at 0.80, the crowd assigns it an 80% chance of winning.

So our core research question is straightforward: **for outcomes that actually win, how close was Polymarket's trading price to 1.00 before settlement—and which event categories are predicted most accurately?**

Answering that question rigorously from raw data introduces three concrete data-management challenges:

1. **First, Data Volume.** We work with the academic `vgregoire/polymarket-users` dataset spanning November 2022 to March 2026. Our three selected tables hold **65.1 million** 5-minute OHLCV price bars—about 3.25 GB uncompressed—linked to **1.46 million** conditional outcome tokens and **729 thousand** markets. Filtering, joining, and aggregating across tens of millions of bars is the main Big Data driver of the project.
2. **Second, Asynchronous Settlement.** Markets actively trade while unresolved (`winner` is null) and only settle days or weeks later. If we flattened everything into one huge denormalized table, we would duplicate market metadata 65 million times and have to rewrite tens of millions of price bars every time new outcomes settle.
3. **Third, Measurement Bias and Skew.** In prediction markets, once a real-world event concludes, shares often keep trading around 0.99 while waiting for formal on-chain resolution. Including that final window artificially inflates accuracy. At the same time, long-lived markets—like multi-month elections—generate thousands of price bars and would completely outweigh short one-day markets if we just averaged all bars together.

*[Advance to Slide 2]*

---

## Slide 2 — The Proposed Solution
**Timing:** `[2:00 – 3:15]` *(1 minute 15 seconds)*

Our proposed solution answers each of those three challenges directly:

1. **First, a Normalized 3-Table Iceberg Lakehouse.** Instead of building a giant pre-joined table, we keep `ohlcv_5m`, `predictions`, and `markets` as three separate normalized Apache Iceberg tables. This eliminates 65-million-row metadata duplication, keeps our raw storage footprint compact at just 1.27 GB compressed, and lets us update resolved outcomes directly on the small lookup tables without rewriting a single price bar.
2. **Second, Decoupled Lakehouse Storage + Distributed Spark Batch Processing.** By coupling Apache Iceberg with Apache Spark, Spark pushes date, category, and `winner = true` predicates down into Iceberg's monthly partitions and manifests *before* reading Parquet files or shuffling data across the 3-table join.
3. **Third, an Unbiased Two-Level Accuracy Metric.** We build three methodological safeguards directly into the pipeline:
   - We use each 5-minute candle's midpoint, `(open + close) / 2`, to smooth out single-trade bid-ask bounce.
   - We drop every bar within the final hour before close (`hours_to_close >= 1`) so post-event 0.99 settlement drift cannot inflate scores.
   - And we aggregate in **two levels**: first computing each winning market's own average price and volume-weighted average price (VWAP), and only then averaging across markets within each category—so every resolved market has equal voice regardless of how long it traded.

*[Advance to Slide 3]*

---

## Slide 3 — System Architecture
**Timing:** `[3:15 – 4:30]` *(1 minute 15 seconds)*

Here is the containerized architecture that implements this design. Everything is reproducible via Docker Compose under a strict **13.5 GB total container memory cap** and **8.5 vCPUs**.

The stack is cleanly separated into three layers:

- **On the left is the Storage Layer: Garage S3 v2.6.** Garage is a lightweight, actively maintained S3-compatible object store written in Rust. We deliberately shifted to Garage over archived MinIO Community Edition because Garage uses only 50 to 150 MB of RAM with **zero JVM overhead**, leaving almost all host memory available for Spark while storing both Parquet data files and Iceberg metadata via path-style S3 access.
- **In the middle is the Table Layer: the official Apache Iceberg 1.7 REST Catalog**, backed by SQLite. It tracks atomic table commits, snapshots, hidden monthly partitions, and per-file min/max column statistics.
- **On the right is the Compute Layer: Apache Spark 3.5.4** in Standalone mode—consisting of a Spark Master, configurable Spark Workers, and a Spark History Server that captures exact shuffle, memory-spill, and disk-spill telemetry for every job.

The key architectural point is how these two course modules depend on each other: Spark consults the Iceberg catalog to prune files before hitting Garage S3, executes transactional updates and distributed joins, and commits compact analytical Gold tables atomically back to S3.

*[Advance to Slide 4]*

---

## Slide 4 — The 4-Stage Spark Pipeline
**Timing:** `[4:30 – 5:50]` *(1 minute 20 seconds)*

Now let's walk through what Apache Spark actually executes across our four deterministic stages—all running with Adaptive Query Execution enabled and 32 shuffle partitions.

- **Stage 1: Ingest.** Spark reads the raw Parquet files, resolves source schema inconsistencies—converting epoch-nanosecond timestamps to Spark microsecond timestamps and casting string `market_id` values to 64-bit integers—validates that zero prices fall outside `[0, 1]`, computes `bar_price = (open + close) / 2`, and writes `ohlcv_5m` partitioned by month and sorted within each partition by `prediction_id` and `timestamp`. To test asynchronous settlement, Stage 1 also masks the final 30 days of resolutions as a holdout.
- **Stage 2: MERGE.** Spark executes Iceberg `MERGE INTO` operations to apply those held-out settlement outcomes to `predictions` and `markets`, then runs Time Travel queries to audit the change.
- **Stage 3: Join & Level-1 Aggregation.** Spark pre-filters `predictions` to `winner = true` and `markets` to the seven canonical categories, joins all three tables, excludes bars within the last hour before close (`hours_to_close >= 1`), and assigns each bar to its time-to-close horizon (`>7d`, `1d–7d`, `1h–24h`, and `ALL`). *[Point to Level 1 card]* Across the full dataset, this reduces **21.4 million valid bars** into **395 thousand winning market rows** in our first Gold table.
- **Stage 4: Gold Rankings (Level-2 Aggregation).** *[Point to Level 2 card]* Spark rolls those per-market metrics up across all **7 categories × 4 horizons**, computing mean accuracy, VWAP, prediction error (`1 - avg_price`), median error, and volatility, before committing the final Gold table and exporting deterministic CSV and JSON results.

*[Advance to Slide 5]*

---

## Slide 5 — Why Apache Iceberg?
**Timing:** `[5:50 – 7:05]` *(1 minute 15 seconds)*

You might ask: why add Apache Iceberg instead of just storing plain Parquet directories on S3? This slide summarizes the three concrete Iceberg capabilities we empirically verified on the full dataset.

1. **First, In-Place ACID `MERGE INTO` — Zero Bar Rewrites.** When the 30-day holdout resolves in Stage 2, Iceberg merges **54.3 thousand** newly settled markets and **393 thousand** token updates in about 33 seconds. Because our tables are normalized and managed by Iceberg's atomic metadata pointers, the `ohlcv_5m` snapshot ID stays **100% unchanged**—meaning **zero rewrites** of our 65.1 million historical price bars.
2. **Second, Snapshot Time Travel (`Pre vs. Post`) — +196K New Winners.** Using Iceberg's `VERSION AS OF` syntax, we query the exact pre-settlement and post-settlement snapshots side by side. Resolved binary markets rise by `+54.3K` (from `163.8K` to `218.1K`) and winning conditional tokens rise by **`+196.5K`** (from `471.3K` to `667.8K`), giving us fully reproducible historical auditing.
3. **Third, Manifest & Month-Partition Pruning — 92.7% Files Skipped.** Because `ohlcv_5m` uses Iceberg hidden partitioning (`months(timestamp)`), Iceberg records exact timestamp bounds per Parquet file inside its manifests. When we run a targeted **3-month Politics audit query** (September through December 2024) on the full dataset, Iceberg skips **38 out of 41 Parquet files**—reading just **3 files**, a **92.7% reduction** in scanned files.

*[Advance to Slide 6]*

---

## Slide 6 — Two Evaluation Scenarios: S1 & S2
**Timing:** `[7:05 – 8:15]` *(1 minute 10 seconds)*

To measure how distributed execution behaves as data volume grows, we designed **two deterministic workload scenarios**—**S1** and **S2**:

- **Scenario S1 is a 1-Year Slice** (July 2024 to June 2025), containing **18.4 million price bars** and **41 thousand markets**. This moderate workload fits comfortably in memory, allowing us to observe coordination and shuffle overhead cleanly.
- **Scenario S2 is the Full 3.5-Year History** (November 2022 to March 2026), containing all **65.1 million bars** and **729 thousand markets**. This scales up scan, 3-table join, and per-market shuffle volume by 3.5× to put real pressure on executor memory.

*[Point to middle burgundy bar]* **Each of these two scenarios is executed on two different Docker cluster setups—giving four complete end-to-end runs in total**, with fresh S3 and Iceberg volumes reset between every run:

- **Single-Node Baseline:** **1 Spark Worker** capped at **4 vCPUs and 8 GB RAM** (running one `6g` JVM executor heap).
- **Distributed Cluster:** **2 Spark Workers**, each capped at **2 vCPUs and 4 GB RAM** (running two `2560m` JVM executor heaps).

Notice the key experimental design decision: **both setups receive the exact same total worker compute and memory budget (4 vCPUs, 8 GB RAM)**. Rather than handicapping the single-node baseline, matching total resources lets us isolate the genuine trade-offs of distributing a workload across multiple nodes.

*[Advance to Slide 7]*

---

## Slide 7 — Results: System Performance
**Timing:** `[8:15 – 9:40]` *(1 minute 25 seconds)*

Here are the system performance results across all four runs.

- In **Scenario S1**, Single-Node completed the entire 4-stage pipeline in **138.9 seconds** (processing 132 thousand bars per second), while the 2-worker Distributed setup took **151.6 seconds**—a **0.92×** speedup ratio.
- In **Scenario S2**, overall throughput jumped by more than 50% as fixed Spark startup costs amortized over 65.1 million bars: Single-Node finished in **317.7 seconds** at **205 thousand bars per second**, while Distributed finished in **354.6 seconds** (184 thousand bars/s)—a **0.90×** speedup ratio. Stage 1 ingestion and month sorting represented 67 to 69% of total runtime in every run.
- Crucially, our automated validation suite verified **exact numerical parity** between Single-Node and Distributed runs: identical market counts, bar counts, and rankings, and floating-point accuracy matching within `< 1e-6` across all 28 category-by-horizon cells.

Now, **why did splitting 4 cores and 8 GB across two containers run about 10% slower than one container?** Spark History Server telemetry points to three clear architectural causes:

1. **Heap Split & Spill Amplification:** Splitting one `6g` executor heap into two `2560m` heaps reduces available per-task execution memory during Stage 1 sorting and Stage 3 joins. At S2, disk spill rose by **+40%** (from **1.19 GB to 1.66 GB**) and memory spill rose by **+48%** (from 5.9 GB to 8.7 GB).
2. **Inter-Container Network Shuffle:** Both topologies moved the exact same **6.72 GB** of shuffle data at S2, but the two-worker cluster had to serialize and transfer shuffle blocks across the Docker bridge network instead of reading local executor memory.
3. **Single-Host Hardware Contention:** Because Garage S3, Iceberg REST, Spark Master, and both Spark Workers all run on **one physical machine**, adding a second worker container shares the same single physical SSD and host CPU scheduler. On truly separate physical hosts with independent disks and network interfaces, parallel partition scanning and aggregate memory bandwidth would turn that trade-off positive.

*[Advance to Slide 8]*

---

## Slide 8 — Results: Polymarket Accuracy
**Timing:** `[9:40 – 11:00]` *(1 minute 20 seconds)*

Turning to the domain findings on our full S2 dataset—covering **394,934 distinct winning markets**, **21.41 million 5-minute bars** at least one hour before close, and **$20.38 billion** in trading volume—we see a clear accuracy hierarchy across Polymarket's seven categories:

- **Weather ranks #1** with an **86.4%** mean winning-outcome price (and **91.9% VWAP**), grounded in structured meteorological forecasts.
- **Tech (83.9%)** and **Culture (83.7%)** follow closely behind.
- **Finance (78.8%)** and **Politics (78.3%**, accounting for $6.1 billion in volume) form a solid middle tier.
- **Sports (71.7%)** and **Crypto (64.7%)** rank lowest. Together, Sports (`213.7K` markets) and Crypto (`109.0K` markets) make up **81.7%** of all resolved markets on Polymarket, and they are heavily dominated by short-duration live-match outcomes and intraday price targets where real uncertainty persists right up to the final hour.

Two cross-cutting empirical findings stand out:
- First, **volume-weighted VWAP beats simple average price in every single one of the seven categories** (73.6% vs. 71.6% overall), confirming that larger trading capital consistently enters at better-calibrated probabilities.
- Second, categories tied to structured real-world information sharpen noticeably as expiration nears—inside the **1h–24h horizon**, **Tech reaches 91.1%** and **Weather reaches 89.4%**.

*[Advance to Slide 9]*

---

## Slide 9 — AI Disclosure
**Timing:** `[11:00 – 12:00]` *(1 minute 00 seconds)*

Finally, to clearly disclose the role of AI tools in this project: MPA2P was **co-developed iteratively with Google Antigravity powered by Gemini**.

Rather than a one-shot prompt, our work unfolded collaboratively across three phases:

1. **In Design and Tech Stack:** I steered the architectural choices, scope, and technology pivots—such as adopting lightweight Rust Garage S3 over archived MinIO and designing the normalized three-table Iceberg layout—while the AI helped map out architectural trade-offs and verify alignment with the course requirements.
2. **In Build and Debugging:** The AI generated the Docker Compose setups, the four-stage PySpark pipeline, and the automated QA test suite under my direction, and we iterated together to debug schema issues and configuration constraints.
3. **In Analysis, Documentation, and Slides:** The AI drafted the telemetry scripts, charts, documentation, and presentation structure while I critically evaluated the benchmark outputs, clarity, and design across multiple revisions.

Thank you very much for your attention—I am happy to answer any questions.

---

## Oral Defense Q&A Quick-Reference (Not Spoken Unless Asked)

1. **Q: Why does Stage 2 report `218,100` resolved markets while Stage 3/4 reports `394,934` winning markets?**  
   **A:** In the source dataset (`markets.parquet`), `outcome_yes` is only populated for binary Yes/No markets (`218,100` at S2). Multi-outcome markets leave `outcome_yes` null and track resolution via `predictions.winner = true`. Stage 3/4 joins on `predictions.winner = true` across all 7 canonical categories (excluding `Untagged`) and filters to markets with at least one bar `>= 1h` before close, yielding `394,934` winning markets.

2. **Q: Did the full Stage 3 Gold aggregation really skip `92.7%` of Parquet files?**  
   **A:** No—good distinction. The `92.68%` (`38/41` files skipped) figure comes from our dedicated **3-month Politics pruning audit** (`Sep–Dec 2024`), which proves Iceberg's `months(timestamp)` manifest pruning works on selective time-bounded queries. The full-history S2 Gold aggregation intentionally scans all 41 monthly files to compute complete 2022–2026 rankings.

3. **Q: Why did Stage 1 need an explicit Parquet schema (`OHLCV_RAW_SCHEMA`)?**  
   **A:** The raw Hugging Face Parquet files store timestamps as `TIMESTAMP(NANOS, true)`, which Spark 3.5's Parquet schema converter rejects by default. Reading timestamp columns as `LongType` epoch nanoseconds and converting them via `timestamp_micros(DIV(ts, 1000L))` cleanly normalizes them to UTC `TIMESTAMP_MICROS`.

4. **Q: Why did Distributed get `0.90×` instead of `> 1.0×`—does that mean Spark distribution failed?**  
   **A:** No. Our evaluation intentionally held **total** worker resources equal (`4 vCPU, 8 GB RAM`) on a **single physical host**, so we did not give the distributed setup extra CPU, extra RAM, or separate physical disks. Under equal resources on one host, splitting a `6g` JVM into two `2560m` JVMs triggers `+40%` more disk spill (`1.19 GB → 1.66 GB`) and forces `6.72 GB` of shuffle over the Docker bridge network. In a multi-node physical cluster where adding nodes adds aggregate RAM, SSD IOPS, and NIC bandwidth, distribution scales out positively.

5. **Q: Why exclude the last hour (`hours_to_close >= 1.0`) and use two-level aggregation?**  
   **A:** Two anti-bias safeguards: (1) Polymarket contracts often trade near `0.99` after an event has already concluded in real life but before formal on-chain settlement (`close_time`), which would artificially inflate accuracy; (2) grouping per `(market_id, prediction_id, category, horizon_bucket)` first before averaging by category prevents long multi-month elections (thousands of 5-minute bars) from dominating short 1-day markets.
