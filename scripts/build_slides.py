"""Build the 10-slide Guy Kawasaki MPA2P PowerPoint presentation (.pptx).

Slide structure (0-indexed: Slide 0 .. Slide 9 = 10 slides total):
- Slide 0: Title (Torresi Flavio - 2044116, Sapienza institutional cover)
- Slide 1: The Problem (clearly defined question, scale, and 3 core challenges)
- Slide 2: The Proposed Solution (3-part solution mapped directly to the problem)
- Slide 3: System Architecture (Garage S3 -> Iceberg REST -> Spark SQL)
- Slide 4: The 4-Stage Spark Pipeline (stages + two-level Gold data flow)
- Slide 5: Why Apache Iceberg? (ACID MERGE, Time Travel Pre/Post, Partition Pruning)
- Slide 6: Two Evaluation Scenarios: S1 & S2 (clear 4-run comparison, no "2x2" jargon)
- Slide 7: Results — System Performance (runtime, throughput, speedup & trade-offs)
- Slide 8: Results — Polymarket Accuracy (7 ranked categories & domain insights)
- Slide 9: AI Disclosure (collaborative 3-phase disclosure, R8-compliant)

Design rules:
- Sapienza Università di Roma muted institutional palette (#822433, #C8A368, #FAF9F9, #232323)
- Strict Guy Kawasaki 10/20/30 compliance (10 slides, ~12-min speech <= 20 min, >= 30 pt font)
- No upper-right slide counters and no (R*) requirement tags on slides
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Sequence

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.slide import Slide
from pptx.util import Pt

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = PROJECT_ROOT / "MPA2P_Presentation.pptx"

# 16:9 Widescreen canvas: 13.333 in x 7.5 in = 960 pt x 540 pt
SLIDE_W_PT = 960
SLIDE_H_PT = 540
FONT_NAME = "Calibri"
MIN_FONT_PT = 30

# Sapienza Università di Roma Institutional Palette (Muted & Academic)
SAPIENZA_RED = RGBColor(0x82, 0x24, 0x33)       # Official Rosso Sapienza (Pantone 202 EC)
SAPIENZA_DARK = RGBColor(0x5E, 0x18, 0x24)      # Deep burgundy card surface
SAPIENZA_CARD = RGBColor(0x6C, 0x1D, 0x2B)      # Elevated burgundy card on Rosso Sapienza bg
SAPIENZA_ROSE = RGBColor(0x9C, 0x3C, 0x4C)      # Muted dusty burgundy
SAPIENZA_GOLD = RGBColor(0xC8, 0xA3, 0x68)      # Official Oro Pallido Sapienza (Pantone 871 EC)
SAPIENZA_GOLD_DARK = RGBColor(0x9A, 0x77, 0x3E) # Deep muted antique gold (high contrast on light)
SAPIENZA_GOLD_SOFT = RGBColor(0xE8, 0xD5, 0xB5) # Soft pale gold text on Rosso Sapienza bg

LIGHT_BG = RGBColor(0xFA, 0xF9, 0xF9)           # Soft institutional alabaster
SURFACE_TINT = RGBColor(0xF3, 0xEE, 0xEF)       # Subtle warm rose-gray card tint
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
OFF_WHITE = RGBColor(0xF5, 0xEB, 0xED)          # Soft off-white secondary text on burgundy

CHARCOAL = RGBColor(0x23, 0x23, 0x23)           # Institutional primary text on light
CHARCOAL_MID = RGBColor(0x4A, 0x4A, 0x4A)       # Muted slate-charcoal
MUTED_GRAY = RGBColor(0x66, 0x61, 0x62)         # Soft warm gray
TRACK_LIGHT = RGBColor(0xE8, 0xE1, 0xE2)        # Soft bar track on light slides
BORDER_LIGHT = RGBColor(0xD8, 0xCE, 0xD0)       # Hairline neutral card border


LineSpec = tuple[str, int, bool, RGBColor]


def _set_bg(slide: Slide, color: RGBColor) -> None:
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = color


def _set_notes(slide: Slide, text: str) -> None:
    notes_tf = slide.notes_slide.notes_text_frame
    notes_tf.clear()
    notes_tf.paragraphs[0].text = text


def _apply_lines(
    tf,
    lines: Sequence[LineSpec],
    align: PP_ALIGN = PP_ALIGN.LEFT,
    anchor: MSO_ANCHOR = MSO_ANCHOR.MIDDLE,
    pad_lr: float = 12.0,
    pad_tb: float = 6.0,
    space_after_pt: float = 4.0,
    word_wrap: bool = True,
) -> None:
    tf.clear()
    tf.word_wrap = word_wrap
    tf.vertical_anchor = anchor
    tf.margin_left = Pt(pad_lr)
    tf.margin_right = Pt(pad_lr)
    tf.margin_top = Pt(pad_tb)
    tf.margin_bottom = Pt(pad_tb)

    for idx, (text, size_pt, bold, color) in enumerate(lines):
        if size_pt < MIN_FONT_PT:
            raise ValueError(f"Font size {size_pt}pt violates Guy Kawasaki 30pt minimum: {text!r}")
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_before = Pt(0)
        p.space_after = Pt(space_after_pt if idx < len(lines) - 1 else 0)
        p.line_spacing = 1.12
        run = p.add_run()
        run.text = text
        run.font.name = FONT_NAME
        run.font.size = Pt(size_pt)
        run.font.bold = bold
        run.font.color.rgb = color


def _add_box(
    slide: Slide,
    x: float,
    y: float,
    w: float,
    h: float,
    fill_color: RGBColor | None = None,
    border_color: RGBColor | None = None,
    border_pt: float = 1.5,
    rounded: bool = True,
    lines: Sequence[LineSpec] | None = None,
    align: PP_ALIGN = PP_ALIGN.LEFT,
    anchor: MSO_ANCHOR = MSO_ANCHOR.MIDDLE,
    pad_lr: float = 12.0,
    pad_tb: float = 6.0,
    space_after_pt: float = 4.0,
    shape_type: MSO_SHAPE | None = None,
    word_wrap: bool = True,
):
    kind = shape_type or (MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE)
    shape = slide.shapes.add_shape(kind, Pt(x), Pt(y), Pt(w), Pt(h))
    shape.shadow.inherit = False

    if kind == MSO_SHAPE.ROUNDED_RECTANGLE and len(shape.adjustments) > 0:
        shape.adjustments[0] = 0.05

    if fill_color is None:
        shape.fill.background()
    else:
        shape.fill.solid()
        shape.fill.fore_color.rgb = fill_color

    if border_color is None:
        shape.line.fill.background()
    else:
        shape.line.color.rgb = border_color
        shape.line.width = Pt(border_pt)

    if lines:
        _apply_lines(
            shape.text_frame,
            lines=lines,
            align=align,
            anchor=anchor,
            pad_lr=pad_lr,
            pad_tb=pad_tb,
            space_after_pt=space_after_pt,
            word_wrap=word_wrap,
        )
    return shape


def _add_text(
    slide: Slide,
    x: float,
    y: float,
    w: float,
    h: float,
    lines: Sequence[LineSpec],
    align: PP_ALIGN = PP_ALIGN.LEFT,
    anchor: MSO_ANCHOR = MSO_ANCHOR.MIDDLE,
    pad_lr: float = 4.0,
    pad_tb: float = 2.0,
    space_after_pt: float = 4.0,
    word_wrap: bool = True,
):
    tb = slide.shapes.add_textbox(Pt(x), Pt(y), Pt(w), Pt(h))
    _apply_lines(
        tb.text_frame,
        lines=lines,
        align=align,
        anchor=anchor,
        pad_lr=pad_lr,
        pad_tb=pad_tb,
        space_after_pt=space_after_pt,
        word_wrap=word_wrap,
    )
    return tb


def _add_sapienza_header(slide: Slide, title: str, dark: bool = False) -> None:
    """Apply Sapienza institutional header bar and muted gold rule (no slide counter)."""
    if dark:
        _add_box(slide, 0, 0, SLIDE_W_PT, 6, fill_color=SAPIENZA_GOLD, rounded=False)
        title_color = WHITE
        rule_color = SAPIENZA_GOLD
    else:
        _add_box(slide, 0, 0, SLIDE_W_PT, 8, fill_color=SAPIENZA_RED, rounded=False)
        title_color = SAPIENZA_RED
        rule_color = SAPIENZA_GOLD

    _add_text(
        slide,
        x=36,
        y=16,
        w=888,
        h=50,
        lines=[(title, 38, True, title_color)],
        align=PP_ALIGN.LEFT,
        anchor=MSO_ANCHOR.MIDDLE,
    )
    _add_box(slide, 36, 72, 888, 2.5, fill_color=rule_color, rounded=False)


# ---------------------------------------------------------------------------
# Slide 0: Cover (Kept exact per user confirmation)
# ---------------------------------------------------------------------------
def build_slide_0_title(slide: Slide) -> None:
    _set_bg(slide, SAPIENZA_RED)
    _add_box(slide, 0, 0, SLIDE_W_PT, 6, fill_color=SAPIENZA_GOLD, rounded=False)
    _add_box(slide, 0, SLIDE_H_PT - 6, SLIDE_W_PT, 6, fill_color=SAPIENZA_GOLD, rounded=False)

    _add_text(
        slide,
        x=60,
        y=46,
        w=840,
        h=46,
        lines=[("Torresi Flavio - 2044116", 30, True, SAPIENZA_GOLD_SOFT)],
        align=PP_ALIGN.CENTER,
    )
    _add_box(slide, 360, 104, 240, 3, fill_color=SAPIENZA_GOLD, rounded=False)

    _add_text(
        slide,
        x=60,
        y=128,
        w=840,
        h=92,
        lines=[("MPA2P", 66, True, WHITE)],
        align=PP_ALIGN.CENTER,
    )
    _add_text(
        slide,
        x=50,
        y=226,
        w=860,
        h=56,
        lines=[("Polymarket Prediction Accuracy Lakehouse", 36, True, SAPIENZA_GOLD_SOFT)],
        align=PP_ALIGN.CENTER,
    )
    _add_box(
        slide,
        x=110,
        y=308,
        w=740,
        h=68,
        fill_color=SAPIENZA_DARK,
        border_color=SAPIENZA_GOLD,
        border_pt=1.75,
        lines=[("Apache Spark  •  Apache Iceberg  •  Garage S3", 30, True, WHITE)],
        align=PP_ALIGN.CENTER,
    )
    _add_text(
        slide,
        x=60,
        y=402,
        w=840,
        h=48,
        lines=[("Large-Scale Data Management  •  A.Y. 2026–2027", 30, False, OFF_WHITE)],
        align=PP_ALIGN.CENTER,
    )
    _add_text(
        slide,
        x=60,
        y=456,
        w=840,
        h=46,
        lines=[("Individual Project  •  Templates D & A", 30, False, SAPIENZA_GOLD_SOFT)],
        align=PP_ALIGN.CENTER,
    )
    _set_notes(
        slide,
        "[0:00–0:45] (45s)\n"
        "Good morning, everyone. I am Flavio Torresi, student ID 2044116, and today I am presenting "
        "MPA2P: Market Prediction Accuracy Analysis on Polymarket Data.\n"
        "This is an individual project for Large-Scale Data Management combining two course modules: "
        "Large-Scale Analytical Data Management (Template D) and Large-Scale Batch Processing "
        "(Template A).\n"
        "Using Apache Spark, Apache Iceberg, and Garage S3 inside Docker, I built an experimental "
        "lakehouse to evaluate both how accurately Polymarket prices predict real-world outcomes and "
        "how distributed execution behaves against a single-node baseline under equal resources.",
    )


# ---------------------------------------------------------------------------
# Slide 1: The Problem (Volume, Update, Pruning)
# ---------------------------------------------------------------------------
def build_slide_1_problem(slide: Slide) -> None:
    _set_bg(slide, LIGHT_BG)
    _add_sapienza_header(slide, "The Problem")

    _add_box(
        slide,
        x=36,
        y=90,
        w=888,
        h=108,
        fill_color=SAPIENZA_RED,
        border_color=SAPIENZA_GOLD,
        border_pt=1.75,
        lines=[
            ("Core Question", 30, True, SAPIENZA_GOLD_SOFT),
            ("How accurately do Polymarket prices predict winners?", 30, True, WHITE),
        ],
        align=PP_ALIGN.CENTER,
        space_after_pt=4,
    )

    obstacles = [
        (
            36,
            SAPIENZA_RED,
            "Volume",
            "65.1M bars +",
            "1.46M tokens",
            "& 729K mkts",
        ),
        (
            340,
            SAPIENZA_DARK,
            "Update",
            "Late winners",
            "would rewrite",
            "65.1M bars",
        ),
        (
            644,
            SAPIENZA_GOLD_DARK,
            "Pruning",
            "Scoped queries",
            "risk scanning",
            "all 41 months",
        ),
    ]
    for ox, col, title_lbl, l1, l2, l3 in obstacles:
        _add_box(
            slide,
            x=ox,
            y=218,
            w=280,
            h=294,
            fill_color=WHITE,
            border_color=BORDER_LIGHT,
            border_pt=1.5,
        )
        _add_box(slide, ox + 24, 232, 232, 7, fill_color=col, rounded=True)
        _add_text(
            slide,
            x=ox + 10,
            y=248,
            w=260,
            h=62,
            lines=[(title_lbl, 38, True, col)],
            align=PP_ALIGN.CENTER,
        )
        _add_text(
            slide,
            x=ox + 10,
            y=318,
            w=260,
            h=178,
            lines=[
                (l1, 30, True, CHARCOAL),
                (l2, 30, False, CHARCOAL_MID),
                (l3, 30, False, CHARCOAL_MID),
            ],
            align=PP_ALIGN.CENTER,
            space_after_pt=4,
        )

    _set_notes(
        slide,
        "[0:45–2:00] (1m 15s)\n"
        "Let us define the problem clearly. On Polymarket, shares in real-world outcomes trade between "
        "0 and 1 USDC as implied probabilities. Our core question is: for outcomes that actually win, "
        "how close was Polymarket's trading price to 1.00 before settlement across seven domains?\n"
        "Answering this at scale raises three concrete data-management sub-problems:\n"
        "First, Volume: our three source tables from 2022 to 2026 hold 65.1 million 5-minute OHLCV "
        "price bars (3.25 GB uncompressed), 1.46 million conditional tokens, and 729 thousand markets. "
        "Joining and aggregating across tens of millions of bars is computationally heavy.\n"
        "Second, Update: markets trade while unresolved and settle asynchronously days or weeks later. "
        "In a naive pre-joined flat table, applying late winner flags would duplicate metadata 65 "
        "million times and force rewriting 65.1 million historical bars.\n"
        "Third, Pruning: targeted analytical queries—such as analyzing one category over a 3-month "
        "window—risk full-table scans across all 41 months of Parquet data unless storage metadata "
        "can skip irrelevant files before reading.",
    )


# ---------------------------------------------------------------------------
# Slide 2: The Proposed Solution (1-to-1 Problem -> Solution Mapping)
# ---------------------------------------------------------------------------
def build_slide_2_solution(slide: Slide) -> None:
    _set_bg(slide, LIGHT_BG)
    _add_sapienza_header(slide, "The Proposed Solution")

    rows = [
        (
            92,
            "Volume",
            SAPIENZA_RED,
            "Decoupled Lakehouse + Spark",
            "3 normalized tables on S3; distributed joins",
        ),
        (
            238,
            "Update",
            SAPIENZA_DARK,
            "Iceberg ACID MERGE INTO",
            "In-place settlement; 0 bar rewrites + history",
        ),
        (
            384,
            "Pruning",
            SAPIENZA_GOLD_DARK,
            "Hidden Month Partitioning",
            "Manifest bounds skip 92.7% of Parquet files",
        ),
    ]
    for ry, prob_lbl, col, sol_head, sol_body in rows:
        _add_box(
            slide,
            x=36,
            y=ry,
            w=192,
            h=126,
            fill_color=col,
            lines=[(prob_lbl, 32, True, WHITE)],
            align=PP_ALIGN.CENTER,
            pad_lr=6,
            word_wrap=False,
        )
        _add_box(
            slide,
            x=236,
            y=ry + 44,
            w=28,
            h=38,
            fill_color=SAPIENZA_GOLD,
            rounded=False,
            shape_type=MSO_SHAPE.RIGHT_ARROW,
        )
        _add_box(
            slide,
            x=272,
            y=ry,
            w=652,
            h=126,
            fill_color=WHITE,
            border_color=BORDER_LIGHT,
            border_pt=1.5,
            lines=[
                (sol_head, 30, True, col),
                (sol_body, 30, False, CHARCOAL),
            ],
            align=PP_ALIGN.LEFT,
            pad_lr=18,
            space_after_pt=6,
        )

    _set_notes(
        slide,
        "[2:00–3:15] (1m 15s)\n"
        "Our proposed solution maps directly one-to-one onto each of those three problems.\n"
        "To solve Volume, we use decoupled Lakehouse storage paired with distributed Apache Spark: "
        "keeping ohlcv_5m, predictions, and markets as three normalized tables on S3 avoids 65-million-"
        "row duplication while letting Spark parallelize 3-table joins and two-level aggregations "
        "(with midpoint pricing, a >= 1h cutoff to drop 0.99 close drift, and equal weight per market).\n"
        "To solve Update, we use Iceberg ACID MERGE INTO: when held-out markets resolve, Spark updates "
        "only the small predictions and markets tables in-place with zero rewrites of ohlcv_5m, while "
        "preserving immutable snapshots for reproducible Time Travel audits.\n"
        "To solve Pruning, we partition ohlcv_5m via Iceberg hidden monthly partitioning "
        "(months(timestamp)) and sort within partitions: Spark pushes filters into Iceberg manifest "
        "min/max bounds before reading S3, skipping up to 92.7% of Parquet files on scoped queries.",
    )


# ---------------------------------------------------------------------------
# Slide 3: System Architecture (Visual Topology Graph)
# ---------------------------------------------------------------------------
def build_slide_3_architecture(slide: Slide) -> None:
    _set_bg(slide, LIGHT_BG)
    _add_sapienza_header(slide, "System Architecture")

    # Left Node: Raw Input Data
    _add_box(
        slide,
        x=36,
        y=166,
        w=174,
        h=152,
        fill_color=SURFACE_TINT,
        border_color=CHARCOAL_MID,
        border_pt=1.75,
        lines=[
            ("Raw", 30, True, CHARCOAL),
            ("Parquet", 30, True, CHARCOAL),
            ("65.1M bars", 30, False, CHARCOAL_MID),
        ],
        align=PP_ALIGN.CENTER,
        pad_lr=6,
        space_after_pt=2,
    )

    # Arrow: Raw Parquet -> Spark Cluster
    _add_box(
        slide,
        x=216,
        y=224,
        w=28,
        h=36,
        fill_color=SAPIENZA_GOLD,
        rounded=False,
        shape_type=MSO_SHAPE.RIGHT_ARROW,
    )

    # Center Container: Spark 3.5 Compute Cluster
    _add_box(
        slide,
        x=250,
        y=90,
        w=296,
        h=304,
        fill_color=WHITE,
        border_color=SAPIENZA_RED,
        border_pt=2.0,
    )
    _add_box(
        slide,
        x=264,
        y=102,
        w=268,
        h=54,
        fill_color=SAPIENZA_RED,
        lines=[("Spark Master", 30, True, WHITE)],
        align=PP_ALIGN.CENTER,
        pad_lr=6,
        word_wrap=False,
    )
    _add_box(
        slide,
        x=384,
        y=162,
        w=28,
        h=24,
        fill_color=SAPIENZA_GOLD,
        rounded=False,
        shape_type=MSO_SHAPE.DOWN_ARROW,
    )
    _add_box(
        slide,
        x=264,
        y=192,
        w=128,
        h=118,
        fill_color=SURFACE_TINT,
        border_color=SAPIENZA_RED,
        border_pt=1.5,
        lines=[("Worker", 30, True, CHARCOAL), ("1", 30, True, SAPIENZA_RED)],
        align=PP_ALIGN.CENTER,
        pad_lr=4,
        space_after_pt=0,
    )
    _add_box(
        slide,
        x=404,
        y=192,
        w=128,
        h=118,
        fill_color=SURFACE_TINT,
        border_color=SAPIENZA_RED,
        border_pt=1.5,
        lines=[("Worker", 30, True, CHARCOAL), ("2", 30, True, SAPIENZA_RED)],
        align=PP_ALIGN.CENTER,
        pad_lr=4,
        space_after_pt=0,
    )
    _add_box(
        slide,
        x=264,
        y=322,
        w=268,
        h=58,
        fill_color=CHARCOAL_MID,
        lines=[("History Server", 30, True, WHITE)],
        align=PP_ALIGN.CENTER,
        pad_lr=6,
        word_wrap=False,
    )

    # Bidirectional Connectors: Spark <-> Iceberg REST (top) and Spark <-> Garage S3 (bottom)
    _add_box(
        slide,
        x=554,
        y=138,
        w=42,
        h=36,
        fill_color=SAPIENZA_GOLD,
        rounded=False,
        shape_type=MSO_SHAPE.LEFT_RIGHT_ARROW,
    )
    _add_box(
        slide,
        x=554,
        y=314,
        w=42,
        h=36,
        fill_color=SAPIENZA_RED,
        rounded=False,
        shape_type=MSO_SHAPE.LEFT_RIGHT_ARROW,
    )

    # Top-Right Node: Iceberg REST Catalog
    _add_box(
        slide,
        x=604,
        y=90,
        w=320,
        h=132,
        fill_color=SAPIENZA_DARK,
        border_color=SAPIENZA_GOLD,
        border_pt=1.75,
        lines=[
            ("Iceberg REST", 30, True, WHITE),
            ("SQLite Catalog", 30, False, SAPIENZA_GOLD_SOFT),
        ],
        align=PP_ALIGN.CENTER,
        space_after_pt=4,
    )

    # Vertical Connector: Iceberg REST <-> Garage S3
    _add_box(
        slide,
        x=748,
        y=229,
        w=32,
        h=32,
        fill_color=SAPIENZA_GOLD,
        rounded=False,
        shape_type=MSO_SHAPE.UP_DOWN_ARROW,
    )

    # Bottom-Right Node: Garage S3 Storage
    _add_box(
        slide,
        x=604,
        y=268,
        w=320,
        h=126,
        fill_color=SAPIENZA_RED,
        border_color=SAPIENZA_GOLD,
        border_pt=1.75,
        lines=[
            ("Garage S3", 30, True, WHITE),
            ("Rust • Parquet", 30, False, OFF_WHITE),
        ],
        align=PP_ALIGN.CENTER,
        space_after_pt=4,
    )

    # Bottom Docker Network & Data/Metadata Flow Summary
    _add_box(
        slide,
        x=36,
        y=414,
        w=888,
        h=98,
        fill_color=SURFACE_TINT,
        border_color=SAPIENZA_GOLD,
        border_pt=1.75,
        lines=[
            ("Docker Bridge Network  (13.5 GB Total Cap)", 30, True, SAPIENZA_RED),
            ("Metadata via Iceberg REST  •  Data via Garage S3", 30, False, CHARCOAL),
        ],
        align=PP_ALIGN.CENTER,
        space_after_pt=2,
    )

    _set_notes(
        slide,
        "[3:15–4:30] (1m 15s)\n"
        "This architecture diagram shows the full containerized topology inside our Docker bridge "
        "network under a strict 13.5 GB total RAM cap.\n"
        "On the left, raw Parquet files (65.1 million price bars, predictions, and markets) feed into "
        "our Apache Spark 3.5 cluster in the center.\n"
        "Inside the Spark cluster, the Spark Master schedules jobs across either one worker (baseline) "
        "or two workers (distributed), while the Spark History Server records exact shuffle and spill "
        "metrics from shared event logs.\n"
        "On the right sit our two decoupled storage components: at top right, the official Apache "
        "Iceberg 1.7 REST Catalog backed by SQLite; at bottom right, Garage S3 v2.6—a lightweight "
        "Rust S3 object store (~50–150 MB RAM, zero JVM overhead) chosen over archived MinIO.\n"
        "Follow the two horizontal paths: Spark first queries Iceberg REST for table metadata, "
        "snapshots, and manifest bounds to prune files, and then reads and writes Parquet objects "
        "directly against Garage S3 using path-style S3A/S3FileIO.",
    )


# ---------------------------------------------------------------------------
# Slide 4: The 4-Stage Spark Pipeline (Stages + Concrete Effect)
# ---------------------------------------------------------------------------
def build_slide_4_spark_pipeline(slide: Slide) -> None:
    _set_bg(slide, LIGHT_BG)
    _add_sapienza_header(slide, "The 4-Stage Spark Pipeline")

    stages = [
        (
            90,
            CHARCOAL_MID,
            "1. Ingest",
            "Cast types, check [0,1] & mask 30d holdout",
            "→ 3 clean Iceberg tables, month-sorted",
        ),
        (
            198,
            SAPIENZA_DARK,
            "2. MERGE",
            "Merge held-out outcomes & run Time Travel",
            "→ +54.3K settled mkts; 0 bar rewrites",
        ),
        (
            306,
            SAPIENZA_RED,
            "3. Join",
            "Filter winners, join 3 tables & cut < 1h",
            "→ 21.4M valid bars → 395K market scores",
        ),
        (
            414,
            SAPIENZA_ROSE,
            "4. Gold",
            "Average markets by category & horizon",
            "→ Ranked 7×4 Gold table + CSV/JSON",
        ),
    ]
    for idx, (sy, bg, stg_lbl, action_txt, effect_txt) in enumerate(stages):
        _add_box(
            slide,
            x=36,
            y=sy,
            w=198,
            h=94,
            fill_color=bg,
            lines=[(stg_lbl, 30, True, WHITE)],
            align=PP_ALIGN.CENTER,
            pad_lr=6,
            word_wrap=False,
        )
        _add_box(
            slide,
            x=246,
            y=sy,
            w=678,
            h=94,
            fill_color=WHITE,
            border_color=BORDER_LIGHT,
            border_pt=1.5,
            lines=[
                (action_txt, 30, True, CHARCOAL),
                (effect_txt, 30, False, bg if bg != CHARCOAL_MID else CHARCOAL_MID),
            ],
            align=PP_ALIGN.LEFT,
            pad_lr=16,
            pad_tb=4,
            space_after_pt=2,
        )
        if idx < len(stages) - 1:
            _add_box(
                slide,
                x=125,
                y=sy + 95,
                w=20,
                h=12,
                fill_color=SAPIENZA_GOLD,
                rounded=False,
                shape_type=MSO_SHAPE.DOWN_ARROW,
            )

    _set_notes(
        slide,
        "[4:30–5:50] (1m 20s)\n"
        "Here is what each of the four sequential Spark stages does and the exact effect it produces.\n"
        "Stage 1 (Ingest) reads raw Parquet, converts epoch-nanosecond timestamps, casts string "
        "market_id to int64, validates that zero prices lie outside [0, 1], computes midpoint "
        "bar_price = (open + close) / 2, and masks the last 30 days of resolutions. The effect: "
        "three clean, normalized Iceberg tables on Garage S3 with ohlcv_5m partitioned by month and "
        "sorted by (prediction_id, timestamp).\n"
        "Stage 2 (MERGE) applies those held-out settlement outcomes via Iceberg MERGE INTO and "
        "audits pre- vs. post-settlement coverage with Time Travel. The effect: +54.3 thousand newly "
        "settled binary markets and +196.5 thousand winning tokens with zero rewrites of ohlcv_5m.\n"
        "Stage 3 (Join) filters to winning tokens and canonical categories, joins all three tables, "
        "and drops the final hour before close (hours_to_close >= 1) to eliminate 0.99 post-event "
        "drift. The effect: 21.4 million valid bars are reduced into Level-1 accuracy scores for "
        "395 thousand winning markets across >7d, 1d–7d, 1h–24h, and ALL horizons.\n"
        "Stage 4 (Gold) averages those per-market scores equally across categories and horizons. The "
        "effect: a compact ranked 7-by-4 Gold Iceberg table plus deterministic CSV and JSON exports.",
    )


# ---------------------------------------------------------------------------
# Slide 5: Apache Iceberg (Crystal Clear)
# ---------------------------------------------------------------------------
def build_slide_5_iceberg(slide: Slide) -> None:
    _set_bg(slide, LIGHT_BG)
    _add_sapienza_header(slide, "Why Apache Iceberg?")

    features = [
        (
            92,
            SAPIENZA_RED,
            "0",
            "Bar Rewrites",
            "In-Place ACID MERGE INTO",
            "Updates 54.3K mkts; 65.1M bars untouched",
        ),
        (
            238,
            SAPIENZA_DARK,
            "+196K",
            "New Winners",
            "Snapshot Time Travel (Pre vs. Post)",
            "Compares tables before vs. after settlement",
        ),
        (
            384,
            SAPIENZA_GOLD_DARK,
            "92.7%",
            "Files Skipped",
            "Manifest & Month-Partition Pruning",
            "3-month Politics query reads just 3 of 41 files",
        ),
    ]
    for fy, col, big_stat, stat_sub, head, desc in features:
        _add_box(
            slide,
            x=36,
            y=fy,
            w=212,
            h=126,
            fill_color=col,
            lines=[
                (big_stat, 42, True, WHITE),
                (stat_sub, 30, False, OFF_WHITE),
            ],
            align=PP_ALIGN.CENTER,
            pad_lr=6,
            space_after_pt=2,
        )
        _add_box(
            slide,
            x=260,
            y=fy,
            w=664,
            h=126,
            fill_color=WHITE,
            border_color=BORDER_LIGHT,
            border_pt=1.5,
            lines=[
                (head, 30, True, col),
                (desc, 30, False, CHARCOAL),
            ],
            align=PP_ALIGN.LEFT,
            pad_lr=18,
            space_after_pt=6,
        )

    _set_notes(
        slide,
        "[5:50–7:05] (1m 15s)\n"
        "Why use Apache Iceberg instead of plain Parquet folders on S3? This slide isolates three "
        "concrete table-management capabilities verified on our full dataset.\n"
        "First, in-place ACID MERGE INTO: when 54.3 thousand held-out markets and 393 thousand tokens "
        "settle in Stage 2, Iceberg atomically updates only the small markets and predictions tables "
        "in about 33 seconds, leaving the ohlcv_5m snapshot ID completely unchanged—zero rewrites of "
        "our 65.1 million price bars.\n"
        "Second, Snapshot Time Travel via VERSION AS OF: we query the exact same tables before and "
        "after settlement, confirming binary resolved markets grow from 163.8 thousand to 218.1 "
        "thousand and winning conditional tokens jump by +196.5 thousand (from 471.3K to 667.8K). "
        "This guarantees reproducible historical audits.\n"
        "Third, hidden month-partition and manifest pruning: because ohlcv_5m is partitioned by "
        "months(timestamp), Iceberg stores min/max timestamp bounds per Parquet file. On a targeted "
        "3-month Politics query (September to December 2024), Iceberg skips 92.7% of data files—"
        "reading only 3 of the 41 Parquet files in full history.",
    )


# ---------------------------------------------------------------------------
# Slide 6: Two Evaluation Scenarios: S1 & S2 (No "2x2" Jargon)
# ---------------------------------------------------------------------------
def build_slide_6_scenarios(slide: Slide) -> None:
    _set_bg(slide, LIGHT_BG)
    _add_sapienza_header(slide, "Two Evaluation Scenarios: S1 & S2")

    # Top: Two Dataset Scenarios
    _add_box(
        slide,
        x=36,
        y=90,
        w=432,
        h=54,
        fill_color=CHARCOAL_MID,
        lines=[("Scenario S1 — 1-Year Slice", 30, True, WHITE)],
        align=PP_ALIGN.CENTER,
    )
    _add_box(
        slide,
        x=36,
        y=150,
        w=432,
        h=136,
        fill_color=SURFACE_TINT,
        border_color=BORDER_LIGHT,
        border_pt=1.5,
        lines=[
            ("18.4M Bars  •  41K Mkts", 30, True, CHARCOAL),
            ("Fits in RAM (2024–2025)", 30, False, CHARCOAL_MID),
        ],
        align=PP_ALIGN.CENTER,
        space_after_pt=6,
    )

    _add_box(
        slide,
        x=492,
        y=90,
        w=432,
        h=54,
        fill_color=SAPIENZA_RED,
        lines=[("Scenario S2 — Full History", 30, True, WHITE)],
        align=PP_ALIGN.CENTER,
    )
    _add_box(
        slide,
        x=492,
        y=150,
        w=432,
        h=136,
        fill_color=WHITE,
        border_color=SAPIENZA_RED,
        border_pt=1.75,
        lines=[
            ("65.1M Bars  •  729K Mkts", 30, True, SAPIENZA_RED),
            ("Stresses RAM (2022–2026)", 30, False, CHARCOAL_MID),
        ],
        align=PP_ALIGN.CENTER,
        space_after_pt=6,
    )

    # Middle Connector Banner (Plain-English explanation of the 4 runs)
    _add_box(
        slide,
        x=36,
        y=304,
        w=888,
        h=56,
        fill_color=SAPIENZA_DARK,
        lines=[("Each scenario runs on 2 Docker setups (4 runs total)", 30, True, SAPIENZA_GOLD_SOFT)],
        align=PP_ALIGN.CENTER,
    )

    # Bottom: Equal-Budget Single vs. Distributed
    _add_box(
        slide,
        x=36,
        y=376,
        w=432,
        h=136,
        fill_color=WHITE,
        border_color=CHARCOAL_MID,
        border_pt=1.75,
        lines=[
            ("Single-Node Baseline", 30, True, CHARCOAL),
            ("1 Worker: 4 vCPU, 8 GB (6g)", 30, False, CHARCOAL_MID),
        ],
        align=PP_ALIGN.CENTER,
        space_after_pt=6,
    )
    _add_box(
        slide,
        x=492,
        y=376,
        w=432,
        h=136,
        fill_color=WHITE,
        border_color=SAPIENZA_RED,
        border_pt=1.75,
        lines=[
            ("Distributed (Equal Budget)", 30, True, SAPIENZA_RED),
            ("2 Workers: 2 vCPU, 4 GB each", 30, False, CHARCOAL_MID),
        ],
        align=PP_ALIGN.CENTER,
        space_after_pt=6,
    )

    _set_notes(
        slide,
        "[7:05–8:15] (1m 10s)\n"
        "To evaluate how distribution scales with data volume, we define two deterministic workload "
        "scenarios—S1 and S2—and test each scenario on two Docker cluster setups, producing four "
        "complete benchmark runs from clean volumes.\n"
        "Scenario S1 is a one-year slice from July 2024 to June 2025 containing 18.4 million price "
        "bars and 41 thousand markets. It fits comfortably in memory, exposing baseline coordination "
        "and shuffle overhead.\n"
        "Scenario S2 is the full 3.5-year history containing all 65.1 million bars and 729 thousand "
        "markets, scaling up join and aggregation volume to trigger real memory pressure.\n"
        "Crucially, both cluster topologies receive the exact same total worker budget of 4 vCPUs and "
        "8 GB of RAM: our single-node baseline uses one 4-core worker with a 6 GB JVM heap, while our "
        "distributed cluster splits that budget across two 2-core, 4 GB workers with 2560 MB heaps "
        "each. Keeping total hardware identical lets us isolate the pure trade-offs of distribution.",
    )


# ---------------------------------------------------------------------------
# Slide 7: Results (Part 1) — System Performance & Trade-Offs
# ---------------------------------------------------------------------------
def build_slide_7_results_perf(slide: Slide) -> None:
    _set_bg(slide, LIGHT_BG)
    _add_sapienza_header(slide, "Results: System Performance")

    max_sec = 354.6
    max_bar_w = 395.0
    rows = [
        (90, "S1 Single", 138.9, CHARCOAL_MID, "138.9s  (132k/s)"),
        (152, "S1 Dist.", 151.6, SAPIENZA_RED, "151.6s  (0.92×)"),
        (220, "S2 Single", 317.7, CHARCOAL_MID, "317.7s  (205k/s)"),
        (282, "S2 Dist.", 354.6, SAPIENZA_RED, "354.6s  (0.90×)"),
    ]
    for ry, label, sec, bar_col, stat_txt in rows:
        _add_text(
            slide,
            x=36,
            y=ry,
            w=178,
            h=52,
            lines=[(label, 30, True, CHARCOAL)],
            align=PP_ALIGN.RIGHT,
            word_wrap=False,
        )
        _add_box(slide, 226, ry + 6, max_bar_w, 40, fill_color=TRACK_LIGHT, rounded=False)
        bw = round((sec / max_sec) * max_bar_w, 1)
        _add_box(slide, 226, ry + 6, bw, 40, fill_color=bar_col, rounded=False)
        _add_text(
            slide,
            x=632,
            y=ry,
            w=292,
            h=52,
            lines=[(stat_txt, 30, True, CHARCOAL)],
            align=PP_ALIGN.LEFT,
            word_wrap=False,
        )

    # Bottom 3 Concise Root-Cause Cards explaining 0.90x
    causes = [
        (36, SAPIENZA_RED, "Heap Split", "+40% disk spill", "1.19 → 1.66 GB"),
        (340, CHARCOAL_MID, "Net Shuffle", "6.7 GB moved", "over Docker net"),
        (644, SAPIENZA_GOLD_DARK, "Shared Host", "1 SSD & CPU;", "< 1e-6 parity"),
    ]
    for cx, col, head, l1, l2 in causes:
        _add_box(
            slide,
            x=cx,
            y=354,
            w=280,
            h=158,
            fill_color=WHITE,
            border_color=BORDER_LIGHT,
            border_pt=1.5,
        )
        _add_box(slide, cx + 24, 364, 232, 6, fill_color=col, rounded=True)
        _add_text(
            slide,
            x=cx + 10,
            y=374,
            w=260,
            h=132,
            lines=[
                (head, 30, True, col),
                (l1, 30, False, CHARCOAL),
                (l2, 30, False, CHARCOAL_MID),
            ],
            align=PP_ALIGN.CENTER,
            space_after_pt=2,
        )

    _set_notes(
        slide,
        "[8:15–9:40] (1m 25s)\n"
        "Here are our system performance results across all four runs.\n"
        "In Scenario S1, single-node finished all four stages in 138.9 seconds (132 thousand bars per "
        "second), while the two-worker cluster took 151.6 seconds—a 0.92x speedup.\n"
        "In Scenario S2, throughput jumped by over 50% as Spark startup overhead amortized: single-node "
        "completed all 65.1 million bars in 317.7 seconds at 205 thousand bars per second, while "
        "distributed finished in 354.6 seconds—a 0.90x speedup. Stage 1 ingestion accounted for "
        "67 to 69% of total runtime, and automated tests verified numerical equivalence within 1e-6 "
        "across all 28 category-by-horizon outputs.\n"
        "Why did two workers run roughly 10% slower under equal resources? Spark History telemetry "
        "pinpoints three concrete trade-offs:\n"
        "First, heap fragmentation: splitting one 6 GB JVM into two 2.5 GB JVMs shrank per-executor "
        "execution memory, increasing S2 disk spill by 40% (from 1.19 to 1.66 GB) and memory spill "
        "by 48% (from 5.9 to 8.7 GB).\n"
        "Second, network shuffle: both setups moved 6.72 GB of shuffle data at S2, but two workers "
        "had to serialize blocks across the Docker bridge network.\n"
        "Third, single-host contention: all containers share one physical SSD and CPU scheduler, so "
        "horizontal scaling on one laptop adds coordination overhead without adding disk bandwidth. "
        "Across independent physical hosts with separate disks and NICs, parallel scanning would "
        "scale positively.",
    )


# ---------------------------------------------------------------------------
# Slide 8: Results (Part 2) — Polymarket Prediction Accuracy
# ---------------------------------------------------------------------------
def build_slide_8_results_accuracy(slide: Slide) -> None:
    _set_bg(slide, LIGHT_BG)
    _add_sapienza_header(slide, "Results: Polymarket Accuracy")

    categories = [
        ("Weather", 86.4, SAPIENZA_RED),
        ("Tech", 83.9, SAPIENZA_ROSE),
        ("Culture", 83.7, SAPIENZA_ROSE),
        ("Finance", 78.8, SAPIENZA_DARK),
        ("Politics", 78.3, SAPIENZA_DARK),
        ("Sports", 71.7, MUTED_GRAY),
        ("Crypto", 64.7, SAPIENZA_GOLD_DARK),
    ]
    y0 = 90
    row_h = 52
    gap = 10
    max_bar = 270.0  # 100% = 270pt

    for idx, (cat, pct, bcol) in enumerate(categories):
        ry = y0 + idx * (row_h + gap)
        _add_text(
            slide,
            x=36,
            y=ry,
            w=148,
            h=row_h,
            lines=[(cat, 30, True, CHARCOAL)],
            align=PP_ALIGN.RIGHT,
            word_wrap=False,
        )
        _add_box(slide, 196, ry + 6, max_bar, 40, fill_color=TRACK_LIGHT, rounded=False)
        bw = round((pct / 100.0) * max_bar, 1)
        _add_box(slide, 196, ry + 6, bw, 40, fill_color=bcol, rounded=False)
        _add_text(
            slide,
            x=476,
            y=ry,
            w=116,
            h=row_h,
            lines=[(f"{pct:.1f}%", 30, True, CHARCOAL)],
            align=PP_ALIGN.LEFT,
            word_wrap=False,
        )

    _add_box(
        slide,
        x=604,
        y=90,
        w=320,
        h=422,
        fill_color=SAPIENZA_RED,
        border_color=SAPIENZA_GOLD,
        border_pt=2.0,
    )
    _add_text(
        slide,
        x=616,
        y=104,
        w=296,
        h=72,
        lines=[("395K", 54, True, WHITE)],
        align=PP_ALIGN.CENTER,
    )
    _add_text(
        slide,
        x=616,
        y=178,
        w=296,
        h=90,
        lines=[
            ("Winning Markets", 30, True, OFF_WHITE),
            ("$20.4B Volume", 30, False, SAPIENZA_GOLD_SOFT),
        ],
        align=PP_ALIGN.CENTER,
        space_after_pt=4,
    )
    _add_box(slide, 654, 282, 220, 3, fill_color=SAPIENZA_GOLD, rounded=False)
    _add_text(
        slide,
        x=616,
        y=298,
        w=296,
        h=94,
        lines=[
            ("VWAP > Avg", 30, True, SAPIENZA_GOLD_SOFT),
            ("in all 7 domains", 30, False, WHITE),
        ],
        align=PP_ALIGN.CENTER,
        space_after_pt=2,
    )
    _add_text(
        slide,
        x=616,
        y=404,
        w=296,
        h=94,
        lines=[
            ("Tech: 91.1%", 30, True, SAPIENZA_GOLD_SOFT),
            ("at 1h–24h", 30, False, WHITE),
        ],
        align=PP_ALIGN.CENTER,
        space_after_pt=2,
    )

    _set_notes(
        slide,
        "[9:40–11:00] (1m 20s)\n"
        "Now let us turn to our empirical findings on the full S2 dataset, covering 394,934 distinct "
        "winning markets, 21.41 million bars at least one hour before close, and 20.38 billion "
        "dollars in trading volume.\n"
        "Weather ranks first with an 86.4% mean winning-outcome price (and 91.9% VWAP), followed "
        "closely by Tech at 83.9% and Culture at 83.7%. Finance at 78.8% and Politics at 78.3% "
        "(representing 6.1 billion dollars in volume) sit in the middle tier.\n"
        "Sports at 71.7% and Crypto at 64.7% rank lowest. Together they account for 81.7% of all "
        "resolved markets and are heavily populated by short-duration live-game and intraday "
        "price-target contracts where uncertainty remains high right up to the final hour.\n"
        "Two overarching patterns emerge: first, volume-weighted VWAP outperforms simple average "
        "price in every single category, confirming that larger capital trades at better-calibrated "
        "probabilities; second, structured domains sharpen dramatically inside the 1h-to-24h window, "
        "with Tech reaching 91.1% and Weather reaching 89.4%.",
    )


# ---------------------------------------------------------------------------
# Slide 9: AI Disclosure (Collaborative, R8-Compliant)
# ---------------------------------------------------------------------------
def build_slide_9_ai_disclosure(slide: Slide) -> None:
    _set_bg(slide, SAPIENZA_RED)
    _add_sapienza_header(slide, "AI Disclosure", dark=True)

    _add_box(
        slide,
        x=36,
        y=90,
        w=888,
        h=62,
        fill_color=SAPIENZA_DARK,
        border_color=SAPIENZA_GOLD,
        border_pt=1.75,
        lines=[("Co-developed with Google Antigravity (Gemini)", 30, True, SAPIENZA_GOLD_SOFT)],
        align=PP_ALIGN.CENTER,
    )

    phases = [
        (
            170,
            "1. Design & Tech Stack",
            "Student steered choices & pivots; AI mapped trade-offs",
        ),
        (
            288,
            "2. Build & Debugging",
            "AI wrote Docker, Spark & QA code under student guidance",
        ),
        (
            406,
            "3. Analysis, Docs & Slides",
            "Iterative AI drafting paired with student evaluation",
        ),
    ]
    for py, head, body in phases:
        _add_box(
            slide,
            x=36,
            y=py,
            w=888,
            h=104,
            fill_color=SAPIENZA_CARD,
            border_color=SAPIENZA_GOLD,
            border_pt=1.25,
        )
        _add_box(slide, 50, py + 14, 8, 76, fill_color=SAPIENZA_GOLD, rounded=True)
        _add_text(
            slide,
            x=72,
            y=py + 6,
            w=836,
            h=92,
            lines=[
                (head, 30, True, SAPIENZA_GOLD_SOFT),
                (body, 30, False, WHITE),
            ],
            align=PP_ALIGN.LEFT,
            space_after_pt=4,
        )

    _set_notes(
        slide,
        "[11:00–12:00] (1m 00s) — Total Speech Time: ~12 minutes (<= 20-min Kawasaki Cap)\n"
        "Finally, to disclose the use of AI tools transparently: this project was developed through "
        "continuous collaboration with Google Antigravity powered by Gemini.\n"
        "In the design phase, I steered the architectural decisions and changed the technology stack—"
        "moving to Garage S3 and the normalized three-table Iceberg schema—while the AI helped map "
        "technical trade-offs and syllabus alignment.\n"
        "During implementation, the AI wrote the Docker Compose setups, the four-stage PySpark "
        "pipeline, and the automated QA test suite under my direction, and we iterated together "
        "through debugging, experimental analysis, documentation, and these slides as I evaluated "
        "every output.\n"
        "Thank you for your attention—I am happy to answer your questions.",
    )


def build_presentation(out_path: Path) -> Path:
    """Create and save the 10-slide widescreen Sapienza-styled MPA2P presentation."""
    prs = Presentation()
    prs.slide_width = Pt(SLIDE_W_PT)
    prs.slide_height = Pt(SLIDE_H_PT)
    blank_layout = prs.slide_layouts[6]

    builders = [
        build_slide_0_title,
        build_slide_1_problem,
        build_slide_2_solution,
        build_slide_3_architecture,
        build_slide_4_spark_pipeline,
        build_slide_5_iceberg,
        build_slide_6_scenarios,
        build_slide_7_results_perf,
        build_slide_8_results_accuracy,
        build_slide_9_ai_disclosure,
    ]
    for fn in builders:
        slide = prs.slides.add_slide(blank_layout)
        fn(slide)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))
    return out_path


def verify_presentation(pptx_path: Path) -> dict[str, int | float | bool]:
    """Verify Guy Kawasaki 10/20/30 constraints, bounds, no slide counters, no (R*), and Slide 9."""
    prs = Presentation(str(pptx_path))
    slide_count = len(prs.slides)
    if slide_count != 10:
        raise AssertionError(f"Expected 10 slides (<=10), got {slide_count}")

    min_seen_pt = 999.0
    total_runs = 0
    for s_idx, slide in enumerate(prs.slides, start=1):
        notes_txt = slide.notes_slide.notes_text_frame.text.strip()
        if not notes_txt:
            raise AssertionError(f"Slide {s_idx - 1} is missing speaker notes.")

        for shape in slide.shapes:
            left_pt = shape.left.pt
            top_pt = shape.top.pt
            right_pt = left_pt + shape.width.pt
            bottom_pt = top_pt + shape.height.pt
            if left_pt < -1 or top_pt < -1 or right_pt > SLIDE_W_PT + 1 or bottom_pt > SLIDE_H_PT + 1:
                raise AssertionError(
                    f"Slide {s_idx - 1} shape out of bounds: ({left_pt}, {top_pt}) -> ({right_pt}, {bottom_pt})"
                )
            if not shape.has_text_frame:
                continue
            for p in shape.text_frame.paragraphs:
                for r in p.runs:
                    txt = r.text.strip()
                    if not txt:
                        continue
                    if txt == f"{s_idx}/10":
                        raise AssertionError(f"Slide {s_idx - 1} contains slide counter {txt!r}")
                    if re.search(r"\(R\d+\)|\bR[1-8]\b", txt):
                        raise AssertionError(f"Slide {s_idx - 1} contains requirement tag in {txt!r}")
                    total_runs += 1
                    if r.font.size is None:
                        raise AssertionError(f"Slide {s_idx - 1} run {r.text!r} missing font size")
                    sz = round(r.font.size.pt, 2)
                    min_seen_pt = min(min_seen_pt, sz)
                    if sz < MIN_FONT_PT:
                        raise AssertionError(
                            f"Slide {s_idx - 1} run {r.text!r} has {sz}pt < {MIN_FONT_PT}pt minimum"
                        )

    s0_text = " ".join(
        r.text
        for sh in prs.slides[0].shapes
        if sh.has_text_frame
        for p in sh.text_frame.paragraphs
        for r in p.runs
    )
    if "Torresi Flavio - 2044116" not in s0_text:
        raise AssertionError("Slide 0 missing author header 'Torresi Flavio - 2044116'.")

    s9_text = " ".join(
        r.text
        for sh in prs.slides[9].shapes
        if sh.has_text_frame
        for p in sh.text_frame.paragraphs
        for r in p.runs
    )
    for required_term in ("AI Disclosure", "Antigravity", "Co-developed"):
        if required_term not in s9_text:
            raise AssertionError(f"Slide 9 missing required collaborative disclosure term: {required_term!r}")
    if "mastery" in s9_text.lower():
        raise AssertionError("Slide 9 must omit oral-exam mastery claim.")

    return {
        "slides": slide_count,
        "min_font_pt": min_seen_pt,
        "text_runs_checked": total_runs,
        "no_slide_counters": True,
        "no_r_tags": True,
        "r8_collaborative_slide_verified": True,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate the 10-slide Sapienza MPA2P .pptx presentation.")
    parser.add_argument(
        "--out",
        default=str(DEFAULT_OUT),
        help=f"Output .pptx file path (default: {DEFAULT_OUT})",
    )
    args = parser.parse_args()

    out_path = build_presentation(Path(args.out))
    report = verify_presentation(out_path)
    print(f"Saved presentation: {out_path}")
    print(f"Verification passed: {report}")


if __name__ == "__main__":
    main()
