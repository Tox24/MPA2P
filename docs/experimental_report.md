# MPA2P Experimental Evaluation & Technical Report

**Project:** Market Prediction Accuracy Analysis on Polymarket Data (MPA2P)  
**Dataset:** `vgregoire/polymarket-users` (Nov 2022 – Mar 2026)  
**Evaluation Date:** 2026-12-01  

---

## 1. Benchmark Matrix & Cluster Performance (R2 / R5 / R6)

All four experimental runs executed cleanly under resource-capped Docker Compose topologies with an equal total worker budget of **4 vCPU and 8 GB RAM** (`spark.sql.shuffle.partitions=32`, driver `1536m`).

### 1.1 End-to-End Runtime, Speedup & Throughput

| Run ID | Mode | Scale | Workers | Total Cores | Executor Mem | Stage 1 (s) | Stage 2 (s) | Stage 3 (s) | Stage 4 (s) | Total Wall Time (s) | Speedup vs Single | `ohlcv_5m` Bars | Throughput (bars/s) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `single_S1` | Single | S1 | 1 | 4 | `6g` | 83.1634 | 18.1242 | 23.5024 | 14.1469 | **138.9369** | `1.0000x` | 18,373,077 | 132,240.44 |
| `distributed_S1` | Distributed | S1 | 2 | 4 | `2560m` × 2 | 86.0280 | 22.2593 | 27.1062 | 16.1618 | **151.5553** | `0.9167x` | 18,373,077 | 121,230.18 |
| `single_S2` | Single | S2 | 1 | 4 | `6g` | 218.1226 | 32.7072 | 46.9681 | 19.8747 | **317.6726** | `1.0000x` | 65,072,748 | 204,842.18 |
| `distributed_S2` | Distributed | S2 | 2 | 4 | `2560m` × 2 | 236.6895 | 38.2806 | 55.7909 | 23.8257 | **354.5867** | `0.8959x` | 65,072,748 | 183,517.17 |

### 1.2 Spark History Server Telemetry (Shuffle, Spill & CPU Time)

| Run ID | Input Records | Output Records | Shuffle Read (MB) | Shuffle Write (MB) | Memory Spilled (MB) | Disk Spilled (MB) | Executor Run Time (s) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `single_S1` | 99,572,624 | 18,748,901 | 1,777.051 | 1,777.048 | 0.000 | 0.000 | 287.856 |
| `distributed_S1` | 99,684,523 | 18,748,901 | 1,777.047 | 1,777.044 | 512.000 | 86.152 | 317.741 |
| `single_S2` | 220,144,808 | 70,872,321 | 6,716.664 | 6,716.660 | 5,887.997 | 1,185.150 | 848.815 |
| `distributed_S2` | 220,144,808 | 70,872,321 | 6,716.658 | 6,716.655 | 8,703.996 | 1,659.140 | 974.847 |

*(Per-stage telemetry confirms `0` invalid price rows outside `[0, 1]` in Stage 1 across all 4 runs.)*

---

## 2. Iceberg Table Management & Pruning Audits (R3 / Template D)

### 2.1 Stage 2 ACID `MERGE INTO` & Snapshot Time Travel (`VERSION AS OF`)

Stage 2 updates `lakehouse.predictions` and `lakehouse.markets` with held-out 30-day settlement outcomes via Iceberg `MERGE INTO`, leaving `lakehouse.ohlcv_5m` completely untouched:

| Metric | Scale S1 (`single_S1` / `distributed_S1`) | Scale S2 (`single_S2` / `distributed_S2`) |
| :--- | :---: | :---: |
| `ohlcv_unchanged` (`ohlcv_s1 == ohlcv_s2`) | `true` | `true` |
| `settlement_updates_markets` | 4,253 | 54,343 |
| `settlement_updates_predictions` | 13,848 | 392,996 |
| Pre-Settlement Resolved Markets (`VERSION AS OF S1`) | 25,901 | 163,757 |
| Post-Settlement Resolved Markets (`VERSION AS OF S2`) | 30,154 (**+4,253**) | 218,100 (**+54,343**) |
| Pre-Settlement Winning Predictions (`VERSION AS OF S1`) | 33,890 | 471,296 |
| Post-Settlement Winning Predictions (`VERSION AS OF S2`) | 40,814 (**+6,924**) | 667,794 (**+196,498**) |

### 2.2 Stage 3 Iceberg Manifest & Partition Pruning Audit

Audit query: 3-month `Politics` slice (`2024-09-01 00:00:00` to `2024-12-01 00:00:00`) on `months(timestamp)`-partitioned `lakehouse.ohlcv_5m`:

| Scale | Total Parquet Files | Scanned Files | Pruned Files | Pruned (%) | Targeted Politics Rows |
| :---: | :---: | :---: | :---: | :---: | :---: |
| **S1** (1-Year) | 12 | 3 | 9 | **75.00%** | 687,016 |
| **S2** (Full) | 41 | 3 | 38 | **92.68%** | 687,016 |

---

## 3. Distribution Trade-Off Analysis (R2 & R5)

Under equal total resources (`4 vCPU, 8 GB RAM`), the 2-worker distributed configuration (`2 × [2 vCPU, 4 GB]`, `2560m` heap per executor) ran slightly slower than the single-worker baseline (`1 × [4 vCPU, 8 GB]`, `6g` heap): **0.9167×** at S1 (`151.6 s` vs `138.9 s`) and **0.8959×** at S2 (`354.6 s` vs `317.7 s`). Three architectural factors explain this result:

1. **Per-Executor Heap Fragmentation & Spill Amplification:** Splitting `6g` of single-JVM executor memory into two `2560m` JVMs reduced per-task unified execution/storage memory. At S1, `single_S1` had **0 MB** spill while `distributed_S1` spilled **512.0 MB** in memory and **86.15 MB** to disk during Stage 1 `repartition`/`sortWithinPartitions`. At S2, memory spill increased by **+47.8%** (`5,888.0 MB` -> `8,704.0 MB`) and disk spill by **+40.0%** (`1,185.2 MB` -> `1,659.1 MB`).
2. **Inter-Container Shuffle & Serialization Overhead:** Both topologies moved identical shuffle volumes (~`1,777 MB` at S1 and ~`6,717 MB` at S2), but the 2-worker cluster serialized and transferred shuffle blocks over the Docker bridge network instead of reading local executor memory/disk.
3. **Single-Host Docker I/O Contention (R6 Caveat):** All containers—2 Spark Workers, Spark Master, Garage S3, and Iceberg REST—shared the same physical host CPU scheduler, disk subsystem, and virtual NIC. Without independent physical disks and network interfaces per worker, horizontal scaling cannot increase aggregate I/O bandwidth and instead pays coordination overhead (`+10%` wall time, `+14.8%` executor CPU time at S2).

---

## 4. Polymarket Prediction Accuracy Findings (Full S2 Dataset)

All `single_S2` and `distributed_S2` Gold metrics match identically on `n_markets`, `total_bars`, and `accuracy_rank`, and within `< 1e-6` on `mean_avg_price` and `mean_vwap` (verified by `tests/test_pipeline_validation.py`).

### 4.1 Global Horizon Breakdown (`distributed_S2`)

| Horizon Bucket | Distinct Winning Markets | Mean Avg Price | Mean VWAP | Mean Pred. Error | Median Pred. Error | P25 / P75 Error | Mean Volatility | Matched Bars (>= 1h) | Total Volume ($) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`>7d`** | 45,886 | 0.729916 | 0.733556 | 0.270084 | 0.180000 | 0.0517 / 0.4300 | 0.074157 | 7,352,529 | 5,409,305,694.00 |
| **`1d-7d`** | 165,662 | 0.692423 | 0.695349 | 0.307577 | 0.270670 | 0.0604 / 0.5100 | 0.051365 | 5,845,229 | 3,748,708,542.75 |
| **`1h-24h`** | 371,012 | 0.728854 | 0.745786 | 0.271146 | 0.274022 | 0.0395 / 0.4703 | 0.140064 | 8,217,066 | 11,223,048,577.86 |
| **`ALL`** | **394,934** | **0.716030** | **0.735931** | **0.283970** | **0.283943** | **0.0763 / 0.4800** | **0.143414** | **21,414,824** | **20,381,062,814.61** |

### 4.2 Full 7-Category Accuracy Breakdown (`ALL` Horizon, Ranked)

| Rank | Category | Markets (`n`) | Accuracy Rate (%) | Mean Avg Price | Mean VWAP | Mean Pred. Error | Median Pred. Error | Mean Volatility | Total Bars | Total Volume ($) |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **1** | **Weather** | 18,475 | **86.4444%** | 0.864444 | 0.918638 | 0.135556 | 0.046172 | 0.097317 | 1,070,801 | 147,300,850.91 |
| **2** | **Tech** | 3,536 | **83.9212%** | 0.839212 | 0.861478 | 0.160788 | 0.079912 | 0.105972 | 683,266 | 235,614,409.70 |
| **3** | **Culture** | 12,904 | **83.7145%** | 0.837145 | 0.863342 | 0.162855 | 0.076000 | 0.105546 | 1,770,817 | 929,745,606.96 |
| **4** | **Finance** | 13,682 | **78.7960%** | 0.787960 | 0.808672 | 0.212040 | 0.144000 | 0.137189 | 1,003,809 | 728,599,427.10 |
| **5** | **Politics** | 23,635 | **78.2682%** | 0.782682 | 0.820553 | 0.217318 | 0.160308 | 0.128383 | 5,171,155 | 6,111,294,425.79 |
| **6** | **Sports** | 213,718 | **71.7231%** | 0.717231 | 0.734216 | 0.282769 | 0.281146 | 0.166808 | 7,488,308 | 8,931,059,008.27 |
| **7** | **Crypto** | 108,984 | **64.6694%** | 0.646694 | 0.661678 | 0.353306 | 0.426000 | 0.117110 | 4,226,668 | 3,297,449,085.89 |

### 4.3 Category Accuracy Across Horizons (`>7d`, `1d-7d`, `1h-24h`)

| Category | `>7d` Acc (%) (`n` / rank) | `1d-7d` Acc (%) (`n` / rank) | `1h-24h` Acc (%) (`n` / rank) |
| :--- | :---: | :---: | :---: |
| **Weather** | 81.1488% (`385` / #1) | 79.5164% (`15,874` / #3) | 89.4110% (`18,078` / #2) |
| **Tech** | 79.8954% (`1,828` / #2) | 83.8056% (`3,075` / #1) | **91.0808%** (`2,669` / #1) |
| **Culture** | 77.7593% (`6,417` / #3) | 83.0958% (`10,920` / #2) | 89.3727% (`9,529` / #3) |
| **Finance** | 74.3739% (`4,125` / #5) | 73.2912% (`10,355` / #6) | 83.6628% (`11,407` / #5) |
| **Politics** | 77.5228% (`12,268` / #4) | 77.0040% (`18,802` / #4) | 84.0219% (`19,313` / #4) |
| **Sports** | 66.1649% (`16,250` / #7) | 60.1153% (`75,962` / #7) | 72.7177% (`205,217` / #6) |
| **Crypto** | 73.7045% (`4,613` / #6) | 74.0118% (`30,674` / #5) | 65.1752% (`104,799` / #7) |

**Key Domain Insights:**
- **Information Convergence:** Categories grounded in physical forecasts or structured announcements (**Weather**, **Tech**, **Culture**, **Politics**, **Finance**) sharpen substantially within `1h–24h` before close (reaching `83.7%–91.1%`), with VWAP outperforming simple average price across every category (confirming larger capital trades at more accurate prices).
- **Short-Horizon Volatility:** **Sports** (`n=213,718`) and **Crypto** (`n=108,984`) account for 81.7% of all resolved markets and include high-turnover short-duration binary contracts (e.g., hourly price targets, live matches) where late uncertainty suppresses mean pre-close winning price (`71.7%` and `64.7%`).

---

## 5. AI Tool Disclosure Log (R8)

| Tool / Model | Scope of Assistance | Human Verification & Ownership |
| :--- | :--- | :--- |
| **Google Antigravity (Gemini)** | Architecture trade-off exploration (`/grill-me`: Garage S3 vs. SeaweedFS / archived MinIO CE, 3-table normalized Iceberg design), Docker Compose & Spark/Iceberg configuration, PySpark 4-stage pipeline scaffolding, benchmark runner & Matplotlib chart scripts, automated `unittest` QA suite, documentation drafting, and `bd_presentation` Google Slides batch layout & speaker notes. | The student reviewed, executed, and validated all Docker topologies, raw dataset downloads, 2×2 benchmark runs, Spark History telemetry, numerical equivalence checks (`tests/test_pipeline_validation.py`), and visual slide QA, retaining full ownership of all architectural and methodological decisions for the oral defense. |
