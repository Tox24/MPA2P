"""Build and update the 9-slide MPA2P presentation (`bd_presentation`) via gslides CLI."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CHARTS_DIR = PROJECT_ROOT / "results" / "charts"

# Midnight Executive Palette
DARK_BG = "#1E2761"
DARK_CARD = "#2A367D"
LIGHT_BG = "#F4F6FA"
WHITE = "#FFFFFF"
CYAN = "#00B4D8"
ICE_BLUE = "#CADCFC"
BORDER_SLATE = "#CBD5E1"


def build_batch_operations() -> list[dict[str, Any]]:
    """Construct the complete gslides batch JSON operations for all 9 slides."""
    ops: list[dict[str, Any]] = [
        # Clear default placeholders on initial slide `p`
        {"op": "delete-element", "element": "i0"},
        {"op": "delete-element", "element": "i1"},
        # ------------------------------------------------------------------
        # Slide 1: Title (Dark) [0:00-0:25]
        # ------------------------------------------------------------------
        {"op": "set-background", "slide": "p", "color": DARK_BG},
        {
            "op": "add-shape",
            "slide": "p",
            "shape_type": "RECTANGLE",
            "x": 260,
            "y": 78,
            "width": 200,
            "height": 5,
            "background_color": CYAN,
        },
        {
            "op": "add-textbox",
            "slide": "p",
            "text": "MPA2P",
            "x": 60,
            "y": 100,
            "width": 600,
            "height": 85,
            "font_size": 64,
            "bold": True,
            "color": WHITE,
            "font_family": "Roboto",
            "alignment": "center",
            "content_alignment": "MIDDLE",
        },
        {
            "op": "add-textbox",
            "slide": "p",
            "text": "Polymarket Prediction Accuracy",
            "x": 40,
            "y": 195,
            "width": 640,
            "height": 55,
            "font_size": 36,
            "bold": True,
            "color": CYAN,
            "font_family": "Roboto",
            "alignment": "center",
            "content_alignment": "MIDDLE",
        },
        {
            "op": "add-textbox",
            "slide": "p",
            "text": "Large-Scale Data Management\nIndividual Project",
            "x": 60,
            "y": 265,
            "width": 600,
            "height": 90,
            "font_size": 30,
            "color": ICE_BLUE,
            "font_family": "Roboto",
            "alignment": "center",
            "content_alignment": "MIDDLE",
            "line_spacing": 125,
        },
        {
            "op": "set-notes",
            "slide": "p",
            "text": (
                "[0:00-0:25] (25s) Welcome. My project is MPA2P: Market Prediction Accuracy Analysis "
                "on Polymarket Data. I built an Apache Spark and Apache Iceberg lakehouse on Garage S3 "
                "to measure how accurately Polymarket prices predict real-world outcomes across seven "
                "categories and evaluate single-node versus distributed Spark performance under equal "
                "total resources."
            ),
        },
        # ------------------------------------------------------------------
        # Slide 2: Problem & Volume — R1 (Light) [0:25-0:55]
        # ------------------------------------------------------------------
        {"op": "add-slide", "layout": "BLANK", "id": "SLIDE_2"},
        {"op": "set-background", "slide": "SLIDE_2", "color": LIGHT_BG},
        {
            "op": "add-textbox",
            "slide": "SLIDE_2",
            "text": "Problem & Volume (R1)",
            "x": 30,
            "y": 20,
            "width": 660,
            "height": 50,
            "font_size": 38,
            "bold": True,
            "color": DARK_BG,
            "font_family": "Roboto",
        },
        {
            "op": "add-shape",
            "slide": "SLIDE_2",
            "shape_type": "ROUND_RECTANGLE",
            "x": 30,
            "y": 95,
            "width": 270,
            "height": 275,
            "background_color": DARK_BG,
        },
        {
            "op": "add-textbox",
            "slide": "SLIDE_2",
            "text": "65.1M",
            "x": 40,
            "y": 125,
            "width": 250,
            "height": 95,
            "font_size": 64,
            "bold": True,
            "color": CYAN,
            "font_family": "Roboto",
            "alignment": "center",
            "content_alignment": "MIDDLE",
        },
        {
            "op": "add-textbox",
            "slide": "SLIDE_2",
            "text": "5-Minute\nPrice Bars",
            "x": 40,
            "y": 230,
            "width": 250,
            "height": 100,
            "font_size": 32,
            "bold": True,
            "color": WHITE,
            "font_family": "Roboto",
            "alignment": "center",
            "content_alignment": "MIDDLE",
            "line_spacing": 115,
        },
        {
            "op": "add-textbox",
            "slide": "SLIDE_2",
            "text": "• 2022–2026 history",
            "x": 325,
            "y": 95,
            "width": 365,
            "height": 78,
            "font_size": 30,
            "bold": True,
            "color": DARK_BG,
            "background_color": WHITE,
            "font_family": "Roboto",
            "content_alignment": "MIDDLE",
            "id": "S2_B1",
        },
        {"op": "style-shape", "element": "S2_B1", "outline_color": BORDER_SLATE, "outline_weight": 1.5},
        {
            "op": "add-textbox",
            "slide": "SLIDE_2",
            "text": "• 3 normalized tables",
            "x": 325,
            "y": 193,
            "width": 365,
            "height": 78,
            "font_size": 30,
            "bold": True,
            "color": DARK_BG,
            "background_color": WHITE,
            "font_family": "Roboto",
            "content_alignment": "MIDDLE",
            "id": "S2_B2",
        },
        {"op": "style-shape", "element": "S2_B2", "outline_color": BORDER_SLATE, "outline_weight": 1.5},
        {
            "op": "add-textbox",
            "slide": "SLIDE_2",
            "text": "• Volume drives joins",
            "x": 325,
            "y": 291,
            "width": 365,
            "height": 78,
            "font_size": 30,
            "bold": True,
            "color": DARK_BG,
            "background_color": WHITE,
            "font_family": "Roboto",
            "content_alignment": "MIDDLE",
            "id": "S2_B3",
        },
        {"op": "style-shape", "element": "S2_B3", "outline_color": BORDER_SLATE, "outline_weight": 1.5},
        {
            "op": "set-notes",
            "slide": "SLIDE_2",
            "text": (
                "[0:25-0:55] (30s) Our Big Data V is Volume. Using the Hugging Face polymarket-users "
                "dataset from 2022 to 2026, we analyze 65.07 million 5-minute OHLCV bars joined with "
                "1.46 million conditional tokens and 729 thousand markets. Keeping these as three "
                "normalized tables instead of one pre-joined table avoids duplicating metadata across "
                "65 million bars while driving large-scale Spark joins."
            ),
        },
        # ------------------------------------------------------------------
        # Slide 3: Lakehouse Architecture — R2 & R3 (Dark) [0:55-1:30]
        # ------------------------------------------------------------------
        {"op": "add-slide", "layout": "BLANK", "id": "SLIDE_3"},
        {"op": "set-background", "slide": "SLIDE_3", "color": DARK_BG},
        {
            "op": "add-textbox",
            "slide": "SLIDE_3",
            "text": "Lakehouse Architecture (R3)",
            "x": 30,
            "y": 20,
            "width": 660,
            "height": 50,
            "font_size": 38,
            "bold": True,
            "color": WHITE,
            "font_family": "Roboto",
            "alignment": "center",
        },
        {
            "op": "add-textbox",
            "slide": "SLIDE_3",
            "text": "Garage S3",
            "x": 30,
            "y": 95,
            "width": 206,
            "height": 68,
            "font_size": 30,
            "bold": True,
            "color": DARK_BG,
            "background_color": CYAN,
            "font_family": "Roboto",
            "alignment": "center",
            "content_alignment": "MIDDLE",
        },
        {
            "op": "add-textbox",
            "slide": "SLIDE_3",
            "text": "Parquet &\nMetadata\nObject Store",
            "x": 30,
            "y": 170,
            "width": 206,
            "height": 195,
            "font_size": 30,
            "color": WHITE,
            "background_color": DARK_CARD,
            "font_family": "Roboto",
            "alignment": "center",
            "content_alignment": "MIDDLE",
            "line_spacing": 120,
        },
        {
            "op": "add-textbox",
            "slide": "SLIDE_3",
            "text": "Iceberg REST",
            "x": 257,
            "y": 95,
            "width": 206,
            "height": 68,
            "font_size": 30,
            "bold": True,
            "color": DARK_BG,
            "background_color": CYAN,
            "font_family": "Roboto",
            "alignment": "center",
            "content_alignment": "MIDDLE",
        },
        {
            "op": "add-textbox",
            "slide": "SLIDE_3",
            "text": "Snapshots &\nPartition\nPruning",
            "x": 257,
            "y": 170,
            "width": 206,
            "height": 195,
            "font_size": 30,
            "color": WHITE,
            "background_color": DARK_CARD,
            "font_family": "Roboto",
            "alignment": "center",
            "content_alignment": "MIDDLE",
            "line_spacing": 120,
        },
        {
            "op": "add-textbox",
            "slide": "SLIDE_3",
            "text": "Apache Spark",
            "x": 484,
            "y": 95,
            "width": 206,
            "height": 68,
            "font_size": 30,
            "bold": True,
            "color": DARK_BG,
            "background_color": CYAN,
            "font_family": "Roboto",
            "alignment": "center",
            "content_alignment": "MIDDLE",
        },
        {
            "op": "add-textbox",
            "slide": "SLIDE_3",
            "text": "3-Table Joins\n& Gold\nAggregates",
            "x": 484,
            "y": 170,
            "width": 206,
            "height": 195,
            "font_size": 30,
            "color": WHITE,
            "background_color": DARK_CARD,
            "font_family": "Roboto",
            "alignment": "center",
            "content_alignment": "MIDDLE",
            "line_spacing": 120,
        },
        {
            "op": "set-notes",
            "slide": "SLIDE_3",
            "text": (
                "[0:55-1:30] (35s) For course module integration, MPA2P couples Large-Scale Analytical "
                "Data Management with Batch Processing. Garage S3 stores Parquet data and Iceberg "
                "metadata with zero JVM overhead. The official Apache Iceberg REST catalog tracks "
                "snapshots, hidden monthly partitions, and manifest statistics. Apache Spark 3.5.4 "
                "executes schema normalization, ACID merges, filtered joins, and two-level Gold aggregations."
            ),
        },
        # ------------------------------------------------------------------
        # Slide 4: 4-Stage Pipeline & ACID — Template D (Light) [1:30-2:05]
        # ------------------------------------------------------------------
        {"op": "add-slide", "layout": "BLANK", "id": "SLIDE_4"},
        {"op": "set-background", "slide": "SLIDE_4", "color": LIGHT_BG},
        {
            "op": "add-textbox",
            "slide": "SLIDE_4",
            "text": "4-Stage Pipeline & ACID",
            "x": 30,
            "y": 20,
            "width": 660,
            "height": 50,
            "font_size": 38,
            "bold": True,
            "color": DARK_BG,
            "font_family": "Roboto",
        },
        {
            "op": "add-textbox",
            "slide": "SLIDE_4",
            "text": "1. Ingest\n3 Tables",
            "x": 30,
            "y": 90,
            "width": 153,
            "height": 128,
            "font_size": 30,
            "bold": True,
            "color": WHITE,
            "background_color": DARK_BG,
            "font_family": "Roboto",
            "alignment": "center",
            "content_alignment": "MIDDLE",
            "id": "S4_1",
        },
        {
            "op": "add-textbox",
            "slide": "SLIDE_4",
            "text": "2. MERGE\n& Audit",
            "x": 199,
            "y": 90,
            "width": 153,
            "height": 128,
            "font_size": 30,
            "bold": True,
            "color": WHITE,
            "background_color": DARK_BG,
            "font_family": "Roboto",
            "alignment": "center",
            "content_alignment": "MIDDLE",
            "id": "S4_2",
        },
        {
            "op": "add-textbox",
            "slide": "SLIDE_4",
            "text": "3. Filter\n>=1h Join",
            "x": 368,
            "y": 90,
            "width": 153,
            "height": 128,
            "font_size": 30,
            "bold": True,
            "color": WHITE,
            "background_color": DARK_BG,
            "font_family": "Roboto",
            "alignment": "center",
            "content_alignment": "MIDDLE",
            "id": "S4_3",
        },
        {
            "op": "add-textbox",
            "slide": "SLIDE_4",
            "text": "4. Gold\nRankings",
            "x": 537,
            "y": 90,
            "width": 153,
            "height": 128,
            "font_size": 30,
            "bold": True,
            "color": WHITE,
            "background_color": DARK_BG,
            "font_family": "Roboto",
            "alignment": "center",
            "content_alignment": "MIDDLE",
            "id": "S4_4",
        },
        {
            "op": "add-shape",
            "slide": "SLIDE_4",
            "shape_type": "ROUND_RECTANGLE",
            "x": 30,
            "y": 244,
            "width": 660,
            "height": 130,
            "background_color": WHITE,
            "id": "S4_CALLOUT_BG",
        },
        {"op": "style-shape", "element": "S4_CALLOUT_BG", "outline_color": CYAN, "outline_weight": 2.5},
        {
            "op": "add-textbox",
            "slide": "SLIDE_4",
            "text": "0",
            "x": 45,
            "y": 254,
            "width": 110,
            "height": 110,
            "font_size": 64,
            "bold": True,
            "color": DARK_BG,
            "font_family": "Roboto",
            "alignment": "center",
            "content_alignment": "MIDDLE",
        },
        {
            "op": "add-textbox",
            "slide": "SLIDE_4",
            "text": "ohlcv_5m rewrites\n54.3K markets via MERGE INTO",
            "x": 165,
            "y": 254,
            "width": 505,
            "height": 110,
            "font_size": 30,
            "bold": True,
            "color": DARK_BG,
            "font_family": "Roboto",
            "content_alignment": "MIDDLE",
            "line_spacing": 120,
        },
        {
            "op": "set-notes",
            "slide": "SLIDE_4",
            "text": (
                "[1:30-2:05] (35s) Our pipeline runs in four stages. Stage 1 normalizes raw Parquet and "
                "masks a 30-day settlement holdout. Stage 2 applies ACID MERGE INTO on predictions and "
                "markets—settling 54.3 thousand markets in S2 with zero rewrites of the 65 million bar "
                "ohlcv_5m table—verified via VERSION AS OF time travel. Stage 3 filters out the final "
                "hour before close to avoid settlement bias, and Stage 4 computes market-weighted "
                "category rankings."
            ),
        },
        # ------------------------------------------------------------------
        # Slide 5: R5/R6 Benchmark Setup (Dark) [2:05-2:35]
        # ------------------------------------------------------------------
        {"op": "add-slide", "layout": "BLANK", "id": "SLIDE_5"},
        {"op": "set-background", "slide": "SLIDE_5", "color": DARK_BG},
        {
            "op": "add-textbox",
            "slide": "SLIDE_5",
            "text": "Benchmark Setup (R5/R6)",
            "x": 30,
            "y": 20,
            "width": 660,
            "height": 50,
            "font_size": 38,
            "bold": True,
            "color": WHITE,
            "font_family": "Roboto",
        },
        {
            "op": "add-textbox",
            "slide": "SLIDE_5",
            "text": "Single-Node\n1× (4 vCPU, 8 GB)\n6g Executor",
            "x": 30,
            "y": 90,
            "width": 320,
            "height": 168,
            "font_size": 30,
            "bold": True,
            "color": WHITE,
            "background_color": DARK_CARD,
            "font_family": "Roboto",
            "alignment": "center",
            "content_alignment": "MIDDLE",
            "line_spacing": 125,
            "id": "S5_LEFT",
        },
        {"op": "style-shape", "element": "S5_LEFT", "outline_color": CYAN, "outline_weight": 2.0},
        {
            "op": "add-textbox",
            "slide": "SLIDE_5",
            "text": "Distributed\n2× (2 vCPU, 4 GB)\n2560m Executors",
            "x": 370,
            "y": 90,
            "width": 320,
            "height": 168,
            "font_size": 30,
            "bold": True,
            "color": WHITE,
            "background_color": DARK_CARD,
            "font_family": "Roboto",
            "alignment": "center",
            "content_alignment": "MIDDLE",
            "line_spacing": 125,
            "id": "S5_RIGHT",
        },
        {"op": "style-shape", "element": "S5_RIGHT", "outline_color": CYAN, "outline_weight": 2.0},
        {
            "op": "add-textbox",
            "slide": "SLIDE_5",
            "text": "S1 (18.4M)  vs  S2 (65.1M)",
            "x": 30,
            "y": 280,
            "width": 660,
            "height": 90,
            "font_size": 34,
            "bold": True,
            "color": DARK_BG,
            "background_color": CYAN,
            "font_family": "Roboto",
            "alignment": "center",
            "content_alignment": "MIDDLE",
        },
        {
            "op": "set-notes",
            "slide": "SLIDE_5",
            "text": (
                "[2:05-2:35] (30s) All benchmarks run in resource-capped Docker containers with an equal "
                "total budget of 4 vCPUs and 8 gigabytes of RAM. The single-node baseline uses one 4-core "
                "worker with a 6-gigabyte executor, while the distributed cluster splits that budget "
                "across two 2-core workers with 2560 megabytes each. We evaluate both topologies at "
                "Scale S1 with 18.4 million bars and Scale S2 with all 65.1 million bars."
            ),
        },
        # ------------------------------------------------------------------
        # Slide 6: Runtime & Speedup Results (Light) [2:35-3:10]
        # ------------------------------------------------------------------
        {"op": "add-slide", "layout": "BLANK", "id": "SLIDE_6"},
        {"op": "set-background", "slide": "SLIDE_6", "color": LIGHT_BG},
        {
            "op": "add-textbox",
            "slide": "SLIDE_6",
            "text": "Runtime & Speedup",
            "x": 30,
            "y": 12,
            "width": 660,
            "height": 44,
            "font_size": 36,
            "bold": True,
            "color": DARK_BG,
            "font_family": "Roboto",
        },
        {
            "op": "add-textbox",
            "slide": "SLIDE_6",
            "text": "139s vs 152s\n(S1)",
            "x": 30,
            "y": 292,
            "width": 206,
            "height": 92,
            "font_size": 30,
            "bold": True,
            "color": WHITE,
            "background_color": DARK_BG,
            "font_family": "Roboto",
            "alignment": "center",
            "content_alignment": "MIDDLE",
        },
        {
            "op": "add-textbox",
            "slide": "SLIDE_6",
            "text": "318s vs 355s\n(S2)",
            "x": 257,
            "y": 292,
            "width": 206,
            "height": 92,
            "font_size": 30,
            "bold": True,
            "color": WHITE,
            "background_color": DARK_BG,
            "font_family": "Roboto",
            "alignment": "center",
            "content_alignment": "MIDDLE",
        },
        {
            "op": "add-textbox",
            "slide": "SLIDE_6",
            "text": "0.90x\nspeedup",
            "x": 484,
            "y": 292,
            "width": 206,
            "height": 92,
            "font_size": 30,
            "bold": True,
            "color": DARK_BG,
            "background_color": CYAN,
            "font_family": "Roboto",
            "alignment": "center",
            "content_alignment": "MIDDLE",
        },
        {
            "op": "set-notes",
            "slide": "SLIDE_6",
            "text": (
                "[2:35-3:10] (35s) Here are the end-to-end execution times across all four stages. "
                "Single-node finished S1 in 138.9 seconds and S2 in 317.7 seconds, peaking at 204.8 "
                "thousand bars per second. The two-worker distributed cluster took 151.6 seconds at S1 "
                "and 354.6 seconds at S2, yielding a 0.92x and 0.90x speedup. Crucially, both "
                "configurations produced bit-for-bit identical market counts and accuracy metrics."
            ),
        },
        # ------------------------------------------------------------------
        # Slide 7: Shuffle, Spill & Pruning — R2 Trade-offs (Dark) [3:10-3:45]
        # ------------------------------------------------------------------
        {"op": "add-slide", "layout": "BLANK", "id": "SLIDE_7"},
        {"op": "set-background", "slide": "SLIDE_7", "color": DARK_BG},
        {
            "op": "add-textbox",
            "slide": "SLIDE_7",
            "text": "Shuffle, Spill & Pruning (R2)",
            "x": 30,
            "y": 12,
            "width": 660,
            "height": 44,
            "font_size": 36,
            "bold": True,
            "color": WHITE,
            "font_family": "Roboto",
        },
        {
            "op": "add-textbox",
            "slide": "SLIDE_7",
            "text": "92.7% files\npruned",
            "x": 30,
            "y": 292,
            "width": 206,
            "height": 92,
            "font_size": 30,
            "bold": True,
            "color": DARK_BG,
            "background_color": CYAN,
            "font_family": "Roboto",
            "alignment": "center",
            "content_alignment": "MIDDLE",
        },
        {
            "op": "add-textbox",
            "slide": "SLIDE_7",
            "text": "6.7 GB\nshuffle",
            "x": 257,
            "y": 292,
            "width": 206,
            "height": 92,
            "font_size": 30,
            "bold": True,
            "color": WHITE,
            "background_color": DARK_CARD,
            "font_family": "Roboto",
            "alignment": "center",
            "content_alignment": "MIDDLE",
        },
        {
            "op": "add-textbox",
            "slide": "SLIDE_7",
            "text": "Host I/O\ncontention",
            "x": 484,
            "y": 292,
            "width": 206,
            "height": 92,
            "font_size": 30,
            "bold": True,
            "color": WHITE,
            "background_color": DARK_CARD,
            "font_family": "Roboto",
            "alignment": "center",
            "content_alignment": "MIDDLE",
        },
        {
            "op": "set-notes",
            "slide": "SLIDE_7",
            "text": (
                "[3:10-3:45] (35s) Spark History telemetry explains the 0.90x distributed ratio. "
                "On the right, Iceberg manifest pruning skipped 75% of files at S1 and 92.7% at S2—"
                "reading just 3 of 41 Parquet files for a 3-month Politics query. On the left, "
                "splitting 6 gigabytes into two 2560-megabyte heaps increased memory and disk spill "
                "during the 6.7-gigabyte S2 shuffle, while both workers contended for single-host "
                "Docker disk and network I/O."
            ),
        },
        # ------------------------------------------------------------------
        # Slide 8: Polymarket Accuracy Findings (Light) [3:45-4:20]
        # ------------------------------------------------------------------
        {"op": "add-slide", "layout": "BLANK", "id": "SLIDE_8"},
        {"op": "set-background", "slide": "SLIDE_8", "color": LIGHT_BG},
        {
            "op": "add-textbox",
            "slide": "SLIDE_8",
            "text": "Polymarket Accuracy (S2)",
            "x": 30,
            "y": 12,
            "width": 660,
            "height": 44,
            "font_size": 36,
            "bold": True,
            "color": DARK_BG,
            "font_family": "Roboto",
        },
        {
            "op": "add-textbox",
            "slide": "SLIDE_8",
            "text": "#1 Weather\n86.4%",
            "x": 30,
            "y": 292,
            "width": 206,
            "height": 92,
            "font_size": 30,
            "bold": True,
            "color": DARK_BG,
            "background_color": CYAN,
            "font_family": "Roboto",
            "alignment": "center",
            "content_alignment": "MIDDLE",
        },
        {
            "op": "add-textbox",
            "slide": "SLIDE_8",
            "text": "#7 Crypto\n64.7%",
            "x": 257,
            "y": 292,
            "width": 206,
            "height": 92,
            "font_size": 30,
            "bold": True,
            "color": WHITE,
            "background_color": DARK_BG,
            "font_family": "Roboto",
            "alignment": "center",
            "content_alignment": "MIDDLE",
        },
        {
            "op": "add-textbox",
            "slide": "SLIDE_8",
            "text": "395K\nmarkets",
            "x": 484,
            "y": 292,
            "width": 206,
            "height": 92,
            "font_size": 30,
            "bold": True,
            "color": WHITE,
            "background_color": DARK_BG,
            "font_family": "Roboto",
            "alignment": "center",
            "content_alignment": "MIDDLE",
        },
        {
            "op": "set-notes",
            "slide": "SLIDE_8",
            "text": (
                "[3:45-4:20] (35s) Across 394,934 resolved winning markets and 21.4 million bars at "
                "least one hour before close, Weather ranks #1 at 86.4% mean winning price, followed "
                "closely by Tech at 83.9% and Culture at 83.7%. Politics and Finance sit near 78 to "
                "79%, while high-frequency short-horizon Sports and Crypto markets rank lowest at "
                "71.7% and 64.7%. Volume-weighted VWAP beats simple average price in every category."
            ),
        },
        # ------------------------------------------------------------------
        # Slide 9: AI Tool Disclosure — R8 (Dark) [4:20-4:40]
        # ------------------------------------------------------------------
        {"op": "add-slide", "layout": "BLANK", "id": "SLIDE_9"},
        {"op": "set-background", "slide": "SLIDE_9", "color": DARK_BG},
        {
            "op": "add-textbox",
            "slide": "SLIDE_9",
            "text": "AI Tool Disclosure (R8)",
            "x": 30,
            "y": 20,
            "width": 660,
            "height": 50,
            "font_size": 38,
            "bold": True,
            "color": WHITE,
            "font_family": "Roboto",
            "alignment": "center",
        },
        {
            "op": "add-textbox",
            "slide": "SLIDE_9",
            "text": "Google Antigravity / Gemini\nArchitecture, code, runs & slides",
            "x": 40,
            "y": 95,
            "width": 640,
            "height": 135,
            "font_size": 32,
            "bold": True,
            "color": WHITE,
            "background_color": DARK_CARD,
            "font_family": "Roboto",
            "alignment": "center",
            "content_alignment": "MIDDLE",
            "line_spacing": 125,
            "id": "S9_TOP",
        },
        {"op": "style-shape", "element": "S9_TOP", "outline_color": CYAN, "outline_weight": 2.0},
        {
            "op": "add-textbox",
            "slide": "SLIDE_9",
            "text": "Student verified all code,\nruns & results",
            "x": 40,
            "y": 252,
            "width": 640,
            "height": 120,
            "font_size": 32,
            "bold": True,
            "color": DARK_BG,
            "background_color": CYAN,
            "font_family": "Roboto",
            "alignment": "center",
            "content_alignment": "MIDDLE",
            "line_spacing": 125,
        },
        {
            "op": "set-notes",
            "slide": "SLIDE_9",
            "text": (
                "[4:20-4:40] (20s) In accordance with R8, Google Antigravity powered by Gemini assisted "
                "with architectural trade-off discussions, Docker and PySpark pipeline scaffolding, "
                "documentation, and slide creation. The student personally reviewed, executed, and "
                "verified all code, benchmark runs, validation tests, and conclusions. Thank you—I am "
                "ready for your questions."
            ),
        },
    ]
    return ops


def _run(cmd: list[str]) -> str:
    resolved = shutil.which(cmd[0]) or cmd[0]
    res = subprocess.run([resolved, *cmd[1:]], check=True, text=True, capture_output=True)
    return res.stdout


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply batch JSON and charts to Google Slides.")
    parser.add_argument("--presentation-id", required=True, help="Target Google Slides ID")
    parser.add_argument(
        "--batch-out",
        default=None,
        help="Optional path to write the generated batch JSON file",
    )
    parser.add_argument(
        "--preview-dir",
        default=None,
        help="Optional directory to export all 9 slide PNG thumbnails",
    )
    args = parser.parse_args()

    ops = build_batch_operations()
    batch_path = (
        Path(args.batch_out)
        if args.batch_out
        else Path.cwd() / "slides_batch.json"
    )
    batch_path.parent.mkdir(parents=True, exist_ok=True)
    batch_path.write_text(json.dumps(ops, indent=2) + "\n", encoding="utf-8")

    batch_out = _run(
        ["gslides", "mutate", "batch", args.presentation_id, "-f", str(batch_path), "--json"]
    )
    batch_info = json.loads(batch_out)
    resolved = batch_info.get("resolved_ids", {})

    slide_ids = [
        "p",
        resolved["SLIDE_2"],
        resolved["SLIDE_3"],
        resolved["SLIDE_4"],
        resolved["SLIDE_5"],
        resolved["SLIDE_6"],
        resolved["SLIDE_7"],
        resolved["SLIDE_8"],
        resolved["SLIDE_9"],
    ]

    chart_placements = [
        (resolved["SLIDE_6"], CHARTS_DIR / "benchmark_runtime_speedup.png"),
        (resolved["SLIDE_7"], CHARTS_DIR / "shuffle_and_pruning.png"),
        (resolved["SLIDE_8"], CHARTS_DIR / "category_accuracy.png"),
    ]
    for slide_id, chart_path in chart_placements:
        _run(
            [
                "gslides",
                "mutate",
                "insert-image-from-file",
                args.presentation_id,
                "--slide",
                slide_id,
                "--file",
                str(chart_path),
                "--x",
                "120",
                "--y",
                "68",
                "--width",
                "480",
                "--height",
                "216",
            ]
        )

    if args.preview_dir:
        preview_dir = Path(args.preview_dir)
        preview_dir.mkdir(parents=True, exist_ok=True)
        for idx, sid in enumerate(slide_ids, start=1):
            out_png = preview_dir / f"slide_{idx:02d}_{sid}.png"
            _run(
                [
                    "gslides",
                    "readonly",
                    "export-thumbnail",
                    args.presentation_id,
                    str(out_png),
                    "--slide",
                    sid,
                ]
            )

    print(json.dumps({"presentation_id": args.presentation_id, "slide_ids": slide_ids}, indent=2))


if __name__ == "__main__":
    main()
