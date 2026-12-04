"""Automated QA validation suite for MPA2P benchmark telemetry and Gold outputs.

Compatible with both standard-library `unittest` and `pytest`.
"""

from __future__ import annotations

import csv
import json
import unittest
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = PROJECT_ROOT / "results"

RUN_IDS: tuple[str, ...] = (
    "single_S1",
    "distributed_S1",
    "single_S2",
    "distributed_S2",
)
CANONICAL_CATEGORIES: frozenset[str] = frozenset(
    {"Sports", "Crypto", "Finance", "Politics", "Tech", "Culture", "Weather"}
)
HORIZON_BUCKETS: tuple[str, ...] = (">7d", "1d-7d", "1h-24h", "ALL")


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _load_csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


class TestMPA2PBenchmarkArtifacts(unittest.TestCase):
    """Validate benchmark presence, cluster specs, timings, and Spark telemetry."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.summary_path = RESULTS_DIR / "benchmark_summary.json"
        cls.table_path = RESULTS_DIR / "benchmark_table.csv"
        cls.summary = _load_json(cls.summary_path)
        cls.runs_by_id = {r["run_id"]: r for r in cls.summary.get("runs", [])}
        cls.table_rows = {r["run_id"]: r for r in _load_csv_rows(cls.table_path)}

    def test_all_four_runs_and_artifacts_exist(self) -> None:
        self.assertTrue(self.summary_path.is_file())
        self.assertTrue(self.table_path.is_file())
        self.assertEqual(set(self.runs_by_id.keys()), set(RUN_IDS))
        self.assertEqual(set(self.table_rows.keys()), set(RUN_IDS))

        required_files = (
            "stage1_metrics.json",
            "stage2_metrics.json",
            "stage3_metrics.json",
            "stage4_metrics.json",
            "spark_metrics.json",
            "category_accuracy.csv",
            "market_accuracy_stats.json",
        )
        for run_id in RUN_IDS:
            run_dir = RESULTS_DIR / run_id
            self.assertTrue(run_dir.is_dir(), f"Missing directory: {run_dir}")
            for fname in required_files:
                fpath = run_dir / fname
                self.assertTrue(fpath.is_file(), f"Missing artifact: {fpath}")

    def test_worker_counts_equal_cores_and_positive_timings(self) -> None:
        expected_specs = {
            "single_S1": ("single", "S1", 1, 4, "6g"),
            "distributed_S1": ("distributed", "S1", 2, 4, "2560m"),
            "single_S2": ("single", "S2", 1, 4, "6g"),
            "distributed_S2": ("distributed", "S2", 2, 4, "2560m"),
        }
        for run_id, (mode, scale, workers, cores, mem) in expected_specs.items():
            run = self.runs_by_id[run_id]
            self.assertEqual(run["mode"], mode)
            self.assertEqual(run["scale"], scale)
            self.assertEqual(run["expected_workers"], workers)
            self.assertEqual(run["alive_workers_verified"], workers)
            self.assertEqual(run["total_executor_cores"], cores)
            self.assertEqual(run["executor_memory"], mem)

            stage_sum = 0.0
            for idx in range(1, 5):
                stage_sec = float(run[f"stage{idx}_sec"])
                self.assertGreater(stage_sec, 0.0, f"{run_id} stage{idx}_sec must be > 0")
                stage_sum += stage_sec
                stage_json = _load_json(RESULTS_DIR / run_id / f"stage{idx}_metrics.json")
                self.assertAlmostEqual(float(stage_json["wall_time_sec"]), stage_sec, places=4)

            self.assertGreater(float(run["total_wall_time_sec"]), 0.0)
            self.assertAlmostEqual(float(run["total_wall_time_sec"]), stage_sum, places=3)
            self.assertGreater(float(run["throughput_bars_per_sec"]), 0.0)

    def test_nonzero_spark_history_telemetry(self) -> None:
        for run_id in RUN_IDS:
            spark_metrics = _load_json(RESULTS_DIR / run_id / "spark_metrics.json")
            totals = spark_metrics["totals"]
            self.assertGreater(int(totals["shuffleReadBytes"]), 0, f"{run_id} shuffleReadBytes")
            self.assertGreater(int(totals["shuffleWriteBytes"]), 0, f"{run_id} shuffleWriteBytes")
            self.assertGreater(int(totals["inputRecords"]), 0, f"{run_id} inputRecords")
            self.assertGreater(int(totals["outputRecords"]), 0, f"{run_id} outputRecords")
            self.assertGreater(int(totals["executorRunTime"]), 0, f"{run_id} executorRunTime")

            for stage_idx in range(1, 5):
                st = spark_metrics["stages"][f"stage{stage_idx}"]
                self.assertGreater(int(st["stage_count"]), 0)
                self.assertGreater(int(st["executorRunTime"]), 0)
                self.assertTrue(st["app_id"].startswith("app-"))


class TestMPA2PNumericalEquivalence(unittest.TestCase):
    """Verify exact/tight numerical equivalence between single and distributed runs."""

    def _assert_scale_equivalence(self, single_id: str, dist_id: str) -> None:
        single_rows = {
            (r["category"], r["horizon_bucket"]): r
            for r in _load_csv_rows(RESULTS_DIR / single_id / "category_accuracy.csv")
        }
        dist_rows = {
            (r["category"], r["horizon_bucket"]): r
            for r in _load_csv_rows(RESULTS_DIR / dist_id / "category_accuracy.csv")
        }
        self.assertEqual(set(single_rows.keys()), set(dist_rows.keys()))
        self.assertEqual(len(single_rows), 28)

        for key, s_row in single_rows.items():
            d_row = dist_rows[key]
            self.assertEqual(
                int(s_row["n_markets"]),
                int(d_row["n_markets"]),
                f"{single_id} vs {dist_id} n_markets mismatch at {key}",
            )
            self.assertEqual(
                int(s_row["total_bars"]),
                int(d_row["total_bars"]),
                f"{single_id} vs {dist_id} total_bars mismatch at {key}",
            )
            self.assertEqual(
                int(s_row["accuracy_rank"]),
                int(d_row["accuracy_rank"]),
                f"{single_id} vs {dist_id} accuracy_rank mismatch at {key}",
            )
            self.assertAlmostEqual(
                float(s_row["mean_avg_price"]),
                float(d_row["mean_avg_price"]),
                delta=1e-6,
                msg=f"{single_id} vs {dist_id} mean_avg_price mismatch at {key}",
            )
            self.assertAlmostEqual(
                float(s_row["mean_vwap"]),
                float(d_row["mean_vwap"]),
                delta=1e-6,
                msg=f"{single_id} vs {dist_id} mean_vwap mismatch at {key}",
            )

        s_stats = _load_json(RESULTS_DIR / single_id / "market_accuracy_stats.json")["horizon_stats"]
        d_stats = _load_json(RESULTS_DIR / dist_id / "market_accuracy_stats.json")["horizon_stats"]
        self.assertEqual(set(s_stats.keys()), set(d_stats.keys()))
        for hb in HORIZON_BUCKETS:
            self.assertEqual(s_stats[hb]["n_distinct_markets"], d_stats[hb]["n_distinct_markets"])
            self.assertEqual(s_stats[hb]["total_bars"], d_stats[hb]["total_bars"])
            self.assertAlmostEqual(s_stats[hb]["mean_avg_price"], d_stats[hb]["mean_avg_price"], delta=1e-6)
            self.assertAlmostEqual(s_stats[hb]["mean_vwap"], d_stats[hb]["mean_vwap"], delta=1e-6)

    def test_s1_single_vs_distributed_equivalence(self) -> None:
        self._assert_scale_equivalence("single_S1", "distributed_S1")

    def test_s2_single_vs_distributed_equivalence(self) -> None:
        self._assert_scale_equivalence("single_S2", "distributed_S2")


class TestMPA2PMethodologicalSafeguards(unittest.TestCase):
    """Verify price bounds, final-hour filtering, Iceberg ACID/TT, pruning, and categories."""

    def test_price_bounds_and_post_filter_validity(self) -> None:
        for run_id in RUN_IDS:
            s1 = _load_json(RESULTS_DIR / run_id / "stage1_metrics.json")
            rc = s1["row_counts"]
            self.assertIn("ohlcv_invalid_price_filtered", rc)
            invalid_cnt = int(rc["ohlcv_invalid_price_filtered"])
            self.assertGreaterEqual(invalid_cnt, 0)
            self.assertEqual(int(rc["ohlcv_5m"]), int(rc["ohlcv_raw"]) - invalid_cnt)

            rows = _load_csv_rows(RESULTS_DIR / run_id / "category_accuracy.csv")
            for row in rows:
                avg_p = float(row["mean_avg_price"])
                vwap = float(row["mean_vwap"])
                err = float(row["mean_prediction_error"])
                self.assertGreaterEqual(avg_p, 0.0)
                self.assertLessEqual(avg_p, 1.0)
                self.assertGreaterEqual(vwap, 0.0)
                self.assertLessEqual(vwap, 1.0)
                self.assertGreaterEqual(err, 0.0)
                self.assertLessEqual(err, 1.0)
                self.assertAlmostEqual(avg_p + err, 1.0, delta=1e-5)

    def test_final_hour_exclusion_and_horizon_consistency(self) -> None:
        for run_id in RUN_IDS:
            s1 = _load_json(RESULTS_DIR / run_id / "stage1_metrics.json")
            s3 = _load_json(RESULTS_DIR / run_id / "stage3_metrics.json")
            s4 = _load_json(RESULTS_DIR / run_id / "stage4_metrics.json")
            stats = _load_json(RESULTS_DIR / run_id / "market_accuracy_stats.json")["horizon_stats"]

            ohlcv_total = int(s1["row_counts"]["ohlcv_5m"])
            matched_ge_1h = int(s3["row_counts"]["matched_bars_ge_1h"])
            self.assertGreater(matched_ge_1h, 0)
            self.assertLess(matched_ge_1h, ohlcv_total)
            self.assertEqual(int(s4["row_counts"]["overall_total_bars"]), matched_ge_1h)
            self.assertEqual(int(stats["ALL"]["total_bars"]), matched_ge_1h)

            bucket_sum_bars = (
                int(stats[">7d"]["total_bars"])
                + int(stats["1d-7d"]["total_bars"])
                + int(stats["1h-24h"]["total_bars"])
            )
            self.assertEqual(bucket_sum_bars, matched_ge_1h)

            csv_all_bars = sum(
                int(r["total_bars"])
                for r in _load_csv_rows(RESULTS_DIR / run_id / "category_accuracy.csv")
                if r["horizon_bucket"] == "ALL"
            )
            self.assertEqual(csv_all_bars, matched_ge_1h)

    def test_stage2_ohlcv_unchanged_and_time_travel_strict_increase(self) -> None:
        for run_id in RUN_IDS:
            s2 = _load_json(RESULTS_DIR / run_id / "stage2_metrics.json")
            snaps = s2["snapshot_ids"]
            rc = s2["row_counts"]
            extra = s2["extra"]

            self.assertTrue(snaps["ohlcv_unchanged"])
            self.assertEqual(int(snaps["ohlcv_s1"]), int(snaps["ohlcv_s2"]))
            self.assertNotEqual(int(snaps["predictions_s1"]), int(snaps["predictions_s2"]))
            self.assertNotEqual(int(snaps["markets_s1"]), int(snaps["markets_s2"]))

            self.assertGreater(
                int(rc["post_settlement_resolved_markets"]),
                int(rc["pre_settlement_resolved_markets"]),
            )
            self.assertGreater(
                int(rc["post_settlement_winning_predictions"]),
                int(rc["pre_settlement_winning_predictions"]),
            )
            self.assertGreater(int(rc["newly_settled_markets_delta"]), 0)
            self.assertGreater(int(rc["newly_settled_predictions_delta"]), 0)

            pre_tt = extra["time_travel_pre_settlement"]
            post_tt = extra["time_travel_post_settlement"]
            self.assertGreater(post_tt["resolved_markets"], pre_tt["resolved_markets"])
            self.assertGreater(post_tt["winning_predictions"], pre_tt["winning_predictions"])
            self.assertEqual(set(pre_tt["by_canonical_category"].keys()), CANONICAL_CATEGORIES)
            self.assertEqual(set(post_tt["by_canonical_category"].keys()), CANONICAL_CATEGORIES)

    def test_exactly_seven_canonical_categories_ranked(self) -> None:
        for run_id in RUN_IDS:
            rows = _load_csv_rows(RESULTS_DIR / run_id / "category_accuracy.csv")
            self.assertEqual(len(rows), 28)

            found_categories = {r["category"] for r in rows}
            self.assertEqual(found_categories, CANONICAL_CATEGORIES)
            self.assertNotIn("Untagged", found_categories)

            for hb in HORIZON_BUCKETS:
                hb_rows = [r for r in rows if r["horizon_bucket"] == hb]
                self.assertEqual({r["category"] for r in hb_rows}, CANONICAL_CATEGORIES)
                self.assertEqual(
                    sorted(int(r["accuracy_rank"]) for r in hb_rows),
                    [1, 2, 3, 4, 5, 6, 7],
                )

    def test_iceberg_file_pruning_positive(self) -> None:
        for run_id in RUN_IDS:
            s3 = _load_json(RESULTS_DIR / run_id / "stage3_metrics.json")
            ps = s3["pruning_stats"]
            total_files = int(ps["total_files"])
            scanned = int(ps["targeted_scanned_files"])
            pruned = int(ps["targeted_pruned_files"])
            pruned_pct = float(ps["pruned_pct"])

            self.assertGreater(total_files, 0)
            self.assertGreater(scanned, 0)
            self.assertGreater(pruned, 0)
            self.assertEqual(scanned + pruned, total_files)
            self.assertGreater(pruned_pct, 0.0)
            self.assertAlmostEqual(pruned_pct, round(100.0 * pruned / total_files, 2), places=2)
            self.assertGreater(int(ps["targeted_politics_rows"]), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
