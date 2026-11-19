# Polymarket Users Dataset Overview (`vgregoire/polymarket-users`)

> **Source:** [Hugging Face Dataset](https://huggingface.co/datasets/vgregoire/polymarket-users) | [Official Documentation](https://www.vincentgregoire.com/polymarket-users-data) | [Companion Paper (SSRN)](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=6443103)

---

## 1. High-Level Summary

**`vgregoire/polymarket-users`** is a large-scale (~243 GB total Parquet storage on Hugging Face) academic dataset capturing all reconciled on-chain trading activity, mark-to-market profits and losses (PnL), and behavioral features for **2,480,104 users** on **Polymarket**.

It is the empirical dataset behind:
> Akey, P., Grégoire, V., Harvie, N., & Martineau, C. (2026). *Who Wins and Who Loses In Prediction Markets? Evidence from Polymarket.* Working Paper.

### Key Facts
* **Sample Window:** `2022-11-11` (CTF Exchange launch) to `2026-03-29` (UTC).
* **On-Chain Source:** Reconstructed from Polygon `OrderFilled` events emitted by Polymarket's Conditional Token Framework (CTF) Exchange contract, using `ProxyDeployed` / `SafeDeployed` events to map operator contracts back to end-user wallets.
* **Format:** 19 Parquet subsets (single files and Hive-partitioned `year=YYYY/month=MM/day=DD/data.parquet` directories).
* **Categories:** 7 canonical classifier-derived categories (`Sports`, `Crypto`, `Finance`, `Politics`, `Tech`, `Culture`, `Weather`), plus `Untagged` for markets that could not be confidently classified.
* **Headline Empirical Findings:** Roughly 70% of users lose money; the top 1% of users capture 76.5% of total profits, and the top 0.1% capture 51.2%.
* **License:** **CC-BY 4.0** for all processed/computed tables (raw Polymarket API text fields such as market questions, titles, and slugs remain subject to Polymarket's Terms of Service).
* **Latest Version:** `v1.3` (`2026-07-06`) — fixed `frac_longshot` and `frac_sureshot` in `user_features`; `v1.2` (`2026-06-14`) removed 16 undocumented maker/taker columns from `user_pnl_summary`; `v1.1` (`2026-06-01`) fixed a phantom-settlement bug and applied variant filters at the trade/position level to preserve zero-sum consistency.

---

## 2. Core Hierarchy: Event vs. Market vs. Prediction

In Polymarket (and throughout this dataset), **Event → Market → Prediction** form a three-level parent-to-child hierarchy:

```text
Event (events.parquet)                 [316,429 rows]
 └──▶ Market (markets.parquet)         [729,133 rows]   (~2.3 markets per event)
       └──▶ Prediction (predictions.parquet) [1,458,223 rows] (~2.0 tokens per market)
```

### Concrete Example
* **Event (`events`):** *"2024 US Presidential Election Winner"* (`event_id`)
  * **Market 1 (`markets`):** *"Will Donald Trump win the 2024 US Presidential Election?"* (`market_id`)
    * **Prediction 1A (`predictions`):** `"Yes"` conditional token (`prediction_id`)
    * **Prediction 1B:** `"No"` conditional token (`prediction_id`, linked via `negative_token`)
  * **Market 2 (`markets`):** *"Will Kamala Harris win the 2024 US Presidential Election?"* (`market_id`)
    * **Prediction 2A / 2B:** `"Yes"` / `"No"` conditional tokens

### Side-by-Side Comparison

| Dimension | `events` | `markets` | `predictions` |
| :--- | :--- | :--- | :--- |
| **Concept** | Umbrella topic/page grouping one or more related questions. | A single question/contract with a Yes/No or multi-outcome resolution. | A specific tradable **conditional token** (outcome share bought/sold on-chain). |
| **Primary Key** | `event_id` (`str`) | `market_id` (`int64`; stored as `str` in `trades`/`ohlcv_*`) | `prediction_id` (`str`) |
| **Row Count** | 316,429 | 729,133 | 1,458,223 |
| **Display Text** | `title` | `question` | `outcome` (`"Yes"`, `"No"`, candidate/team name) |
| **Resolution Info** | None directly (`mutually_exclusive` flags if only 1 market can win). | `outcome_yes` (`bool`), `close_time`, `expiration_time`. | `winner` (`bool` — `True` if this token pays 1 USDC at settlement; `null` until resolved). |
| **Key Specific Fields** | `event_ticker`, `series_id`, `n_questions`, `volume`, `open_interest`, `multi_category_flag`. | `taker_base_fee`, `has_fee`, `can_close_early`, `market_start_time`. | `outcome_idx`, `n_outcomes`, `negative_token`. |

### Querying Implications
1. **Trades happen at the `prediction_id` level:** Buying `"Yes"` at 0.60 and buying `"No"` at 0.40 are distinct `prediction_id` tokens under the same `market_id`.
2. **Avoid double-counting OHLCV volume:** Binary markets have separate rows for `"Yes"` and `"No"` tokens in `ohlcv_*`. Sum across `prediction_id` within a `market_id` to get total market volume.
3. **Joining `trades` / `ohlcv_*` to `markets`:** `market_id` is `str` in `trades` and `ohlcv_*`, but `int64` in `markets` and `predictions`. Cast `market_id` to `int64` (or drop `trades.market_id` and join through `predictions` on `prediction_id`) before joining to `markets`.

---

## 3. Relational Keys

| Key | Type | Connects |
| :--- | :--- | :--- |
| `user_address` | `str` | Reconciled Polygon end-user wallet across `user_features`, `user_pnl_summary`, `pnl_*`, and `maker_address` / `taker_address` in `trades`. |
| `event_id` | `str` | `events.event_id`, `markets.event_id`, `trades.event_id`. |
| `market_id` | `int64` / `str` | `markets.market_id` (`int64`), `predictions.market_id` (`int64`), `trades.market_id` (`str`), `ohlcv_*.market_id` (`str`). |
| `prediction_id` | `str` | `predictions.prediction_id`, `trades.prediction_id`, `ohlcv_*.prediction_id`. |
| `category` | `str` | `events`, `markets`, `trades`, `pnl_category_daily*`. |

---

## 4. Subtable Catalog & Sizes

| Config / Subset | Layout | Rows | Compressed (Download) | Uncompressed (In-Memory) | Granularity |
| :--- | :--- | ---: | ---: | ---: | :--- |
| `events` | `events.parquet` | 316,429 | 7.58 MB | 36.98 MB | 1 row / event |
| `markets` | `markets.parquet` | 729,133 | 22.59 MB | 60.98 MB | 1 row / market |
| `predictions` | `predictions.parquet` | 1,458,223 | 119.72 MB | 248.48 MB | 1 row / conditional token |
| `user_features` | `user_features.parquet` | 2,480,104 | 804.99 MB | 1.45 GB | 1 row / user (87 cols) |
| `user_pnl_summary` | `user_pnl_summary.parquet` | 2,480,104 | 421.49 MB | 947.51 MB | 1 row / user (43 cols) |
| `trades` | `trades/year=.../month=.../day=.../data.parquet` | 588,287,492 | 23.35 GB | 47.51 GB | 1 row / fill |
| `ohlcv_1d` | `ohlcv_1d.parquet` | 4,765,439 | 161.54 MB | 357.41 MB | 1 row / (token, day) |
| `ohlcv_1h` | `ohlcv_1h/year=.../month=.../day=.../data.parquet` | 24,805,125 | 610.12 MB | 1.52 GB | 1 row / (token, hour) |
| `ohlcv_5m` | `ohlcv_5m/year=.../month=.../day=.../data.parquet` | 65,072,748 | 1.13 GB | 3.25 GB | 1 row / (token, 5-min bar) |
| `pnl_daily` | `pnl_daily/year=.../.../data.parquet` | 202,056,341 | 8.87 GB | 14.15 GB | (user, day-where-changed) |
| `pnl_daily_resolved` | `pnl_daily_resolved/year=.../.../data.parquet` | 179,183,046 | 7.85 GB | 12.54 GB | (user, day-where-changed) |
| `pnl_daily_no_fee` | `pnl_daily_no_fee/year=.../.../data.parquet` | 201,193,700 | 8.84 GB | 14.09 GB | (user, day-where-changed) |
| `pnl_daily_resolved_no_fee` | `pnl_daily_resolved_no_fee/year=.../.../data.parquet` | 178,072,375 | 7.80 GB | 12.47 GB | (user, day-where-changed) |
| `pnl_category_daily` | `pnl_category_daily/year=.../.../data.parquet` | 385,989,125 | 14.16 GB | 21.37 GB | (user, category, day-where-changed) |
| `pnl_category_daily_resolved` | `pnl_category_daily_resolved/year=.../.../data.parquet` | 319,371,899 | 11.78 GB | 18.17 GB | (user, category, day-where-changed) |
| `pnl_category_daily_no_fee` | `pnl_category_daily_no_fee/year=.../.../data.parquet` | 384,599,992 | 14.10 GB | 21.30 GB | (user, category, day-where-changed) |
| `pnl_category_daily_resolved_no_fee` | `pnl_category_daily_resolved_no_fee/year=.../.../data.parquet` | 318,111,019 | 11.74 GB | 18.09 GB | (user, category, day-where-changed) |
| `pnl_change_daily` | `pnl_change_daily/year=.../.../data.parquet` | 246,853,614 | 6.75 GB | 13.33 GB | (user, day) |
| `pnl_change_monthly` | `pnl_change_monthly.parquet` | 14,860,794 | 155.56 MB | 264.88 MB | (user, month) |

---

## 5. Detailed Table Schemas

### 5.1 Metadata Tables

#### `events` (`events.parquet`)
| Column | Type | Description |
| :--- | :--- | :--- |
| `event_id` | `str` (`large_string`) | Event identifier (joins to `markets.event_id`, `trades.event_id`). |
| `event_ticker` | `str` | Short platform slug / ticker. |
| `series_id` | `str` | Parent series identifier (for recurring events), if any. |
| `title` | `str` | Event title displayed on Polymarket. |
| `category` | `str` | Canonical category (`Sports`, `Crypto`, `Finance`, `Politics`, `Tech`, `Culture`, `Weather`, or `Untagged`). |
| `category_original` | `str` | Original Polymarket platform tag prior to canonical mapping. |
| `event_start_time` | `timestamp[ns, tz=UTC]` | Earliest `market_start_time` among constituent markets. |
| `mutually_exclusive` | `bool` | Whether constituent markets resolve mutually exclusively. |
| `volume` | `float64` | Total trading volume across constituent markets (USDC contract notional). |
| `open_interest` | `float64` | Total open interest across constituent markets at sample end. |
| `n_questions` | `uint32` | Number of constituent markets in this event. |
| `multi_category_flag` | `bool` | `True` if constituent markets span multiple canonical categories. |

#### `markets` (`markets.parquet`)
| Column | Type | Description |
| :--- | :--- | :--- |
| `market_id` | `int64` | Unique market identifier. |
| `question` | `str` | Market question text displayed on Polymarket. |
| `category` | `str` | Canonical category (`Sports`, `Crypto`, `Finance`, `Politics`, `Tech`, `Culture`, `Weather`, or `Untagged`). |
| `category_original` | `str` | Original Polymarket tag before mapping. |
| `event_id` | `str` | Parent event ID (`events.event_id`). |
| `outcome_yes` | `bool` | `True` for binary markets where the "Yes" side resolved as the winner (`null` if unresolved). |
| `market_start_time` | `timestamp[ns, tz=UTC]` | Trading start time. |
| `close_time` | `timestamp[ns, tz=UTC]` | Time trading closed (settlement time when resolved). |
| `expiration_time` | `timestamp[ns, tz=UTC]` | Scheduled expiration / settlement time. |
| `can_close_early` | `bool` | Whether the market is allowed to close before `expiration_time`. |
| `taker_base_fee` | `int64` | Taker base fee in basis points (`0` before Q4 2024 fee introduction). |
| `has_fee` | `bool` | Convenience flag: `True` iff `taker_base_fee > 0`. |

#### `predictions` (`predictions.parquet`)
| Column | Type | Description |
| :--- | :--- | :--- |
| `prediction_id` | `str` | On-chain CTF conditional token ID. |
| `market_id` | `int64` | Parent market ID (`markets.market_id`). |
| `outcome` | `str` | Outcome label (e.g., `"Yes"`, `"No"`, `"Trump"`, team name). |
| `outcome_idx` | `int64` | Zero-based index of this outcome within the market. |
| `n_outcomes` | `int64` | Total number of outcome tokens in the parent market. |
| `negative_token` | `str` | Complementary token ID (the opposite side in two-outcome markets). |
| `winner` | `bool` | `True` if this outcome resolved as the winner (`null` until resolved). |

---

### 5.2 Trade & OHLCV Tables

#### `trades` (`trades/year=YYYY/month=MM/day=DD/data.parquet`)
| Column | Type | Description |
| :--- | :--- | :--- |
| `trade_id` | `str` | Polygon transaction hash. |
| `timestamp` | `timestamp[ns, tz=UTC]` | Block timestamp (natural UTC time). |
| `market_id` | `str` | Market ID (stored as string; cast to `int64` to join with `markets`). |
| `event_id` | `str` | Parent event ID. |
| `prediction_id` | `str` | Conditional token traded (`predictions.prediction_id`). |
| `outcome` | `str` | Outcome label. |
| `winner` | `bool` | Whether this outcome resolved as the winner (`null` until resolved). |
| `category` | `str` | Canonical category inherited from parent event. |
| `category_original` | `str` | Original Polymarket tag. |
| `price` | `float64` | Execution price in USDC per share (0 to 1). |
| `quantity` | `float64` | Number of conditional token shares traded (`price * quantity` = USD notional). |
| `maker_address` | `str` | Reconciled end-user wallet on the passive (maker) side. |
| `taker_address` | `str` | Reconciled end-user wallet on the aggressive (taker) side. |
| `taker_bought` | `bool` | `True` if taker bought tokens; `False` if taker sold tokens. |

#### `ohlcv_1d`, `ohlcv_1h`, `ohlcv_5m`
Bars are emitted **only** for `(prediction_id, timestamp)` buckets with at least one trade (no forward-filling or synthetic flat bars).

| Column | Type | Description |
| :--- | :--- | :--- |
| `prediction_id` | `str` | Conditional token ID. |
| `timestamp` | `timestamp[ns, tz=UTC]` | Start of the bar truncated to frequency (daily bars start at `00:00 UTC`). |
| `market_id` | `str` | Parent market ID (cast as string). |
| `outcome` | `str` | Outcome label. |
| `open` | `float64` | First trade price in the bar. |
| `high` | `float64` | Highest trade price in the bar. |
| `low` | `float64` | Lowest trade price in the bar. |
| `close` | `float64` | Last trade price in the bar. |
| `volume` | `float64` | Sum of trade `quantity` (shares) in the bar. |
| `trade_count` | `int64` | Number of fills in the bar. |
| `open_interest` | `float64` | **`ohlcv_1d` only:** Sum of strictly-positive user positions at end of day (`null` if no positions reconstructed). |

---

### 5.3 User-Level Summary Tables

#### `user_pnl_summary` (`user_pnl_summary.parquet` — 43 columns)
One row per user (`user_address`) with terminal PnL across **5 methodological variants**. Absent users for a variant are filled with `0.0` (not `null`). Note that `pnl_total` can exceed the sum of the 7 category columns because `Untagged` markets are included in `*_total` but omitted from category breakdowns.

* **Identifier:** `user_address` (`str`)
* **Base Decomposition (for `pnl_*` only):** `portfolio_value` (mark-to-market open positions at sample end) and `usdc_balance` (net cash + settled payouts), satisfying `portfolio_value + usdc_balance == pnl_total`.
* **5 Variants × 8 Columns** (`_total`, `_sports`, `_crypto`, `_finance`, `_politics`, `_tech`, `_culture`, `_weather` — all `float64`):
  1. `pnl_*`: Base — all trades, all markets, no spread adjustment.
  2. `pnl_resolved_*`: Restricted to markets settled by sample end (`winner` not null).
  3. `pnl_no_fee_*`: Restricted to zero-fee markets (`has_fee = False`).
  4. `pnl_spread_adj_*`: Base PnL deducting a `0.005` (0.5¢) half-spread penalty per fill.
  5. `pnl_spread_adj_resolved_*`: Resolved-only markets with the `0.005` half-spread penalty.

#### `user_features` (`user_features.parquet` — 87 columns)
One row per user (`user_address`) computed over their full-sample trading history (including suspected wash trades):

* **Identifier (1):** `user_address` (`str`)
* **Activity Counts (8):** `n_trades` (`uint32`), `n_transactions` (`uint32`), `n_maker_trades` (`int64`), `n_maker_transactions` (`uint32`), `n_markets` (`uint32`), `n_events` (`uint32`), `n_categories` (`uint32`), `n_counterparties` (`uint32`).
* **Volume & Sizing (8, `float64`):** `total_volume`, `avg_trade_volume`, `median_trade_volume`, `max_trade_volume`, `volume_std`, `trade_size_cv`, `volume_gini`, `max_trade_frac`.
* **Price Behavior (6, `float64`):** `avg_price_traded`, `price_std`, `frac_extreme_price` (`price < 0.10` or `> 0.90`), `frac_midrange`, `frac_longshot` (`price < 0.10`), `frac_sureshot` (`price > 0.90`). *(Note: `frac_longshot + frac_sureshot = frac_extreme_price` as of v1.3.)*
* **Maker vs. Taker (4, `float64`):** `frac_maker`, `maker_volume`, `frac_maker_volume`, `maker_txn_to_trade_ratio`.
* **Buy vs. Sell (6, `float64`):** `frac_buys`, `buy_volume`, `sell_volume`, `net_volume`, `buy_sell_ratio`, `avg_trade_imbalance`.
* **Dates & Cadence (11):** `first_trade` (`timestamp[ns, tz=UTC]`), `last_trade` (`timestamp[ns, tz=UTC]`), `first_trade_date` (`date32`), `last_trade_date` (`date32`), `active_days` (`uint32`), `trading_span_days` (`int64`), `active_day_ratio` (`float64`), `trades_per_week` (`float64`), `median_time_between_trades` (`float64`), `trading_regularity` (`float64`), `burst_trading_score` (`float64`).
* **Schedule (4):** `frac_night_trading` (`float64`), `frac_weekend_trading` (`float64`), `frac_day_trading` (`float64`), `peak_trading_hour` (`int8`, 0–23 UTC).
* **Market-Life Timing & Mix (12, `float64`):** `avg_time_to_resolution`, `avg_market_age_at_trade`, `frac_early_trader`, `frac_late_trader`, `frac_new_market_trades`, `frac_closing_market_trades`, `frac_binary_markets`, `frac_multi_outcome`, `avg_market_volume`, `avg_market_liquidity`, `avg_trades_per_market`, `avg_volume_per_market`.
* **Concentration & Wash-Trading Proxies (9, `float64`):** `category_hhi`, `category_entropy`, `category_hhi_inverse`, `counterparty_hhi`, `counterparty_hhi_inverse`, `counterparty_ratio`, `repeat_counterparty_rate`, `market_hhi`, `market_hhi_inverse`.
* **Position Management (7, `float64`):** `oneshot_ratio`, `frac_both_sides`, `avg_positions_per_market`, `position_turnover`, `round_trip_rate`, `frac_held_to_resolution`, `avg_holding_duration` (seconds).
* **Per-Category Activity (11):** `frac_politics`, `frac_sports`, `frac_crypto`, `frac_other_categories` (`float64`); binary indicators `traded_sports`, `traded_crypto`, `traded_finance`, `traded_politics`, `traded_tech`, `traded_culture`, `traded_weather` (`int8`, `0`/`1`).

---

### 5.4 PnL Time-Series & Change Panels

#### `pnl_daily` (and `_resolved`, `_no_fee`, `_resolved_no_fee`)
| Column | Type | Description |
| :--- | :--- | :--- |
| `user_address` | `str` | Reconciled end-user wallet. |
| `snapshot_time` | `timestamp[us, tz=UTC]` | End-of-day timestamp (`+1 day` right-boundary convention). |
| `pnl` | `float64` | `portfolio_value + usdc_balance`. |
| `portfolio_value` | `float64` | Mark-to-market value of open positions at closing mid price. |
| `usdc_balance` | `float64` | Reconstructed USDC cash account. |

#### `pnl_category_daily` (and `_resolved`, `_no_fee`, `_resolved_no_fee`)
Identical to `pnl_daily`, plus `category` (`str` — one of the 7 canonical categories; `Untagged` markets are excluded, so summing across categories may not equal `pnl_daily.pnl`).

#### `pnl_change_daily` & `pnl_change_monthly`
| Column | Type | Description |
| :--- | :--- | :--- |
| `user_address` | `str` | Reconciled end-user wallet. |
| `day` / `month` | `timestamp[us, tz=UTC]` | Right-boundary UTC timestamp (`day` in `pnl_change_daily`; `month` in `pnl_change_monthly`). |
| `pnl_change` | `float64` | Daily or monthly delta in mark-to-market PnL (`pnl(t) - pnl(t - 1)`). |

---

## 6. Critical Methodology & Conventions

### 6.1 Sparse Delta Encoding
`pnl_daily*` and `pnl_category_daily*` only store rows on days when a user's PnL changed (via trading or market resolution). To obtain a dense daily panel (every user × every day), forward-fill using `polars.join_asof` against a daily date grid.

### 6.2 Timestamp Conventions (Natural vs. `+1 Day` Right-Boundary)
All timestamps are **UTC** anchored at midnight (`00:00 UTC`):
* **Event panels (`trades`, `ohlcv_*`) use natural timestamps:** A trade at `2025-06-15 18:18 UTC` lives in partition `day=15`.
* **Snapshot & delta panels (`pnl_daily*`, `pnl_category_daily*`, `pnl_change_*`) use a `+1 day` right-boundary convention:** A label `X 00:00 UTC` (and Hive partition `day=X`) summarizes state at the close of day `X - 1` (or change accumulated during day `X - 1`).
  * *Example:* A user's first trade at `2025-06-15 18:18 UTC` first appears in `pnl_daily` at `snapshot_time = 2025-06-16 00:00 UTC` (partition `day=16`). This aligns directly with `join_asof` against a midnight-keyed price grid.

### 6.3 Variant Filtering (v1.1+)
The `*_resolved` (`close_time <= 2026-03-29`) and `*_no_fee` (`has_fee == False`) filters are applied at the **trade/position-building stage** rather than post-aggregation. Each variant is structurally zero-sum across its subset (modulo platform-collected fees and non-user counterparties).

### 6.4 Wash Trading Detection
Wash trading is **measured but not filtered out** of `trades`, `pnl_*`, or `user_features`. Counterparty concentration is measured via:
$$\text{HHI}_u = \sum_c s_{u,c}^2$$
where $s_{u,c}$ is the share of user $u$'s dollar volume traded against counterparty $c$. The companion paper flags users with `counterparty_hhi >= 0.5` and `n_trades >= 100` as suspected wash traders.

---

## 7. Common Query Recipes (Polars)

### Load Summary & Top Winners
```python
import polars as pl

users = pl.read_parquet("user_pnl_summary.parquet")
top_winners = users.sort("pnl_total", descending=True).head(100)
```

### Filter Out Suspected Wash Traders
```python
features = pl.read_parquet("user_features.parquet")
users = pl.read_parquet("user_pnl_summary.parquet")

clean_users = (
    features.filter((pl.col("n_trades") >= 100) & (pl.col("counterparty_hhi") < 0.5))
    .join(users, on="user_address", how="left")
)
```

### Join `trades` with `predictions` and `markets`
```python
trades = pl.scan_parquet("trades/**/*.parquet", hive_partitioning=False)
predictions = pl.read_parquet("predictions.parquet").lazy()
markets = pl.read_parquet("markets.parquet").lazy()

enriched = (
    trades
    .drop("market_id")  # avoid str vs int64 mismatch; pull int64 market_id from predictions
    .join(predictions, on="prediction_id", how="left")
    .join(markets.select("market_id", "question", "close_time", "has_fee"), on="market_id", how="left")
    .collect()
)
```

### Forward-Fill Sparse Daily PnL to Dense Series
```python
from datetime import date
import polars as pl

sparse = pl.scan_parquet("pnl_daily/**/*.parquet", hive_partitioning=False)
grid = pl.LazyFrame({
    "snapshot_time": pl.date_range(date(2022, 11, 11), date(2026, 3, 29), "1d", eager=True)
})
users = sparse.select("user_address").unique()

dense = (
    users.join(grid, how="cross")
    .sort("user_address", "snapshot_time")
    .join_asof(
        sparse.sort("user_address", "snapshot_time"),
        on="snapshot_time",
        by="user_address",
    )
    .with_columns(pl.col("pnl").fill_null(0.0))
    .collect()
)
```
