"""Collect stage-level Spark execution metrics from the Spark History Server REST API."""

from __future__ import annotations

import argparse
import json
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


def _fetch_json(url: str, timeout: float = 10.0) -> Any:
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def collect_app_metrics(
    app_id: str,
    history_url: str = "http://localhost:18080",
    retries: int = 15,
    retry_delay: float = 2.0,
) -> dict[str, Any]:
    """Query Spark History Server for an application's aggregated stage metrics."""
    base = history_url.rstrip("/")
    stages_url = f"{base}/api/v1/applications/{app_id}/stages"

    stages: list[dict[str, Any]] | None = None
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            data = _fetch_json(stages_url)
            if isinstance(data, list) and data:
                stages = data
                break
            last_err = RuntimeError(f"Empty stage list for {app_id}")
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError) as exc:
            last_err = exc
        if attempt < retries:
            time.sleep(retry_delay)

    if stages is None:
        raise RuntimeError(
            f"Failed to retrieve Spark History metrics from {stages_url}: {last_err}"
        )

    totals = {
        "shuffleReadBytes": 0,
        "shuffleWriteBytes": 0,
        "memoryBytesSpilled": 0,
        "diskBytesSpilled": 0,
        "inputRecords": 0,
        "outputRecords": 0,
        "executorRunTime": 0,
    }
    stage_count = 0
    skipped_stages = 0

    for st in stages:
        if st.get("status") == "SKIPPED":
            skipped_stages += 1
            continue
        stage_count += 1
        for key in totals:
            totals[key] += int(st.get(key) or 0)

    bytes_per_mb = 1024.0 * 1024.0
    return {
        "app_id": app_id,
        "history_url": base,
        "stage_count": stage_count,
        "skipped_stages": skipped_stages,
        **totals,
        "shuffle_read_mb": round(totals["shuffleReadBytes"] / bytes_per_mb, 3),
        "shuffle_write_mb": round(totals["shuffleWriteBytes"] / bytes_per_mb, 3),
        "memory_spilled_mb": round(totals["memoryBytesSpilled"] / bytes_per_mb, 3),
        "disk_spilled_mb": round(totals["diskBytesSpilled"] / bytes_per_mb, 3),
        "executor_run_time_sec": round(totals["executorRunTime"] / 1000.0, 3),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Collect Spark History Server metrics for a Spark application ID."
    )
    parser.add_argument("--app-id", required=True, help="Spark application ID")
    parser.add_argument(
        "--history-url",
        default="http://localhost:18080",
        help="Spark History Server base URL",
    )
    parser.add_argument("--retries", type=int, default=8)
    parser.add_argument("--retry-delay", type=float, default=2.0)
    parser.add_argument("--out", default=None, help="Optional JSON output path")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    metrics = collect_app_metrics(
        app_id=args.app_id,
        history_url=args.history_url,
        retries=args.retries,
        retry_delay=args.retry_delay,
    )
    serialized = json.dumps(metrics, indent=2)
    print(serialized)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(serialized + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
