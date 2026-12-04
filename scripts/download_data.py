#!/usr/bin/env python3
"""Parallel, resumable downloader for the Polymarket dataset from Hugging Face."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

REPO_ID = "vgregoire/polymarket-users"
API_BASE = f"https://huggingface.co/api/datasets/{REPO_ID}/tree/main"
RESOLVE_BASE = f"https://huggingface.co/datasets/{REPO_ID}/resolve/main"
TARGET_ROOT_FILES = ("markets.parquet", "predictions.parquet")
TARGET_PREFIX = "ohlcv_5m/"
USER_AGENT = "mpa2p-downloader/1.0"
CHUNK_SIZE = 1024 * 1024  # 1 MiB


def fetch_json_paginated(start_url: str, timeout: int = 30) -> list[dict[str, Any]]:
    """Fetch all pages from a Hugging Face tree API endpoint using Link headers."""
    items: list[dict[str, Any]] = []
    url: str | None = start_url
    while url:
        last_err: Exception | None = None
        for attempt in range(5):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                    items.extend(payload)
                    link_header = resp.headers.get("Link", "")
                    match = re.search(r'<([^>]+)>;\s*rel="next"', link_header)
                    url = match.group(1) if match else None
                    last_err = None
                    break
            except Exception as exc:  # noqa: BLE001
                last_err = exc
                time.sleep(min(2**attempt, 16))
        if last_err is not None:
            raise RuntimeError(f"Failed to list HF tree at {url}: {last_err}") from last_err
    return items


def discover_files() -> list[tuple[str, int]]:
    """Discover markets.parquet, predictions.parquet, and all ohlcv_5m parquet files."""
    root_entries = fetch_json_paginated(API_BASE)
    files: list[tuple[str, int]] = []

    root_by_path = {
        entry["path"]: int(entry["size"])
        for entry in root_entries
        if entry.get("type") == "file"
    }
    for name in TARGET_ROOT_FILES:
        if name not in root_by_path:
            raise RuntimeError(f"Expected root file '{name}' not found in Hugging Face repo")
        files.append((name, root_by_path[name]))

    ohlcv_entries = fetch_json_paginated(f"{API_BASE}/ohlcv_5m?recursive=true")
    ohlcv_files = [
        (entry["path"], int(entry["size"]))
        for entry in ohlcv_entries
        if entry.get("type") == "file"
        and entry["path"].startswith(TARGET_PREFIX)
        and entry["path"].endswith(".parquet")
    ]
    ohlcv_files.sort(key=lambda item: item[0])
    files.extend(ohlcv_files)
    return files


def download_one(
    rel_path: str,
    expected_size: int,
    output_dir: Path,
    retries: int = 5,
    timeout: int = 60,
) -> tuple[str, str, int]:
    """Download a single file with resume and size verification.

    Returns (rel_path, status, size_bytes) where status is 'skipped' or 'downloaded'.
    """
    dest_path = output_dir / rel_path
    dest_path.parent.mkdir(parents=True, exist_ok=True)

    if dest_path.exists() and dest_path.stat().st_size == expected_size:
        return (rel_path, "skipped", expected_size)

    part_path = dest_path.with_name(dest_path.name + ".part")
    url = f"{RESOLVE_BASE}/{rel_path}"

    last_err: Exception | None = None
    for attempt in range(retries):
        try:
            existing_part = part_path.stat().st_size if part_path.exists() else 0
            if existing_part > expected_size:
                part_path.unlink()
                existing_part = 0

            headers = {"User-Agent": USER_AGENT}
            mode = "wb"
            if existing_part > 0:
                headers["Range"] = f"bytes={existing_part}-"
                mode = "ab"

            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status_code = getattr(resp, "status", 200)
                if existing_part > 0 and status_code != 206:
                    # Server ignored Range header; restart clean
                    mode = "wb"
                with open(part_path, mode) as fh:
                    while True:
                        chunk = resp.read(CHUNK_SIZE)
                        if not chunk:
                            break
                        fh.write(chunk)

            actual_size = part_path.stat().st_size
            if actual_size != expected_size:
                raise IOError(
                    f"Size mismatch for {rel_path}: got {actual_size}, expected {expected_size}"
                )

            os.replace(part_path, dest_path)
            return (rel_path, "downloaded", expected_size)
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            if isinstance(exc, urllib.error.HTTPError) and exc.code == 416:
                if part_path.exists():
                    part_path.unlink()
            time.sleep(min(2**attempt, 16))

    raise RuntimeError(f"Failed downloading {rel_path} after {retries} attempts: {last_err}")


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    default_out = repo_root / "data" / "raw"

    parser = argparse.ArgumentParser(description="Download Polymarket dataset to data/raw/")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=default_out,
        help=f"Target directory (default: {default_out})",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=12,
        help="Concurrent download workers (default: 12)",
    )
    args = parser.parse_args()

    output_dir: Path = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    print(f"Discovering dataset files in {REPO_ID}...")
    files = discover_files()
    total_files = len(files)
    total_expected_bytes = sum(size for _, size in files)
    print(
        f"Discovered {total_files} files "
        f"({total_expected_bytes / (1024**3):.3f} GiB / {total_expected_bytes / 1e9:.3f} GB)."
    )

    downloaded = 0
    skipped = 0
    failures: list[tuple[str, str]] = []
    completed_bytes = 0

    start_ts = time.monotonic()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        future_map = {
            pool.submit(download_one, rel_path, size, output_dir): (rel_path, size)
            for rel_path, size in files
        }
        for idx, future in enumerate(as_completed(future_map), start=1):
            rel_path, size = future_map[future]
            try:
                _, status, actual_size = future.result()
                completed_bytes += actual_size
                if status == "skipped":
                    skipped += 1
                else:
                    downloaded += 1
            except Exception as exc:  # noqa: BLE001
                failures.append((rel_path, str(exc)))

            if idx % 100 == 0 or idx == total_files:
                elapsed = time.monotonic() - start_ts
                print(
                    f"[{idx}/{total_files}] downloaded={downloaded} skipped={skipped} "
                    f"failed={len(failures)} bytes={completed_bytes:,} ({elapsed:.1f}s)"
                )

    if failures:
        print("Download failures:", file=sys.stderr)
        for path, err in failures[:20]:
            print(f"  - {path}: {err}", file=sys.stderr)
        return 1

    print(
        f"Completed: {total_files} files verified in {output_dir} "
        f"(downloaded={downloaded}, skipped={skipped}, total_bytes={completed_bytes:,})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
