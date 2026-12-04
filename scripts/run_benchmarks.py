"""Orchestrate the 2x2 MPA2P Lakehouse benchmark matrix via Docker Compose and spark-submit."""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.collect_spark_metrics import collect_app_metrics


@dataclass(frozen=True)
class BenchmarkRunSpec:
    """Configuration for one cell of the 2x2 (cluster x scale) experimental matrix."""

    run_id: str
    mode: str
    scale: str
    expected_workers: int
    total_executor_cores: int
    executor_cores: int
    executor_memory: str
    driver_memory: str = "1536m"


BENCHMARK_MATRIX: tuple[BenchmarkRunSpec, ...] = (
    BenchmarkRunSpec(
        run_id="single_S1",
        mode="single",
        scale="S1",
        expected_workers=1,
        total_executor_cores=4,
        executor_cores=4,
        executor_memory="6g",
    ),
    BenchmarkRunSpec(
        run_id="distributed_S1",
        mode="distributed",
        scale="S1",
        expected_workers=2,
        total_executor_cores=4,
        executor_cores=2,
        executor_memory="2560m",
    ),
    BenchmarkRunSpec(
        run_id="single_S2",
        mode="single",
        scale="S2",
        expected_workers=1,
        total_executor_cores=4,
        executor_cores=4,
        executor_memory="6g",
    ),
    BenchmarkRunSpec(
        run_id="distributed_S2",
        mode="distributed",
        scale="S2",
        expected_workers=2,
        total_executor_cores=4,
        executor_cores=2,
        executor_memory="2560m",
    ),
)


def _run_cmd(
    cmd: list[str],
    cwd: Path = PROJECT_ROOT,
    capture: bool = False,
    dry_run: bool = False,
) -> subprocess.CompletedProcess[str]:
    print(f"[CMD] {' '.join(cmd)}", flush=True)
    if dry_run:
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        check=True,
        text=True,
        capture_output=capture,
    )


def _fetch_json(url: str, timeout: float = 5.0) -> Any:
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _wait_for_spark_workers(
    master_url: str,
    expected_workers: int,
    timeout_sec: int = 120,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Poll Spark Master JSON endpoint until expected alive workers are registered."""
    if dry_run:
        return {"aliveworkers": expected_workers, "cores": expected_workers * 2}

    json_url = f"{master_url.rstrip('/')}/json/"
    deadline = time.monotonic() + timeout_sec
    last_err: Exception | str = "timeout"

    while time.monotonic() < deadline:
        try:
            payload = _fetch_json(json_url)
            workers = [
                w for w in payload.get("workers", []) if w.get("state") == "ALIVE"
            ]
            if payload.get("status") == "ALIVE" and len(workers) == expected_workers:
                print(
                    f"[READY] Spark Master reports {len(workers)} ALIVE worker(s), "
                    f"cores={payload.get('cores')}, memory={payload.get('memory')} MB",
                    flush=True,
                )
                return payload
            last_err = (
                f"status={payload.get('status')}, alive_workers={len(workers)} "
                f"(expected {expected_workers})"
            )
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError) as exc:
            last_err = exc
        time.sleep(2.0)

    raise RuntimeError(
        f"Spark Master at {json_url} did not reach {expected_workers} worker(s) "
        f"within {timeout_sec}s: {last_err}"
    )


def _wait_for_iceberg_rest(
    iceberg_url: str, timeout_sec: int = 90, dry_run: bool = False
) -> None:
    """Wait for the Iceberg REST catalog /v1/config endpoint to respond."""
    if dry_run:
        return
    config_url = f"{iceberg_url.rstrip('/')}/v1/config"
    deadline = time.monotonic() + timeout_sec
    last_err: Exception | str = "timeout"
    while time.monotonic() < deadline:
        try:
            _fetch_json(config_url)
            print(f"[READY] Iceberg REST catalog reachable at {config_url}", flush=True)
            return
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError) as exc:
            last_err = exc
        time.sleep(2.0)
    raise RuntimeError(f"Iceberg REST catalog unreachable at {config_url}: {last_err}")


def _reset_lakehouse_state(
    base_compose_file: str,
    distributed_compose_file: str,
    reset_volume_suffixes: tuple[str, ...],
    dry_run: bool = False,
) -> None:
    """Stop containers and remove only Lakehouse storage/catalog volumes (keep spark-events)."""
    _run_cmd(
        [
            "docker",
            "compose",
            "-f",
            base_compose_file,
            "-f",
            distributed_compose_file,
            "down",
            "--remove-orphans",
        ],
        dry_run=dry_run,
    )

    if dry_run:
        return

    vol_proc = _run_cmd(
        ["docker", "volume", "ls", "--format", "{{.Name}}"],
        capture=True,
    )
    existing_volumes = [line.strip() for line in vol_proc.stdout.splitlines() if line.strip()]
    to_remove = [
        vol
        for vol in existing_volumes
        if any(
            vol == suffix or vol.endswith(f"_{suffix}")
            for suffix in reset_volume_suffixes
        )
    ]
    for vol in to_remove:
        print(f"[RESET] Removing Docker volume {vol}", flush=True)
        _run_cmd(["docker", "volume", "rm", "-f", vol])


def _spark_submit(
    master_container: str,
    spark_master_uri: str,
    spec: BenchmarkRunSpec,
    script_path: str,
    script_args: list[str],
    shuffle_partitions: int,
    dry_run: bool = False,
) -> None:
    """Execute one PySpark stage inside the Spark master container."""
    cmd = [
        "docker",
        "exec",
        "-e",
        "PYTHONPATH=/opt/mpa2p",
        master_container,
        "/opt/spark/bin/spark-submit",
        "--master",
        spark_master_uri,
        "--total-executor-cores",
        str(spec.total_executor_cores),
        "--executor-cores",
        str(spec.executor_cores),
        "--executor-memory",
        spec.executor_memory,
        "--driver-memory",
        spec.driver_memory,
        "--conf",
        f"spark.sql.shuffle.partitions={shuffle_partitions}",
        "--conf",
        "spark.executorEnv.PYTHONPATH=/opt/mpa2p",
        script_path,
        *script_args,
    ]
    _run_cmd(cmd, dry_run=dry_run)


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _execute_single_run(
    spec: BenchmarkRunSpec,
    args: argparse.Namespace,
) -> dict[str, Any]:
    """Reset environment, start target cluster topology, run Stages 1->4, and gather metrics."""
    mode_compose_file = (
        args.single_compose_file
        if spec.mode == "single"
        else args.distributed_compose_file
    )
    compose_cmd = ["docker", "compose", "-f", args.compose_file, "-f", mode_compose_file]
    results_host_dir = Path(args.results_dir) / spec.run_id
    results_host_dir.mkdir(parents=True, exist_ok=True)
    container_results_root = args.container_results_dir.rstrip("/")
    container_run_dir = f"{container_results_root}/{spec.run_id}"

    _reset_lakehouse_state(
        base_compose_file=args.compose_file,
        distributed_compose_file=args.distributed_compose_file,
        reset_volume_suffixes=tuple(args.reset_volumes),
        dry_run=args.dry_run,
    )

    _run_cmd(
        [*compose_cmd, "up", "-d"],
        dry_run=args.dry_run,
    )

    _wait_for_iceberg_rest(args.iceberg_rest_url, dry_run=args.dry_run)
    cluster_info = _wait_for_spark_workers(
        args.spark_master_ui,
        expected_workers=spec.expected_workers,
        dry_run=args.dry_run,
    )

    stages = [
        (
            "stage1",
            f"{args.container_project_dir}/src/pipeline/stage1_ingest.py",
            [
                "--scale",
                spec.scale,
                "--data-dir",
                args.container_data_dir,
                "--metrics-out",
                f"{container_run_dir}/stage1_metrics.json",
            ],
        ),
        (
            "stage2",
            f"{args.container_project_dir}/src/pipeline/stage2_merge_timetravel.py",
            [
                "--scale",
                spec.scale,
                "--metrics-out",
                f"{container_run_dir}/stage2_metrics.json",
            ],
        ),
        (
            "stage3",
            f"{args.container_project_dir}/src/pipeline/stage3_join_filter.py",
            [
                "--scale",
                spec.scale,
                "--metrics-out",
                f"{container_run_dir}/stage3_metrics.json",
            ],
        ),
        (
            "stage4",
            f"{args.container_project_dir}/src/pipeline/stage4_gold_aggregate.py",
            [
                "--scale",
                spec.scale,
                "--run-id",
                spec.run_id,
                "--results-dir",
                container_results_root,
                "--metrics-out",
                f"{container_run_dir}/stage4_metrics.json",
            ],
        ),
    ]

    for stage_key, script_path, stage_args in stages:
        print(f"[RUN:{spec.run_id}] Starting {stage_key}...", flush=True)
        _spark_submit(
            master_container=args.master_container,
            spark_master_uri=args.spark_master_uri,
            spec=spec,
            script_path=script_path,
            script_args=stage_args,
            shuffle_partitions=args.shuffle_partitions,
            dry_run=args.dry_run,
        )

    if args.dry_run:
        return {"run_id": spec.run_id, "mode": spec.mode, "scale": spec.scale, "dry_run": True}

    stage_telemetry = {
        f"stage{i}": _load_json(results_host_dir / f"stage{i}_metrics.json")
        for i in range(1, 5)
    }

    spark_history_stages: dict[str, Any] = {}
    agg_spark = {
        "shuffleReadBytes": 0,
        "shuffleWriteBytes": 0,
        "memoryBytesSpilled": 0,
        "diskBytesSpilled": 0,
        "inputRecords": 0,
        "outputRecords": 0,
        "executorRunTime": 0,
    }
    for stage_key, telem in stage_telemetry.items():
        app_id = telem["app_id"]
        metrics = collect_app_metrics(app_id=app_id, history_url=args.history_url)
        spark_history_stages[stage_key] = metrics
        for field in agg_spark:
            agg_spark[field] += int(metrics.get(field, 0))

    bytes_per_mb = 1024.0 * 1024.0
    spark_summary = {
        "run_id": spec.run_id,
        "stages": spark_history_stages,
        "totals": {
            **agg_spark,
            "shuffle_read_mb": round(agg_spark["shuffleReadBytes"] / bytes_per_mb, 3),
            "shuffle_write_mb": round(agg_spark["shuffleWriteBytes"] / bytes_per_mb, 3),
            "memory_spilled_mb": round(agg_spark["memoryBytesSpilled"] / bytes_per_mb, 3),
            "disk_spilled_mb": round(agg_spark["diskBytesSpilled"] / bytes_per_mb, 3),
            "executor_run_time_sec": round(agg_spark["executorRunTime"] / 1000.0, 3),
        },
    }
    (results_host_dir / "spark_metrics.json").write_text(
        json.dumps(spark_summary, indent=2) + "\n", encoding="utf-8"
    )

    stage_times = {
        f"{k}_sec": float(v["wall_time_sec"]) for k, v in stage_telemetry.items()
    }
    total_wall_time_sec = round(sum(stage_times.values()), 4)
    ohlcv_bars = int(stage_telemetry["stage1"]["row_counts"].get("ohlcv_5m", 0))
    throughput = (
        round(ohlcv_bars / total_wall_time_sec, 2) if total_wall_time_sec > 0 else 0.0
    )

    return {
        "run_id": spec.run_id,
        "mode": spec.mode,
        "scale": spec.scale,
        "expected_workers": spec.expected_workers,
        "alive_workers_verified": len(cluster_info.get("workers", [])),
        "total_executor_cores": spec.total_executor_cores,
        "executor_cores": spec.executor_cores,
        "executor_memory": spec.executor_memory,
        **stage_times,
        "total_wall_time_sec": total_wall_time_sec,
        "ohlcv_5m_bars": ohlcv_bars,
        "throughput_bars_per_sec": throughput,
        "matched_bars_ge_1h": int(
            stage_telemetry["stage3"]["row_counts"].get("matched_bars_ge_1h", 0)
        ),
        "distinct_winning_markets": int(
            stage_telemetry["stage3"]["row_counts"].get("distinct_winning_markets", 0)
        ),
        "pruning_stats": stage_telemetry["stage3"].get("pruning_stats", {}),
        "stage2_snapshots": stage_telemetry["stage2"].get("snapshot_ids", {}),
        "stage2_row_counts": stage_telemetry["stage2"].get("row_counts", {}),
        "spark_totals": spark_summary["totals"],
    }


def _write_benchmark_outputs(runs: list[dict[str, Any]], results_dir: Path) -> None:
    """Compute speedup vs single-node per scale and write JSON + CSV summaries."""
    single_times = {
        r["scale"]: r["total_wall_time_sec"]
        for r in runs
        if r.get("mode") == "single" and r.get("total_wall_time_sec")
    }
    for r in runs:
        baseline = single_times.get(r["scale"])
        total = r.get("total_wall_time_sec", 0.0)
        r["speedup_vs_single"] = (
            round(baseline / total, 4) if baseline and total > 0 else None
        )

    summary_payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "runs": runs,
    }
    summary_json = results_dir / "benchmark_summary.json"
    summary_json.write_text(
        json.dumps(summary_payload, indent=2) + "\n", encoding="utf-8"
    )

    csv_path = results_dir / "benchmark_table.csv"
    fieldnames = [
        "run_id",
        "mode",
        "scale",
        "expected_workers",
        "total_executor_cores",
        "executor_memory",
        "stage1_sec",
        "stage2_sec",
        "stage3_sec",
        "stage4_sec",
        "total_wall_time_sec",
        "speedup_vs_single",
        "ohlcv_5m_bars",
        "throughput_bars_per_sec",
        "matched_bars_ge_1h",
        "distinct_winning_markets",
        "total_files",
        "targeted_scanned_files",
        "targeted_pruned_files",
        "pruned_pct",
        "shuffle_read_mb",
        "shuffle_write_mb",
        "memory_spilled_mb",
        "disk_spilled_mb",
        "executor_run_time_sec",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for r in runs:
            pruning = r.get("pruning_stats", {})
            spark_tot = r.get("spark_totals", {})
            writer.writerow(
                {
                    "run_id": r["run_id"],
                    "mode": r["mode"],
                    "scale": r["scale"],
                    "expected_workers": r["expected_workers"],
                    "total_executor_cores": r["total_executor_cores"],
                    "executor_memory": r["executor_memory"],
                    "stage1_sec": r.get("stage1_sec"),
                    "stage2_sec": r.get("stage2_sec"),
                    "stage3_sec": r.get("stage3_sec"),
                    "stage4_sec": r.get("stage4_sec"),
                    "total_wall_time_sec": r.get("total_wall_time_sec"),
                    "speedup_vs_single": r.get("speedup_vs_single"),
                    "ohlcv_5m_bars": r.get("ohlcv_5m_bars"),
                    "throughput_bars_per_sec": r.get("throughput_bars_per_sec"),
                    "matched_bars_ge_1h": r.get("matched_bars_ge_1h"),
                    "distinct_winning_markets": r.get("distinct_winning_markets"),
                    "total_files": pruning.get("total_files"),
                    "targeted_scanned_files": pruning.get("targeted_scanned_files"),
                    "targeted_pruned_files": pruning.get("targeted_pruned_files"),
                    "pruned_pct": pruning.get("pruned_pct"),
                    "shuffle_read_mb": spark_tot.get("shuffle_read_mb"),
                    "shuffle_write_mb": spark_tot.get("shuffle_write_mb"),
                    "memory_spilled_mb": spark_tot.get("memory_spilled_mb"),
                    "disk_spilled_mb": spark_tot.get("disk_spilled_mb"),
                    "executor_run_time_sec": spark_tot.get("executor_run_time_sec"),
                }
            )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the 2x2 MPA2P Lakehouse benchmark matrix."
    )
    parser.add_argument(
        "--runs",
        nargs="+",
        choices=[spec.run_id for spec in BENCHMARK_MATRIX],
        default=[spec.run_id for spec in BENCHMARK_MATRIX],
        help="Subset of benchmark runs to execute (default: all 4).",
    )
    parser.add_argument(
        "--compose-file",
        default=str(PROJECT_ROOT / "docker-compose.yml"),
        help="Path to base docker-compose.yml",
    )
    parser.add_argument(
        "--single-compose-file",
        default=str(PROJECT_ROOT / "docker-compose.single.yml"),
        help="Path to single-worker compose overlay",
    )
    parser.add_argument(
        "--distributed-compose-file",
        default=str(PROJECT_ROOT / "docker-compose.distributed.yml"),
        help="Path to distributed-worker compose overlay",
    )
    parser.add_argument(
        "--reset-volumes",
        nargs="+",
        default=["garage-data", "iceberg-catalog-data"],
        help="Docker volume names/suffixes to remove between runs.",
    )
    parser.add_argument("--master-container", default="mpa2p-spark-master")
    parser.add_argument("--spark-master-uri", default="spark://spark-master:7077")
    parser.add_argument("--spark-master-ui", default="http://localhost:8080")
    parser.add_argument("--iceberg-rest-url", default="http://localhost:8181")
    parser.add_argument("--history-url", default="http://localhost:18080")
    parser.add_argument("--container-project-dir", default="/opt/mpa2p")
    parser.add_argument("--container-data-dir", default="/data/raw")
    parser.add_argument("--container-results-dir", default="/opt/mpa2p/results")
    parser.add_argument("--results-dir", default=str(PROJECT_ROOT / "results"))
    parser.add_argument("--shuffle-partitions", type=int, default=32)
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    selected_specs = [spec for spec in BENCHMARK_MATRIX if spec.run_id in args.runs]
    results_dir = Path(args.results_dir)
    results_dir.mkdir(parents=True, exist_ok=True)

    run_records: list[dict[str, Any]] = []
    for spec in selected_specs:
        print(f"\n=== Benchmark Run: {spec.run_id} ===", flush=True)
        record = _execute_single_run(spec, args)
        run_records.append(record)

    if not args.dry_run:
        # Preserve any existing runs in benchmark_summary.json if only a subset was re-run.
        summary_path = results_dir / "benchmark_summary.json"
        if len(selected_specs) < len(BENCHMARK_MATRIX) and summary_path.exists():
            previous = _load_json(summary_path).get("runs", [])
            merged_by_id = {r["run_id"]: r for r in previous}
            for r in run_records:
                merged_by_id[r["run_id"]] = r
            ordered = [
                merged_by_id[s.run_id]
                for s in BENCHMARK_MATRIX
                if s.run_id in merged_by_id
            ]
            _write_benchmark_outputs(ordered, results_dir)
        else:
            _write_benchmark_outputs(run_records, results_dir)


if __name__ == "__main__":
    main()
