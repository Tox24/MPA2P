"""Generate high-DPI presentation charts from MPA2P benchmark and Gold accuracy results."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parents[1]

# Midnight Executive palette
NAVY = "#1E2761"
CYAN = "#00B4D8"
AMBER = "#F4A261"
TEAL = "#2A9D8F"
SLATE = "#4A5568"
LIGHT_BG = "#F8FAFC"


def _configure_style() -> None:
    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": ["DejaVu Sans", "Arial", "Helvetica"],
            "font.size": 16,
            "axes.titlesize": 18,
            "axes.titleweight": "bold",
            "axes.labelsize": 16,
            "axes.labelweight": "bold",
            "xtick.labelsize": 16,
            "ytick.labelsize": 16,
            "legend.fontsize": 15,
            "figure.titlesize": 20,
            "figure.titleweight": "bold",
            "axes.edgecolor": "#CBD5E1",
            "axes.linewidth": 1.2,
            "figure.facecolor": "white",
            "axes.facecolor": LIGHT_BG,
        }
    )


def _despine(ax: plt.Axes) -> None:
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(axis="y", linestyle="--", alpha=0.45, color="#94A3B8")
    ax.set_axisbelow(True)


def _load_runs(summary_path: Path) -> list[dict[str, Any]]:
    payload = json.loads(summary_path.read_text(encoding="utf-8"))
    runs = payload.get("runs", [])
    order = {"single_S1": 0, "distributed_S1": 1, "single_S2": 2, "distributed_S2": 3}
    return sorted(runs, key=lambda r: order.get(r["run_id"], 99))


def _load_category_csv(csv_path: Path) -> list[dict[str, Any]]:
    with csv_path.open("r", newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def plot_runtime_and_speedup(runs: list[dict[str, Any]], out_path: Path) -> None:
    """Chart 1: Stage-by-stage wall-clock runtime and throughput/speedup."""
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 7.2), constrained_layout=True)

    labels = [r["run_id"].replace("_", "\n") for r in runs]
    x = list(range(len(runs)))
    stage_specs = [
        ("stage1_sec", "Stage 1: Ingest", NAVY),
        ("stage2_sec", "Stage 2: MERGE & TT", TEAL),
        ("stage3_sec", "Stage 3: Join & L1", CYAN),
        ("stage4_sec", "Stage 4: Gold Agg", AMBER),
    ]

    bottoms = [0.0] * len(runs)
    for key, label, color in stage_specs:
        vals = [float(r.get(key) or 0.0) for r in runs]
        ax1.bar(x, vals, bottom=bottoms, width=0.58, label=label, color=color, edgecolor="white")
        bottoms = [b + v for b, v in zip(bottoms, vals)]

    max_total = max(bottoms) if bottoms else 1.0
    for idx, total in enumerate(bottoms):
        ax1.text(
            idx,
            total + max_total * 0.02,
            f"{total:.1f}s",
            ha="center",
            va="bottom",
            fontsize=16,
            fontweight="bold",
            color=NAVY,
        )

    ax1.set_xticks(x)
    ax1.set_xticklabels(labels)
    ax1.set_ylabel("Wall-Clock Time (seconds)")
    ax1.set_ylim(0, max_total * 1.18)
    ax1.set_title("Pipeline Execution Time by Stage")
    ax1.legend(loc="upper left", frameon=True, facecolor="white", edgecolor="#E2E8F0")
    _despine(ax1)

    throughputs = [float(r.get("throughput_bars_per_sec") or 0.0) / 1000.0 for r in runs]
    bar_colors = [NAVY if r["mode"] == "single" else CYAN for r in runs]
    bars = ax2.bar(x, throughputs, width=0.58, color=bar_colors, edgecolor="white")
    max_tp = max(throughputs) if throughputs else 1.0

    for idx, (bar, run) in enumerate(zip(bars, runs)):
        val = throughputs[idx]
        speedup = run.get("speedup_vs_single")
        if run["mode"] == "distributed" and speedup is not None:
            text = f"{val:.1f}k/s\n({speedup:.2f}x)"
        else:
            text = f"{val:.1f}k/s\n(1.00x)"
        ax2.text(
            bar.get_x() + bar.get_width() / 2.0,
            val + max_tp * 0.025,
            text,
            ha="center",
            va="bottom",
            fontsize=15,
            fontweight="bold",
            color=NAVY,
        )

    ax2.set_xticks(x)
    ax2.set_xticklabels(labels)
    ax2.set_ylabel("Throughput (k bars / second)")
    ax2.set_ylim(0, max_tp * 1.30)
    ax2.set_title("Throughput & Speedup (4 vCPU, 8 GB Total)")
    ax2.legend(
        handles=[
            Patch(facecolor=NAVY, label="Single-Node (1x4c, 8GB)"),
            Patch(facecolor=CYAN, label="Distributed (2x2c, 4GB)"),
        ],
        loc="upper left",
        frameon=True,
        facecolor="white",
        edgecolor="#E2E8F0",
    )
    _despine(ax2)

    fig.suptitle("MPA2P Benchmark: Single-Node vs. Distributed Lakehouse")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300)
    plt.close(fig)


def plot_shuffle_and_pruning(runs: list[dict[str, Any]], out_path: Path) -> None:
    """Chart 2: Spark shuffle/spill telemetry and Iceberg file pruning."""
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 7.2), constrained_layout=True)

    labels = [r["run_id"].replace("_", "\n") for r in runs]
    x = list(range(len(runs)))
    width = 0.26

    shuffle_read = [float(r.get("spark_totals", {}).get("shuffle_read_mb") or 0.0) for r in runs]
    shuffle_write = [float(r.get("spark_totals", {}).get("shuffle_write_mb") or 0.0) for r in runs]
    disk_spill = [float(r.get("spark_totals", {}).get("disk_spilled_mb") or 0.0) for r in runs]

    ax1.bar([i - width for i in x], shuffle_read, width=width, label="Shuffle Read", color=NAVY)
    ax1.bar(x, shuffle_write, width=width, label="Shuffle Write", color=CYAN)
    ax1.bar([i + width for i in x], disk_spill, width=width, label="Disk Spill", color=AMBER)

    max_mb = max(shuffle_read + shuffle_write + disk_spill + [1.0])
    for i in x:
        peak = max(shuffle_read[i], shuffle_write[i], disk_spill[i])
        ax1.text(
            i,
            peak + max_mb * 0.025,
            f"R:{shuffle_read[i]:.0f}\nW:{shuffle_write[i]:.0f}",
            ha="center",
            va="bottom",
            fontsize=14,
            fontweight="bold",
            color=NAVY,
        )

    ax1.set_xticks(x)
    ax1.set_xticklabels(labels)
    ax1.set_ylabel("Volume (MB)")
    ax1.set_ylim(0, max_mb * 1.24)
    ax1.set_title("Spark Shuffle & Disk Spill Telemetry")
    ax1.legend(loc="upper left", frameon=True, facecolor="white", edgecolor="#E2E8F0")
    _despine(ax1)

    # Deduplicate pruning audit per scale (S1, S2) using distributed or first available run
    scale_pruning: dict[str, dict[str, Any]] = {}
    for r in runs:
        sc = r["scale"]
        if sc not in scale_pruning and r.get("pruning_stats"):
            scale_pruning[sc] = r["pruning_stats"]

    scales = sorted(scale_pruning.keys())
    sx = list(range(len(scales)))
    scanned = [int(scale_pruning[s].get("targeted_scanned_files") or 0) for s in scales]
    pruned = [int(scale_pruning[s].get("targeted_pruned_files") or 0) for s in scales]
    totals = [int(scale_pruning[s].get("total_files") or 0) for s in scales]
    pcts = [float(scale_pruning[s].get("pruned_pct") or 0.0) for s in scales]

    ax2.bar(sx, scanned, width=0.5, label="Scanned Files (3-Mo Politics)", color=NAVY)
    ax2.bar(sx, pruned, bottom=scanned, width=0.5, label="Pruned by Iceberg", color=TEAL)

    max_files = max(totals + [1])
    for idx, (tot, pct, sc_n) in enumerate(zip(totals, pcts, scanned)):
        ax2.text(
            idx,
            tot + max_files * 0.025,
            f"{pct:.1f}% pruned\n({sc_n}/{tot} read)",
            ha="center",
            va="bottom",
            fontsize=15,
            fontweight="bold",
            color=NAVY,
        )

    ax2.set_xticks(sx)
    ax2.set_xticklabels([f"Scale {s}" for s in scales])
    ax2.set_ylabel("Parquet Data Files in ohlcv_5m")
    ax2.set_ylim(0, max_files * 1.25)
    ax2.set_title("Iceberg Manifest & Partition Pruning")
    ax2.legend(loc="upper left", frameon=True, facecolor="white", edgecolor="#E2E8F0")
    _despine(ax2)

    fig.suptitle("Data Movement & Iceberg Pruning Efficiency")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300)
    plt.close(fig)


def plot_category_accuracy(rows: list[dict[str, Any]], out_path: Path) -> None:
    """Chart 3: Overall category accuracy ranking and horizon convergence."""
    all_rows = [r for r in rows if r["horizon_bucket"] == "ALL"]
    all_rows.sort(key=lambda r: float(r["accuracy_rate_pct"]))

    categories_asc = [r["category"] for r in all_rows]
    acc_pcts = [float(r["accuracy_rate_pct"]) for r in all_rows]
    n_markets = [int(r["n_markets"]) for r in all_rows]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 7.2), constrained_layout=True)

    y = list(range(len(categories_asc)))
    colors = [CYAN if i == len(y) - 1 else NAVY for i in y]
    bars = ax1.barh(y, acc_pcts, height=0.62, color=colors, edgecolor="white")
    for bar, pct, nm in zip(bars, acc_pcts, n_markets):
        ax1.text(
            pct + 0.8,
            bar.get_y() + bar.get_height() / 2.0,
            f"{pct:.1f}% (n={nm:,})",
            va="center",
            ha="left",
            fontsize=15,
            fontweight="bold",
            color=NAVY,
        )

    ax1.set_yticks(y)
    ax1.set_yticklabels(categories_asc)
    ax1.set_xlabel("Mean Winning Outcome Accuracy (%)")
    ax1.set_xlim(0, min(115, max(acc_pcts + [80]) * 1.28))
    ax1.set_title("Overall Category Accuracy (>=1h Before Close)")
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)
    ax1.grid(axis="x", linestyle="--", alpha=0.45, color="#94A3B8")
    ax1.set_axisbelow(True)

    # Right panel: Accuracy across time horizons (>7d, 1d-7d, 1h-24h) in same top-to-bottom order
    lookup = {(r["category"], r["horizon_bucket"]): float(r["accuracy_rate_pct"]) for r in rows}
    cy = list(range(len(categories_asc)))
    h = 0.25
    horizons = [
        (">7d", ">7 days", AMBER),
        ("1d-7d", "1d - 7d", TEAL),
        ("1h-24h", "1h - 24h", NAVY),
    ]
    for offset, (hb, label, color) in zip((-h, 0.0, h), horizons):
        vals = [lookup.get((cat, hb), 0.0) for cat in categories_asc]
        ax2.barh([pos + offset for pos in cy], vals, height=h, label=label, color=color)

    ax2.set_yticks(cy)
    ax2.set_yticklabels(categories_asc)
    ax2.set_xlabel("Mean Winning Outcome Accuracy (%)")
    ax2.set_xlim(0, 105)
    ax2.set_title("Accuracy Convergence Across Horizons", pad=46)
    ax2.legend(
        loc="lower center",
        bbox_to_anchor=(0.5, 1.01),
        ncol=3,
        frameon=True,
        facecolor="white",
        edgecolor="#E2E8F0",
    )
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax2.grid(axis="x", linestyle="--", alpha=0.45, color="#94A3B8")
    ax2.set_axisbelow(True)

    fig.suptitle("Polymarket Winning-Outcome Prediction Accuracy by Category")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300)
    plt.close(fig)


def _resolve_default_category_csv(results_dir: Path) -> Path:
    for candidate_run in ("distributed_S2", "single_S2", "distributed_S1", "single_S1"):
        candidate = results_dir / candidate_run / "category_accuracy.csv"
        if candidate.exists():
            return candidate
    raise FileNotFoundError(
        f"No category_accuracy.csv found under {results_dir} for any run ID."
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate MPA2P presentation charts.")
    parser.add_argument(
        "--results-dir",
        default=str(PROJECT_ROOT / "results"),
        help="Root results directory.",
    )
    parser.add_argument(
        "--benchmark-json",
        default=None,
        help="Path to benchmark_summary.json (default: <results-dir>/benchmark_summary.json).",
    )
    parser.add_argument(
        "--category-csv",
        default=None,
        help="Path to category_accuracy.csv (default: auto-select distributed_S2 or available).",
    )
    parser.add_argument(
        "--out-dir",
        default=None,
        help="Output directory for PNG charts (default: <results-dir>/charts).",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    _configure_style()
    results_dir = Path(args.results_dir)
    out_dir = Path(args.out_dir) if args.out_dir else results_dir / "charts"
    benchmark_json = (
        Path(args.benchmark_json)
        if args.benchmark_json
        else results_dir / "benchmark_summary.json"
    )
    category_csv = (
        Path(args.category_csv)
        if args.category_csv
        else _resolve_default_category_csv(results_dir)
    )

    runs = _load_runs(benchmark_json)
    cat_rows = _load_category_csv(category_csv)

    chart1 = out_dir / "benchmark_runtime_speedup.png"
    chart2 = out_dir / "shuffle_and_pruning.png"
    chart3 = out_dir / "category_accuracy.png"

    plot_runtime_and_speedup(runs, chart1)
    plot_shuffle_and_pruning(runs, chart2)
    plot_category_accuracy(cat_rows, chart3)

    print(f"Generated charts:\n- {chart1}\n- {chart2}\n- {chart3}")


if __name__ == "__main__":
    main()
