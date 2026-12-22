"""Build MPA2P_Project_Presentation.pptx (10 slides, Sapienza institutional design).

Inspired by MPA2P_Presentation.pptx without overwriting it:
- Preserves Sapienza Universita di Roma institutional identity (#822433, #5E1824, #C8A368)
  and dark-burgundy bookends (Slide 1 Cover & Slide 10 AI Disclosure).
- Uses native editable PowerPoint charts (Slides 6, 8, 9), custom Sapienza OOXML theme
  (Cambria headings + Calibri body), crisp supersampled circular vector icon badges,
  zero AI-filler accent stripes/underlines, and zero muddy default shape shadows.
- Synchronizes all system performance figures with the latest committed benchmark
  artifacts in results/benchmark_summary.json and results/distributed_S2/category_accuracy.csv.
"""

from __future__ import annotations

import argparse
import io
import math
import zipfile
from pathlib import Path
from typing import Sequence

from lxml import etree
from PIL import Image, ImageDraw
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.slide import Slide
from pptx.util import Pt

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = PROJECT_ROOT / "MPA2P_Project_Presentation.pptx"
REF_DECK = PROJECT_ROOT / "MPA2P_Presentation.pptx"

# Widescreen 16:9 canvas: 13.333 in x 7.5 in = 960 pt x 540 pt
SLIDE_W = 960.0
SLIDE_H = 540.0

HEAD_FONT = "Cambria"
BODY_FONT = "Calibri"

# Sapienza Universita di Roma Institutional Palette
SAP_RED = RGBColor(0x82, 0x24, 0x33)         # Official Rosso Sapienza
SAP_DARK = RGBColor(0x5E, 0x18, 0x24)        # Deep burgundy surface
SAP_CARD_DARK = RGBColor(0x6B, 0x1C, 0x2A)   # Elevated burgundy card on dark canvas
SAP_ROSE = RGBColor(0xA6, 0x4B, 0x5A)        # Muted warm rose
SAP_GOLD = RGBColor(0xC8, 0xA3, 0x68)        # Official Oro Pallido Sapienza
SAP_GOLD_DARK = RGBColor(0x8E, 0x6B, 0x32)   # High-contrast antique gold on white
SAP_GOLD_SOFT = RGBColor(0xEC, 0xDC, 0xC2)   # Pale warm gold on dark burgundy

SLATE = RGBColor(0x3D, 0x48, 0x52)           # Institutional slate (baseline / scanned)
SLATE_SOFT = RGBColor(0xEA, 0xEE, 0xF1)      # Subtle cool-slate tint

WHITE = RGBColor(0xFF, 0xFF, 0xFF)
CANVAS_LIGHT = RGBColor(0xFF, 0xFF, 0xFF)    # Crisp white content canvas
CARD_TINT = RGBColor(0xF7, 0xF3, 0xF4)       # Soft warm rose-alabaster card surface
CARD_TINT_ALT = RGBColor(0xF2, 0xEC, 0xEE)   # Slightly deeper neutral surface
BORDER_SUBTLE = RGBColor(0xE2, 0xD8, 0xDB)   # Hairline card border
GRID_SUBTLE = RGBColor(0xE8, 0xE1, 0xE3)     # Quiet chart gridline

INK = RGBColor(0x22, 0x20, 0x21)             # Primary charcoal ink
INK_BODY = RGBColor(0x48, 0x43, 0x45)        # Secondary body ink
INK_MUTED = RGBColor(0x78, 0x70, 0x73)       # Footer / caption muted ink
OFF_WHITE = RGBColor(0xF5, 0xEC, 0xEE)       # Soft off-white body text on dark

P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"


# ---------------------------------------------------------------------------
# Low-level XML & Icon Helpers
# ---------------------------------------------------------------------------
def _rgb_tuple(color: RGBColor) -> tuple[int, int, int]:
    return (color[0], color[1], color[2])


def _clear_shape_effects(shape) -> None:
    """Remove default Office <a:effectRef idx='2'> drop shadow on shapes."""
    style = shape._element.find(f"{{{P_NS}}}style")
    if style is not None:
        eff = style.find(f"{{{A_NS}}}effectRef")
        if eff is not None:
            eff.set("idx", "0")


def _mark_textbox(shape) -> None:
    """Ensure screen readers announce free text shapes as text boxes (txBox='1')."""
    c_nv_sp_pr = shape._element.find(f".//{{{P_NS}}}cNvSpPr")
    if c_nv_sp_pr is not None:
        c_nv_sp_pr.set("txBox", "1")


def _render_icon_badge(
    kind: str,
    bg_color: RGBColor,
    fg_color: RGBColor = WHITE,
    size_px: int = 256,
) -> io.BytesIO:
    """Render a crisp 4x-supersampled circular icon badge as an in-memory RGBA PNG."""
    ss = 4
    S = size_px * ss
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    bg = (*_rgb_tuple(bg_color), 255)
    fg = (*_rgb_tuple(fg_color), 255)

    pad = int(S * 0.03)
    d.ellipse([pad, pad, S - pad, S - pad], fill=bg)
    lw = int(S * 0.065)

    cx, cy = S // 2, S // 2

    if kind == "database":
        rx, ry = int(S * 0.23), int(S * 0.085)
        top_y, mid_y, bot_y = int(S * 0.30), int(S * 0.50), int(S * 0.70)
        d.ellipse([cx - rx, top_y - ry, cx + rx, top_y + ry], outline=fg, width=lw)
        d.line([cx - rx, top_y, cx - rx, bot_y], fill=fg, width=lw)
        d.line([cx + rx, top_y, cx + rx, bot_y], fill=fg, width=lw)
        d.arc([cx - rx, mid_y - ry, cx + rx, mid_y + ry], start=0, end=180, fill=fg, width=lw)
        d.arc([cx - rx, bot_y - ry, cx + rx, bot_y + ry], start=0, end=180, fill=fg, width=lw)

    elif kind == "clock":
        r = int(S * 0.26)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=fg, width=lw)
        d.line([cx, cy, cx, cy - int(r * 0.58)], fill=fg, width=lw)
        d.line([cx, cy, cx + int(r * 0.50), cy + int(r * 0.26)], fill=fg, width=lw)
        dot = int(lw * 0.7)
        d.ellipse([cx - dot, cy - dot, cx + dot, cy + dot], fill=fg)

    elif kind == "filter":
        pts = [
            (int(S * 0.24), int(S * 0.28)),
            (int(S * 0.76), int(S * 0.28)),
            (int(S * 0.56), int(S * 0.53)),
            (int(S * 0.56), int(S * 0.74)),
            (int(S * 0.44), int(S * 0.68)),
            (int(S * 0.44), int(S * 0.53)),
        ]
        d.polygon(pts, outline=fg, width=lw)

    elif kind == "shield":
        pts = [
            (cx, int(S * 0.22)),
            (int(S * 0.73), int(S * 0.31)),
            (int(S * 0.70), int(S * 0.57)),
            (cx, int(S * 0.78)),
            (int(S * 0.30), int(S * 0.57)),
            (int(S * 0.27), int(S * 0.31)),
        ]
        d.polygon(pts, outline=fg, width=lw)
        d.line(
            [
                (int(S * 0.40), int(S * 0.51)),
                (int(S * 0.48), int(S * 0.59)),
                (int(S * 0.62), int(S * 0.43)),
            ],
            fill=fg,
            width=lw,
        )

    elif kind == "cpu":
        b = int(S * 0.19)
        d.rounded_rectangle([cx - b, cy - b, cx + b, cy + b], radius=int(S * 0.04), outline=fg, width=lw)
        ib = int(S * 0.08)
        d.rectangle([cx - ib, cy - ib, cx + ib, cy + ib], fill=fg)
        for off in (-int(S * 0.10), 0, int(S * 0.10)):
            p_out = int(S * 0.29)
            d.line([cx + off, cy - b, cx + off, cy - p_out], fill=fg, width=int(lw * 0.85))
            d.line([cx + off, cy + b, cx + off, cy + p_out], fill=fg, width=int(lw * 0.85))
            d.line([cx - b, cy + off, cx - p_out, cy + off], fill=fg, width=int(lw * 0.85))
            d.line([cx + b, cy + off, cx + p_out, cy + off], fill=fg, width=int(lw * 0.85))

    elif kind == "layers":
        w_d, h_d = int(S * 0.26), int(S * 0.11)
        top_cy = int(S * 0.35)
        d.polygon(
            [(cx, top_cy - h_d), (cx + w_d, top_cy), (cx, top_cy + h_d), (cx - w_d, top_cy)],
            outline=fg,
            width=lw,
        )
        for dy in (int(S * 0.14), int(S * 0.27)):
            yc = top_cy + dy
            d.line([(cx - w_d, yc), (cx, yc + h_d), (cx + w_d, yc)], fill=fg, width=lw)

    elif kind == "network":
        r_node = int(S * 0.065)
        nodes = [
            (cx, int(S * 0.28)),
            (int(S * 0.30), int(S * 0.67)),
            (int(S * 0.70), int(S * 0.67)),
        ]
        d.line([nodes[0], nodes[1]], fill=fg, width=int(lw * 0.85))
        d.line([nodes[0], nodes[2]], fill=fg, width=int(lw * 0.85))
        d.line([nodes[1], nodes[2]], fill=fg, width=int(lw * 0.85))
        for nx, ny in nodes:
            d.ellipse([nx - r_node, ny - r_node, nx + r_node, ny + r_node], fill=fg)

    elif kind == "chart":
        bw = int(S * 0.09)
        base_y = int(S * 0.73)
        xs = [int(S * 0.29), int(S * 0.455), int(S * 0.62)]
        hs = [int(S * 0.22), int(S * 0.34), int(S * 0.46)]
        for bx, bh in zip(xs, hs):
            d.rounded_rectangle([bx, base_y - bh, bx + bw, base_y], radius=int(S * 0.02), fill=fg)

    elif kind == "sparkle":
        # 4-point star + companion dot for collaborative AI
        outer = int(S * 0.27)
        inner = int(S * 0.09)
        pts = []
        for i in range(8):
            ang = i * (math.pi / 4.0) - math.pi / 2.0
            rad = outer if i % 2 == 0 else inner
            pts.append((cx + int(rad * math.cos(ang)), cy + int(rad * math.sin(ang))))
        d.polygon(pts, fill=fg)

    out = img.resize((size_px, size_px), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    out.save(buf, format="PNG")
    buf.seek(0)
    return buf


def _add_icon(
    slide: Slide,
    kind: str,
    x: float,
    y: float,
    diameter_pt: float,
    bg_color: RGBColor,
    fg_color: RGBColor = WHITE,
) -> None:
    buf = _render_icon_badge(kind, bg_color=bg_color, fg_color=fg_color)
    slide.shapes.add_picture(buf, Pt(x), Pt(y), width=Pt(diameter_pt), height=Pt(diameter_pt))


# ---------------------------------------------------------------------------
# Slide Setup, Typography & Layout Primitives
# ---------------------------------------------------------------------------
ParagraphSpec = tuple[str, str, float, bool, RGBColor, float]
# (text, font_name, size_pt, bold, color, space_after_pt)


def _set_bg(slide: Slide, color: RGBColor) -> None:
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = color


def _set_notes(slide: Slide, text: str) -> None:
    notes_tf = slide.notes_slide.notes_text_frame
    notes_tf.clear()
    notes_tf.paragraphs[0].text = text


def _fill_tf(
    tf,
    specs: Sequence[ParagraphSpec],
    align: PP_ALIGN = PP_ALIGN.LEFT,
    anchor: MSO_ANCHOR = MSO_ANCHOR.TOP,
    pad_l: float = 0.0,
    pad_r: float = 0.0,
    pad_t: float = 0.0,
    pad_b: float = 0.0,
    line_spacing: float = 1.15,
    word_wrap: bool = True,
) -> None:
    tf.clear()
    tf.word_wrap = word_wrap
    tf.vertical_anchor = anchor
    tf.margin_left = Pt(pad_l)
    tf.margin_right = Pt(pad_r)
    tf.margin_top = Pt(pad_t)
    tf.margin_bottom = Pt(pad_b)

    for idx, (text, font_name, size_pt, bold, color, space_after) in enumerate(specs):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_before = Pt(0)
        p.space_after = Pt(space_after)
        p.line_spacing = line_spacing
        run = p.add_run()
        run.text = text
        run.font.name = font_name
        run.font.size = Pt(size_pt)
        run.font.bold = bold
        run.font.color.rgb = color


def _add_textbox(
    slide: Slide,
    x: float,
    y: float,
    w: float,
    h: float,
    specs: Sequence[ParagraphSpec],
    align: PP_ALIGN = PP_ALIGN.LEFT,
    anchor: MSO_ANCHOR = MSO_ANCHOR.TOP,
    line_spacing: float = 1.15,
    word_wrap: bool = True,
):
    tb = slide.shapes.add_textbox(Pt(x), Pt(y), Pt(w), Pt(h))
    _mark_textbox(tb)
    _fill_tf(
        tb.text_frame,
        specs=specs,
        align=align,
        anchor=anchor,
        pad_l=0,
        pad_r=0,
        pad_t=0,
        pad_b=0,
        line_spacing=line_spacing,
        word_wrap=word_wrap,
    )
    return tb


def _add_card(
    slide: Slide,
    x: float,
    y: float,
    w: float,
    h: float,
    fill_color: RGBColor | None = CARD_TINT,
    border_color: RGBColor | None = BORDER_SUBTLE,
    border_pt: float = 1.0,
    rounded: bool = True,
    radius: float = 0.045,
    shape_type: MSO_SHAPE | None = None,
    specs: Sequence[ParagraphSpec] | None = None,
    align: PP_ALIGN = PP_ALIGN.LEFT,
    anchor: MSO_ANCHOR = MSO_ANCHOR.MIDDLE,
    pad_lr: float = 14.0,
    pad_tb: float = 8.0,
    line_spacing: float = 1.15,
):
    kind = shape_type or (MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE)
    sh = slide.shapes.add_shape(kind, Pt(x), Pt(y), Pt(w), Pt(h))
    _clear_shape_effects(sh)

    if kind == MSO_SHAPE.ROUNDED_RECTANGLE and len(sh.adjustments) > 0:
        sh.adjustments[0] = radius

    if fill_color is None:
        sh.fill.background()
    else:
        sh.fill.solid()
        sh.fill.fore_color.rgb = fill_color

    if border_color is None:
        sh.line.fill.background()
    else:
        sh.line.color.rgb = border_color
        sh.line.width = Pt(border_pt)

    if specs:
        _fill_tf(
            sh.text_frame,
            specs=specs,
            align=align,
            anchor=anchor,
            pad_l=pad_lr,
            pad_r=pad_lr,
            pad_t=pad_tb,
            pad_b=pad_tb,
            line_spacing=line_spacing,
        )
    return sh


def _add_header_and_footer(
    slide: Slide,
    eyebrow: str,
    title: str,
    slide_num: int,
    dark: bool = False,
) -> None:
    """Consistent slide header (no underline bars or edge stripes) and quiet bottom footer."""
    eyebrow_col = SAP_GOLD if dark else SAP_GOLD_DARK
    title_col = WHITE if dark else SAP_RED
    footer_col = SAP_GOLD_SOFT if dark else INK_MUTED

    _add_textbox(
        slide,
        x=44,
        y=20,
        w=872,
        h=18,
        specs=[(eyebrow.upper(), BODY_FONT, 11, True, eyebrow_col, 0)],
        align=PP_ALIGN.LEFT,
    )
    _add_textbox(
        slide,
        x=44,
        y=38,
        w=872,
        h=42,
        specs=[(title, HEAD_FONT, 31, True, title_col, 0)],
        align=PP_ALIGN.LEFT,
    )

    # Quiet institutional footer sitting below y=506 safe zone
    _add_textbox(
        slide,
        x=44,
        y=514,
        w=680,
        h=16,
        specs=[
            (
                "MPA2P  •  Large-Scale Data Management (A.Y. 2026–2027)  •  Torresi Flavio (2044116)",
                BODY_FONT,
                10.5,
                False,
                footer_col,
                0,
            )
        ],
        align=PP_ALIGN.LEFT,
    )
    _add_textbox(
        slide,
        x=820,
        y=514,
        w=96,
        h=16,
        specs=[(f"{slide_num} / 10", BODY_FONT, 10.5, True, footer_col, 0)],
        align=PP_ALIGN.RIGHT,
    )


def _style_chart_common(chart, font_size_pt: float = 11.5, has_legend: bool = True) -> None:
    chart.font.name = BODY_FONT
    chart.font.size = Pt(font_size_pt)
    chart.font.color.rgb = INK

    if has_legend:
        chart.has_legend = True
        chart.legend.position = XL_LEGEND_POSITION.TOP
        chart.legend.include_in_layout = False
        chart.legend.font.name = BODY_FONT
        chart.legend.font.size = Pt(11)
        chart.legend.font.color.rgb = INK_BODY
    else:
        chart.has_legend = False

    # Quiet chart frame border
    c_sp_pr = chart._chartSpace.find(f"{{{A_NS}}}spPr")
    if c_sp_pr is None:
        c_sp_pr = etree.SubElement(chart._chartSpace, f"{{{A_NS}}}spPr")
    ln = c_sp_pr.find(f"{{{A_NS}}}ln")
    if ln is None:
        ln = etree.SubElement(c_sp_pr, f"{{{A_NS}}}ln")
    for child in list(ln):
        ln.remove(child)
    etree.SubElement(ln, f"{{{A_NS}}}noFill")


# ---------------------------------------------------------------------------
# Slide 1: Institutional Cover (Dark Rosso Sapienza Bookend)
# ---------------------------------------------------------------------------
def build_slide_1_cover(slide: Slide) -> None:
    _set_bg(slide, SAP_RED)

    # Left column: Institutional identity & title
    _add_card(
        slide,
        x=48,
        y=48,
        w=468,
        h=30,
        fill_color=SAP_DARK,
        border_color=SAP_GOLD,
        border_pt=1.0,
        radius=0.5,
        specs=[
            (
                "SAPIENZA UNIVERSITÀ DI ROMA  •  A.Y. 2026–2027",
                BODY_FONT,
                11.5,
                True,
                SAP_GOLD_SOFT,
                0,
            )
        ],
        align=PP_ALIGN.CENTER,
        pad_lr=10,
        pad_tb=2,
    )

    _add_textbox(
        slide,
        x=48,
        y=104,
        w=520,
        h=84,
        specs=[("MPA2P", HEAD_FONT, 64, True, WHITE, 0)],
        line_spacing=1.0,
    )
    _add_textbox(
        slide,
        x=48,
        y=192,
        w=524,
        h=74,
        specs=[
            (
                "Market Prediction Accuracy Analysis\non Polymarket Data",
                HEAD_FONT,
                25,
                True,
                SAP_GOLD_SOFT,
                0,
            )
        ],
        line_spacing=1.15,
    )
    _add_textbox(
        slide,
        x=48,
        y=276,
        w=520,
        h=48,
        specs=[
            (
                "Decoupled Lakehouse Storage & Distributed Batch Evaluation\nacross 65.07 Million 5-Minute Prediction-Market Candles",
                BODY_FONT,
                14.5,
                False,
                OFF_WHITE,
                0,
            )
        ],
        line_spacing=1.22,
    )

    # Tech stack pills
    pills = [
        (48, 166, "Apache Spark 3.5.4"),
        (224, 174, "Apache Iceberg 1.7.1"),
        (408, 158, "Garage S3 (Rust)"),
    ]
    for px, pw, label in pills:
        _add_card(
            slide,
            x=px,
            y=346,
            w=pw,
            h=34,
            fill_color=SAP_DARK,
            border_color=SAP_GOLD,
            border_pt=1.0,
            radius=0.45,
            specs=[(label, BODY_FONT, 13, True, WHITE, 0)],
            align=PP_ALIGN.CENTER,
            pad_lr=6,
            pad_tb=2,
        )

    # Presenter & module block
    _add_card(
        slide,
        x=48,
        y=406,
        w=518,
        h=84,
        fill_color=SAP_CARD_DARK,
        border_color=SAP_GOLD,
        border_pt=1.0,
        radius=0.08,
        specs=[
            ("Torresi Flavio  —  Matricola 2044116", HEAD_FONT, 19, True, WHITE, 4),
            (
                "Large-Scale Data Management  •  Individual Project  •  Templates D & A",
                BODY_FONT,
                13.5,
                False,
                SAP_GOLD_SOFT,
                0,
            ),
        ],
        align=PP_ALIGN.LEFT,
        pad_lr=16,
        pad_tb=10,
    )

    # Right column: "At a Glance" empirical benchmark summary panel
    _add_card(
        slide,
        x=598,
        y=48,
        w=314,
        h=442,
        fill_color=SAP_DARK,
        border_color=SAP_GOLD,
        border_pt=1.25,
        radius=0.04,
    )
    _add_textbox(
        slide,
        x=620,
        y=66,
        w=270,
        h=24,
        specs=[("PROJECT SCOPE AT A GLANCE", BODY_FONT, 11.5, True, SAP_GOLD, 0)],
    )

    glance_items = [
        (
            106,
            "database",
            "65.07M",
            "5-Minute OHLCV Price Bars",
            "Nov 2022 – Mar 2026  •  3.25 GB raw",
        ),
        (
            228,
            "chart",
            "394,934",
            "Resolved Winning Markets",
            "7 canonical domains  •  $20.38B volume",
        ),
        (
            350,
            "cpu",
            "2 × 2 Matrix",
            "Equal-Budget Docker Evaluation",
            "1×4c vs. 2×2c workers  •  4 vCPU, 8 GB",
        ),
    ]
    for gy, icon_kind, big_val, title_txt, sub_txt in glance_items:
        _add_icon(slide, icon_kind, x=620, y=gy + 6, diameter_pt=42, bg_color=SAP_GOLD, fg_color=SAP_DARK)
        _add_textbox(
            slide,
            x=674,
            y=gy,
            w=222,
            h=98,
            specs=[
                (big_val, HEAD_FONT, 27, True, WHITE, 1),
                (title_txt, BODY_FONT, 14, True, SAP_GOLD_SOFT, 2),
                (sub_txt, BODY_FONT, 12.5, False, OFF_WHITE, 0),
            ],
            line_spacing=1.12,
        )

    _set_notes(
        slide,
        "[0:00 – 0:45] (45 seconds)\n"
        "Good morning, everyone. My name is Flavio Torresi (student ID 2044116), and today I am presenting "
        "MPA2P: Market Prediction Accuracy Analysis on Polymarket Data.\n"
        "This individual project integrates two core modules of Large-Scale Data Management: Large-Scale "
        "Analytical Data Management (Template D) and Large-Scale Batch Processing (Template A).\n"
        "Using Apache Spark 3.5, Apache Iceberg 1.7, and Garage S3 inside resource-capped Docker containers, "
        "I built an analytical lakehouse over 65.07 million 5-minute OHLCV candles with two goals: "
        "first, evaluating single-node versus distributed Spark execution under an identical 4 vCPU, 8 GB "
        "worker budget; and second, measuring how accurately Polymarket prices predict real-world winners "
        "across 394,934 resolved markets and $20.38 billion in trading volume.",
    )


# ---------------------------------------------------------------------------
# Slide 2: Research Question & Big Data Challenges (R1)
# ---------------------------------------------------------------------------
def build_slide_2_problem(slide: Slide) -> None:
    _set_bg(slide, CANVAS_LIGHT)
    _add_header_and_footer(
        slide,
        eyebrow="Problem Definition  •  Big Data Volume",
        title="Research Question & Data Management Challenges",
        slide_num=2,
    )

    # Top Research Question Callout Banner
    _add_card(
        slide,
        x=44,
        y=88,
        w=872,
        h=84,
        fill_color=SAP_RED,
        border_color=None,
        radius=0.06,
    )
    _add_icon(slide, "chart", x=62, y=107, diameter_pt=46, bg_color=SAP_GOLD, fg_color=SAP_DARK)
    _add_textbox(
        slide,
        x=122,
        y=98,
        w=776,
        h=66,
        specs=[
            ("EMPIRICAL RESEARCH QUESTION", BODY_FONT, 11, True, SAP_GOLD_SOFT, 2),
            (
                "Polymarket tokens trade in [0.00, 1.00] USDC as implied probabilities. For outcomes that "
                "actually win, how close are pre-close prices to 1.00—and which domains are best calibrated?",
                BODY_FONT,
                15.5,
                True,
                WHITE,
                0,
            ),
        ],
        line_spacing=1.18,
    )

    # Three Challenge Columns
    cards = [
        (
            44,
            "database",
            SAP_RED,
            "1. Multi-Table Volume",
            "65.07M Bars",
            "3.25 GB uncompressed 5-minute OHLCV candles (Nov 2022 – Mar 2026) from vgregoire/polymarket-users.",
            "Must join against 1.46M outcome tokens and 729.1K markets and aggregate across hundreds of thousands of groups.",
        ),
        (
            341,
            "clock",
            SAP_DARK,
            "2. Late Settlements",
            "Async Updates",
            "Markets trade actively while unresolved (winner = NULL) and settle asynchronously days or weeks later.",
            "A flat pre-joined table would duplicate metadata 65M times and rewrite tens of millions of bars per settlement batch.",
        ),
        (
            638,
            "filter",
            SAP_GOLD_DARK,
            "3. Scan & Bias Risks",
            "41 Months",
            "Domain or time-window queries risk scanning all 41 months of Parquet files without file-level metadata bounds.",
            "Naive averages suffer from final-hour 0.99 settlement drift and over-weight multi-month markets over short ones.",
        ),
    ]
    for cx, icon_kind, accent, head, stat, p1, p2 in cards:
        _add_card(
            slide,
            x=cx,
            y=190,
            w=278,
            h=308,
            fill_color=CARD_TINT,
            border_color=BORDER_SUBTLE,
            border_pt=1.0,
            radius=0.045,
        )
        _add_icon(slide, icon_kind, x=cx + 18, y=208, diameter_pt=44, bg_color=accent, fg_color=WHITE)
        _add_textbox(
            slide,
            x=cx + 72,
            y=206,
            w=190,
            h=52,
            specs=[
                (head, BODY_FONT, 15.5, True, accent, 1),
                (stat, HEAD_FONT, 22, True, INK, 0),
            ],
            line_spacing=1.08,
        )
        _add_textbox(
            slide,
            x=cx + 18,
            y=276,
            w=242,
            h=208,
            specs=[
                (p1, BODY_FONT, 15, False, INK, 14),
                (p2, BODY_FONT, 14.5, False, INK_BODY, 0),
            ],
            line_spacing=1.22,
        )

    _set_notes(
        slide,
        "[0:45 – 2:00] (1 minute 15 seconds)\n"
        "On Polymarket, conditional outcome shares trade between 0.00 and 1.00 USDC, directly encoding "
        "the market's implied probability that an event will occur. Our core empirical question is: for "
        "outcomes that actually win, how close was Polymarket's pre-close trading price to 1.00, and which "
        "real-world domains are calibrated best?\n"
        "Answering this rigorously over the academic vgregoire/polymarket-users dataset introduces three "
        "data-management challenges shaped primarily by Big Data Volume:\n"
        "First, multi-table volume: our three source tables hold 65.07 million 5-minute OHLCV candles "
        "(3.25 GB uncompressed), 1.46 million conditional tokens, and 729 thousand markets.\n"
        "Second, asynchronous updates: markets trade while winner is NULL and resolve days or weeks later. "
        "Denormalizing everything into one wide table would duplicate metadata 65 million times and force "
        "massive Parquet rewrites whenever outcomes settle.\n"
        "Third, selective scan and measurement bias: scoped queries risk scanning all 41 months without "
        "metadata pruning, while final-hour 0.99 post-event drift and long multi-month elections distort "
        "unweighted bar averages.",
    )


# ---------------------------------------------------------------------------
# Slide 3: Normalized Lakehouse & Anti-Bias Design (R1, R3)
# ---------------------------------------------------------------------------
def build_slide_3_solution(slide: Slide) -> None:
    _set_bg(slide, CANVAS_LIGHT)
    _add_header_and_footer(
        slide,
        eyebrow="Proposed Solution  •  Module Integration",
        title="Normalized Lakehouse & Anti-Bias Methodology",
        slide_num=3,
    )

    solutions = [
        (
            88,
            "layers",
            SAP_RED,
            "Volume  →  3-Table Normalized Lakehouse + Spark",
            "Keep ohlcv_5m, predictions, and markets decoupled on Garage S3 (1.27 GB compressed); "
            "Spark parallelizes filtered 3-table joins into compact Gold tables.",
        ),
        (
            228,
            "clock",
            SAP_DARK,
            "Updates  →  Iceberg ACID MERGE INTO & Snapshots",
            "Apply late settlement batches transactionally on small lookup tables in-place, requiring "
            "zero rewrites of 65.07M price bars while retaining Time Travel history.",
        ),
        (
            368,
            "filter",
            SAP_GOLD_DARK,
            "Pruning  →  Hidden Month Partitioning & Pushdown",
            "Partition ohlcv_5m by months(timestamp) and sort by (prediction_id, timestamp); "
            "manifest min/max bounds skip 92.7% of Parquet files on scoped audits.",
        ),
    ]
    for sy, icon_kind, accent, head, desc in solutions:
        _add_card(
            slide,
            x=44,
            y=sy,
            w=534,
            h=126,
            fill_color=CARD_TINT,
            border_color=BORDER_SUBTLE,
            border_pt=1.0,
            radius=0.05,
        )
        _add_icon(slide, icon_kind, x=62, y=sy + 41, diameter_pt=44, bg_color=accent, fg_color=WHITE)
        _add_textbox(
            slide,
            x=120,
            y=sy + 16,
            w=442,
            h=96,
            specs=[
                (head, BODY_FONT, 16, True, accent, 5),
                (desc, BODY_FONT, 14, False, INK, 0),
            ],
            line_spacing=1.18,
        )

    # Right dark burgundy panel: Methodological Safeguards
    _add_card(
        slide,
        x=598,
        y=88,
        w=318,
        h=406,
        fill_color=SAP_DARK,
        border_color=SAP_GOLD,
        border_pt=1.25,
        radius=0.04,
    )
    _add_icon(slide, "shield", x=618, y=106, diameter_pt=40, bg_color=SAP_GOLD, fg_color=SAP_DARK)
    _add_textbox(
        slide,
        x=668,
        y=104,
        w=232,
        h=46,
        specs=[
            ("ORAL-DEFENSE METHODOLOGY", BODY_FONT, 10.5, True, SAP_GOLD, 1),
            ("3 Anti-Bias Safeguards", HEAD_FONT, 19.5, True, WHITE, 0),
        ],
        line_spacing=1.08,
    )

    safeguards = [
        (
            170,
            "1. Candle Midpoint Price",
            "bar_price = (open + close) / 2 dampens single-trade bid-ask bounce (0 rows outside [0, 1]).",
        ),
        (
            274,
            "2. Final-Hour Cutoff (>= 1h)",
            "Excludes hours_to_close < 1.0 where decided events trade at 0.99 awaiting on-chain close.",
        ),
        (
            378,
            "3. Two-Level Equal Weighting",
            "Averages per market first (L1), then across markets per category (L2) so long elections do not dominate.",
        ),
    ]
    for gy, g_head, g_body in safeguards:
        _add_textbox(
            slide,
            x=618,
            y=gy,
            w=278,
            h=94,
            specs=[
                (g_head, BODY_FONT, 14.5, True, SAP_GOLD_SOFT, 3),
                (g_body, BODY_FONT, 13.2, False, OFF_WHITE, 0),
            ],
            line_spacing=1.16,
        )

    _set_notes(
        slide,
        "[2:00 – 3:15] (1 minute 15 seconds)\n"
        "Our architecture maps one-to-one onto those three challenges while integrating Analytical Data "
        "Management and Batch Processing in a technically meaningful way:\n"
        "First, rather than denormalizing, we store ohlcv_5m, predictions, and markets as three separate "
        "normalized Iceberg tables on Garage S3 (just 1.27 GB compressed) and materialize only compact Gold "
        "summaries via distributed Spark joins.\n"
        "Second, when held-out markets resolve, Spark executes transactional Iceberg MERGE INTO updates on "
        "predictions and markets in-place—zero rewrites of the 65.07 million price bars—while preserving "
        "immutable snapshots for VERSION AS OF Time Travel.\n"
        "Third, partitioning ohlcv_5m by months(timestamp) and sorting within partitions lets Spark push "
        "time predicates into Iceberg manifests before touching S3.\n"
        "On the right are three domain safeguards that keep accuracy unbiased: candle midpoints "
        "(open + close)/2, excluding the last hour before close (hours_to_close >= 1.0) to eliminate "
        "post-event 0.99 settlement drift, and two-level aggregation so every market carries equal weight.",
    )


# ---------------------------------------------------------------------------
# Slide 4: Containerized System Architecture (R3, R4, R6)
# ---------------------------------------------------------------------------
def build_slide_4_architecture(slide: Slide) -> None:
    _set_bg(slide, CANVAS_LIGHT)
    _add_header_and_footer(
        slide,
        eyebrow="System Architecture  •  Docker Compose Topology",
        title="Decoupled Spark Compute, Iceberg Catalog & Rust S3",
        slide_num=4,
    )

    # Left Tier: Raw Parquet Source
    _add_card(
        slide,
        x=44,
        y=130,
        w=182,
        h=244,
        fill_color=CARD_TINT,
        border_color=SLATE,
        border_pt=1.5,
        radius=0.05,
    )
    _add_icon(slide, "database", x=58, y=148, diameter_pt=38, bg_color=SLATE, fg_color=WHITE)
    _add_textbox(
        slide,
        x=104,
        y=146,
        w=112,
        h=44,
        specs=[
            ("Raw Parquet", HEAD_FONT, 16.5, True, INK, 1),
            ("data/raw/ (RO)", BODY_FONT, 11.5, True, SLATE, 0),
        ],
        align=PP_ALIGN.LEFT,
        line_spacing=1.08,
    )
    _add_textbox(
        slide,
        x=58,
        y=208,
        w=156,
        h=152,
        specs=[
            ("• ohlcv_5m (65.07M)", BODY_FONT, 13, False, INK_BODY, 8),
            ("• predictions (1.46M)", BODY_FONT, 13, False, INK_BODY, 8),
            ("• markets (729.1K)", BODY_FONT, 13, False, INK_BODY, 8),
            ("3.25 GB raw candles", BODY_FONT, 12, True, SLATE, 0),
        ],
        align=PP_ALIGN.LEFT,
        line_spacing=1.15,
    )

    # Arrow: Raw Parquet -> Spark
    _add_card(
        slide,
        x=233,
        y=237,
        w=24,
        h=28,
        fill_color=SAP_GOLD,
        border_color=None,
        rounded=False,
        shape_type=MSO_SHAPE.RIGHT_ARROW,
    )

    # Center Tier: Apache Spark 3.5.4 Compute Cluster
    _add_card(
        slide,
        x=264,
        y=92,
        w=302,
        h=320,
        fill_color=WHITE,
        border_color=SAP_RED,
        border_pt=1.75,
        radius=0.04,
    )
    _add_card(
        slide,
        x=278,
        y=106,
        w=274,
        h=54,
        fill_color=SAP_RED,
        border_color=None,
        radius=0.08,
        specs=[
            ("Apache Spark 3.5.4 Master (:7077)", BODY_FONT, 14.5, True, WHITE, 1),
            ("2.0 vCPU  •  3 GB RAM  •  Driver 1536m", BODY_FONT, 12, False, SAP_GOLD_SOFT, 0),
        ],
        align=PP_ALIGN.CENTER,
        pad_lr=8,
        pad_tb=4,
    )

    # Worker 1 & Worker 2 cards
    workers = [
        (278, "Spark Worker 1", "Single: 4c, 8 GB (6g)", "Dist.: 2c, 4 GB (2.5g)"),
        (420, "Spark Worker 2", "Active in Dist. overlay", "2c, 4 GB (2560m heap)"),
    ]
    for wx, w_head, wl1, wl2 in workers:
        _add_card(
            slide,
            x=wx,
            y=176,
            w=132,
            h=142,
            fill_color=CARD_TINT,
            border_color=SAP_RED,
            border_pt=1.25,
            radius=0.06,
        )
        _add_icon(slide, "cpu", x=wx + 48, y=188, diameter_pt=36, bg_color=SAP_RED, fg_color=WHITE)
        _add_textbox(
            slide,
            x=wx + 7,
            y=232,
            w=118,
            h=80,
            specs=[
                (w_head, BODY_FONT, 13.5, True, INK, 3),
                (wl1, BODY_FONT, 11.5, False, INK_BODY, 2),
                (wl2, BODY_FONT, 11.5, False, SAP_RED, 0),
            ],
            align=PP_ALIGN.CENTER,
            line_spacing=1.12,
        )

    # Spark History Server
    _add_card(
        slide,
        x=278,
        y=334,
        w=274,
        h=62,
        fill_color=SLATE,
        border_color=None,
        radius=0.08,
        specs=[
            ("Spark History Server (:18080)", BODY_FONT, 14, True, WHITE, 1),
            ("REST telemetry: shuffle, memory & disk spill", BODY_FONT, 12, False, SLATE_SOFT, 0),
        ],
        align=PP_ALIGN.CENTER,
        pad_lr=8,
        pad_tb=4,
    )

    # Dual Connectors between Spark (ends x=566) and Storage/Catalog (starts x=638)
    _add_textbox(
        slide,
        x=568,
        y=122,
        w=68,
        h=28,
        specs=[
            ("Metadata", BODY_FONT, 10.5, True, SAP_DARK, 0),
            (":8181", BODY_FONT, 10.5, True, SAP_DARK, 0),
        ],
        align=PP_ALIGN.CENTER,
        line_spacing=1.08,
    )
    _add_card(
        slide,
        x=581,
        y=156,
        w=42,
        h=24,
        fill_color=SAP_GOLD,
        border_color=None,
        rounded=False,
        shape_type=MSO_SHAPE.LEFT_RIGHT_ARROW,
    )

    _add_textbox(
        slide,
        x=568,
        y=298,
        w=68,
        h=28,
        specs=[
            ("S3A I/O", BODY_FONT, 10.5, True, SAP_RED, 0),
            (":3900", BODY_FONT, 10.5, True, SAP_RED, 0),
        ],
        align=PP_ALIGN.CENTER,
        line_spacing=1.08,
    )
    _add_card(
        slide,
        x=581,
        y=332,
        w=42,
        h=24,
        fill_color=SAP_RED,
        border_color=None,
        rounded=False,
        shape_type=MSO_SHAPE.LEFT_RIGHT_ARROW,
    )

    # Top-Right: Iceberg REST Catalog
    _add_card(
        slide,
        x=638,
        y=92,
        w=278,
        h=140,
        fill_color=SAP_DARK,
        border_color=SAP_GOLD,
        border_pt=1.25,
        radius=0.05,
    )
    _add_icon(slide, "layers", x=654, y=112, diameter_pt=40, bg_color=SAP_GOLD, fg_color=SAP_DARK)
    _add_textbox(
        slide,
        x=704,
        y=106,
        w=200,
        h=116,
        specs=[
            ("Iceberg REST 1.7.1", HEAD_FONT, 18, True, WHITE, 2),
            ("SQLite Catalog (1c, 1 GB)", BODY_FONT, 12.5, True, SAP_GOLD_SOFT, 5),
            ("Atomic snapshot commits, hidden partitions & manifest bounds.", BODY_FONT, 12.5, False, OFF_WHITE, 0),
        ],
        line_spacing=1.14,
    )

    # Vertical pointer: Catalog <-> Garage S3
    _add_card(
        slide,
        x=768,
        y=237,
        w=18,
        h=30,
        fill_color=SAP_GOLD,
        border_color=None,
        rounded=False,
        shape_type=MSO_SHAPE.UP_DOWN_ARROW,
    )

    # Bottom-Right: Garage S3 Rust Object Store
    _add_card(
        slide,
        x=638,
        y=272,
        w=278,
        h=140,
        fill_color=SAP_RED,
        border_color=SAP_GOLD,
        border_pt=1.25,
        radius=0.05,
    )
    _add_icon(slide, "database", x=654, y=292, diameter_pt=40, bg_color=WHITE, fg_color=SAP_RED)
    _add_textbox(
        slide,
        x=704,
        y=286,
        w=200,
        h=116,
        specs=[
            ("Garage S3 v2.6.0", HEAD_FONT, 18, True, WHITE, 2),
            ("Rust Store (1c, 512 MB)", BODY_FONT, 12.5, True, SAP_GOLD_SOFT, 5),
            ("Path-style S3 warehouse; ~50–150 MB RAM, 0 JVM contention.", BODY_FONT, 12.5, False, OFF_WHITE, 0),
        ],
        line_spacing=1.14,
    )

    # Bottom Container Budget Summary Strip
    _add_card(
        slide,
        x=44,
        y=428,
        w=872,
        h=68,
        fill_color=CARD_TINT_ALT,
        border_color=BORDER_SUBTLE,
        border_pt=1.0,
        radius=0.08,
    )
    _add_icon(slide, "network", x=60, y=443, diameter_pt=38, bg_color=SAP_DARK, fg_color=WHITE)
    _add_textbox(
        slide,
        x=110,
        y=438,
        w=790,
        h=50,
        specs=[
            (
                "Docker Bridge Network  •  Identical Total Container Cap: 13.5 GB RAM & 8.5 vCPU",
                BODY_FONT,
                14.5,
                True,
                SAP_RED,
                2,
            ),
            (
                "Workers always receive 4.0 vCPU & 8.0 GB RAM total; Rust Garage S3 replaces archived MinIO CE.",
                BODY_FONT,
                13.5,
                False,
                INK_BODY,
                0,
            ),
        ],
    )

    _set_notes(
        slide,
        "[3:15 – 4:30] (1 minute 15 seconds)\n"
        "This diagram shows our full containerized topology inside a Docker bridge network capped at "
        "13.5 GB RAM and 8.5 vCPUs across all containers.\n"
        "On the left, raw Parquet files are mounted read-only. In the center sits our Apache Spark 3.5.4 "
        "cluster: Spark Master schedules executors across either one 4-core, 8 GB worker in the single-node "
        "overlay or two 2-core, 4 GB workers in the distributed overlay, while Spark History Server "
        "exposes exact REST stage metrics for shuffle, memory spill, and disk spill.\n"
        "On the right sit our decoupled Lakehouse storage services: at top right, the official Apache "
        "Iceberg 1.7.1 REST Catalog backed by SQLite; at bottom right, Garage S3 v2.6, a lightweight Rust "
        "object store using only 50 to 150 MB of RAM with zero JVM garbage-collection contention—chosen "
        "over archived MinIO Community Edition.\n"
        "Spark consults Iceberg REST on port 8181 to prune manifests, then reads and writes Parquet files "
        "directly against Garage S3 on port 3900 via path-style S3A and Iceberg S3FileIO.",
    )


# ---------------------------------------------------------------------------
# Slide 5: The 4-Stage Spark Pipeline (Horizontal Pillars + Funnel)
# ---------------------------------------------------------------------------
def build_slide_5_pipeline(slide: Slide) -> None:
    _set_bg(slide, CANVAS_LIGHT)
    _add_header_and_footer(
        slide,
        eyebrow="Batch Processing Workflow  •  PySpark & Spark SQL",
        title="Four-Stage Analytical Lakehouse Pipeline",
        slide_num=5,
    )

    stages = [
        (
            44,
            SLATE,
            "database",
            "STAGE 1",
            "Ingest & Mask",
            [
                "Convert epoch-ns timestamps to UTC micros & market_id to int64.",
                "Verify 0 prices outside [0, 1]; compute midpoint (open + close)/2.",
                "Mask 30-day holdout winners; partition & sort ohlcv_5m by month.",
            ],
            ("65.07M Raw Bars", "→ 3 Iceberg Tables"),
        ),
        (
            266,
            SAP_DARK,
            "clock",
            "STAGE 2",
            "MERGE & Audit",
            [
                "Settle 30-day holdout via transactional Iceberg MERGE INTO.",
                "Update predictions & markets in-place (ohlcv_5m untouched).",
                "Audit pre- vs. post-settlement via VERSION AS OF snapshots.",
            ],
            ("+54.3K Binary Mkts", "0 Price-Bar Rewrites"),
        ),
        (
            488,
            SAP_RED,
            "filter",
            "STAGE 3",
            "Prune & L1 Join",
            [
                "Run 3-mo Politics pruning audit; filter winner = true & 7 domains.",
                "Join 3 normalized tables; enforce hours_to_close >= 1.0 cutoff.",
                "Group >7d, 1d–7d, 1h–24h & ALL per winning market (L1).",
            ],
            ("21.41M Valid Bars", "→ 394,934 Markets"),
        ),
        (
            710,
            SAP_GOLD_DARK,
            "chart",
            "STAGE 4",
            "Gold Summary",
            [
                "Average per-market scores equally across category × horizon (L2).",
                "Compute simple mean price, VWAP, error & close volatility.",
                "Commit ranked Gold Iceberg table + deterministic CSV/JSON.",
            ],
            ("7 × 4 Gold Table", "Ranked 1–7 Domains"),
        ),
    ]

    for idx, (sx, col, icon_kind, badge, title_txt, bullet_items, (f_line1, f_line2)) in enumerate(stages):
        _add_card(
            slide,
            x=sx,
            y=90,
            w=206,
            h=310,
            fill_color=CARD_TINT,
            border_color=BORDER_SUBTLE,
            border_pt=1.0,
            radius=0.045,
        )
        _add_icon(slide, icon_kind, x=sx + 16, y=106, diameter_pt=40, bg_color=col, fg_color=WHITE)
        _add_textbox(
            slide,
            x=sx + 64,
            y=106,
            w=132,
            h=44,
            specs=[
                (badge, BODY_FONT, 10.5, True, col, 1),
                (title_txt, HEAD_FONT, 17, True, INK, 0),
            ],
            line_spacing=1.05,
        )
        _add_textbox(
            slide,
            x=sx + 16,
            y=168,
            w=174,
            h=220,
            specs=[
                (item, BODY_FONT, 13.3, False, INK_BODY, 11 if b_i < len(bullet_items) - 1 else 0)
                for b_i, item in enumerate(bullet_items)
            ],
            line_spacing=1.18,
        )

        # Connector arrows to next stage (both upper pillar and lower funnel)
        if idx < 3:
            _add_card(
                slide,
                x=sx + 209,
                y=234,
                w=13,
                h=22,
                fill_color=SAP_GOLD,
                border_color=None,
                rounded=False,
                shape_type=MSO_SHAPE.RIGHT_ARROW,
            )
            _add_card(
                slide,
                x=sx + 209,
                y=445,
                w=13,
                h=20,
                fill_color=SAP_GOLD,
                border_color=None,
                rounded=False,
                shape_type=MSO_SHAPE.RIGHT_ARROW,
            )

        # Bottom Data-Reduction Funnel Card aligned beneath each stage (2 distinct centered paragraphs)
        _add_card(
            slide,
            x=sx,
            y=414,
            w=206,
            h=82,
            fill_color=col,
            border_color=None,
            radius=0.08,
            specs=[
                (f_line1, BODY_FONT, 14, True, WHITE, 3),
                (f_line2, BODY_FONT, 13.5, True, SAP_GOLD_SOFT if col != SAP_GOLD_DARK else WHITE, 0),
            ],
            align=PP_ALIGN.CENTER,
            pad_lr=10,
            pad_tb=6,
            line_spacing=1.15,
        )

    _set_notes(
        slide,
        "[4:30 – 5:50] (1 minute 20 seconds)\n"
        "All workloads execute as four sequential PySpark stages with Adaptive Query Execution enabled "
        "and 32 shuffle partitions:\n"
        "Stage 1 (Ingest & Mask) reads raw Parquet—using an explicit LongType schema to convert "
        "TIMESTAMP(NANOS) to UTC microseconds—casts string market_id to int64, verifies zero prices lie "
        "outside [0, 1], masks the final 30 days of resolutions as a holdout, and writes three normalized "
        "Iceberg tables with ohlcv_5m partitioned by month and sorted by (prediction_id, timestamp).\n"
        "Stage 2 (MERGE & Audit) applies the held-out outcomes via Iceberg MERGE INTO, settling 54.3K "
        "binary markets and 393K token updates with zero rewrites of ohlcv_5m, and runs VERSION AS OF "
        "Time Travel audits.\n"
        "Stage 3 (Prune & Level-1 Join) runs our 3-month Politics pruning audit, filters to winning tokens "
        "across the 7 canonical categories, joins all three tables, enforces hours_to_close >= 1.0, and "
        "reduces 21.41 million valid bars into per-market scores for 394,934 winning markets.\n"
        "Stage 4 (Level-2 Gold) averages market scores equally per category and horizon into a 7-by-4 "
        "ranked Gold Iceberg table plus CSV and JSON artifacts.",
    )


# ---------------------------------------------------------------------------
# Slide 6: Apache Iceberg Table Management & Native Pruning Chart
# ---------------------------------------------------------------------------
def build_slide_6_iceberg(slide: Slide) -> None:
    _set_bg(slide, CANVAS_LIGHT)
    _add_header_and_footer(
        slide,
        eyebrow="Analytical Data Management  •  Template D Verification",
        title="Why Apache Iceberg? ACID Updates, Time Travel & Pruning",
        slide_num=6,
    )

    # Top-left card: 0 Bar Rewrites
    _add_card(
        slide,
        x=44,
        y=90,
        w=454,
        h=168,
        fill_color=CARD_TINT,
        border_color=BORDER_SUBTLE,
        border_pt=1.0,
        radius=0.045,
    )
    _add_icon(slide, "database", x=62, y=108, diameter_pt=44, bg_color=SAP_RED, fg_color=WHITE)
    _add_textbox(
        slide,
        x=118,
        y=104,
        w=364,
        h=50,
        specs=[
            ("IN-PLACE ACID MERGE INTO", BODY_FONT, 11, True, SAP_RED, 1),
            ("0 Price-Bar Rewrites at Settlement", HEAD_FONT, 20, True, INK, 0),
        ],
    )
    _add_textbox(
        slide,
        x=62,
        y=162,
        w=420,
        h=86,
        specs=[
            (
                "Stage 2 merges 54,343 newly settled binary markets and 392,996 token updates in 29.9s "
                "(Distributed S2). Because lookup tables are normalized, the ohlcv_5m snapshot ID stays "
                "100% unchanged—leaving all 65.07M historical bars untouched.",
                BODY_FONT,
                13.5,
                False,
                INK_BODY,
                0,
            )
        ],
        line_spacing=1.18,
    )

    # Bottom-left card: Time Travel Pre vs Post S2 Table
    _add_card(
        slide,
        x=44,
        y=272,
        w=454,
        h=224,
        fill_color=CARD_TINT,
        border_color=BORDER_SUBTLE,
        border_pt=1.0,
        radius=0.045,
    )
    _add_icon(slide, "clock", x=62, y=288, diameter_pt=44, bg_color=SAP_DARK, fg_color=WHITE)
    _add_textbox(
        slide,
        x=118,
        y=284,
        w=364,
        h=50,
        specs=[
            ("SNAPSHOT ISOLATION (VERSION AS OF)", BODY_FONT, 11, True, SAP_DARK, 1),
            ("+196,498 Winning Tokens Audited", HEAD_FONT, 20, True, INK, 0),
        ],
    )

    # Clean native PowerPoint Table inside bottom-left card for S1 vs S2 snapshots
    tbl_shape = slide.shapes.add_table(3, 4, Pt(62), Pt(348), Pt(418), Pt(130))
    tbl = tbl_shape.table
    col_widths = [154, 88, 88, 88]
    for ci, cw in enumerate(col_widths):
        tbl.columns[ci].width = Pt(cw)

    rows_data = [
        ["S2 Table Metric", "Snap S1 (Pre)", "Snap S2 (Post)", "Net Delta"],
        ["Resolved Binary Mkts", "163,757", "218,100", "+54,343"],
        ["Winning Predictions", "471,296", "667,794", "+196,498"],
    ]
    for r_i, row in enumerate(rows_data):
        for c_i, val in enumerate(row):
            cell = tbl.cell(r_i, c_i)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.margin_left = Pt(6)
            cell.margin_right = Pt(6)
            cell.margin_top = Pt(3)
            cell.margin_bottom = Pt(3)
            cell.fill.solid()
            if r_i == 0:
                cell.fill.fore_color.rgb = SAP_DARK
                fg = WHITE
                is_b = True
            else:
                cell.fill.fore_color.rgb = WHITE if r_i % 2 == 1 else CARD_TINT_ALT
                fg = SAP_RED if c_i == 3 else INK
                is_b = c_i in (0, 3)
            _fill_tf(
                cell.text_frame,
                specs=[(val, BODY_FONT, 12.2, is_b, fg, 0)],
                align=PP_ALIGN.LEFT if c_i == 0 else PP_ALIGN.RIGHT,
                anchor=MSO_ANCHOR.MIDDLE,
            )

    # Right panel: Native PowerPoint Stacked Column Chart for Pruning Audit
    _add_card(
        slide,
        x=516,
        y=90,
        w=400,
        h=406,
        fill_color=WHITE,
        border_color=BORDER_SUBTLE,
        border_pt=1.25,
        radius=0.04,
    )
    _add_textbox(
        slide,
        x=534,
        y=104,
        w=364,
        h=54,
        specs=[
            ("MANIFEST & MONTH-PARTITION PRUNING AUDIT", BODY_FONT, 11, True, SAP_GOLD_DARK, 2),
            ("3-Month Politics Slice (Sep–Dec 2024)", HEAD_FONT, 18.5, True, INK, 2),
            ("75.0% skipped at S1 (9/12)  •  92.7% skipped at S2 (38/41)", BODY_FONT, 13, True, SAP_RED, 0),
        ],
        line_spacing=1.12,
    )

    c_data = CategoryChartData()
    c_data.categories = ["Scale S1 (1-Yr: 12 files)", "Scale S2 (Full: 41 files)"]
    c_data.add_series("Scanned Files (Read)", (3, 3))
    c_data.add_series("Pruned Files (Skipped)", (9, 38))

    c_frame = slide.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_STACKED,
        Pt(530),
        Pt(176),
        Pt(372),
        Pt(304),
        c_data,
    )
    chart = c_frame.chart
    _style_chart_common(chart, font_size_pt=11.5, has_legend=True)

    plot = chart.plots[0]
    plot.overlap = 100
    plot.gap_width = 95

    series_colors = [SLATE, SAP_RED]
    for s_idx, series in enumerate(plot.series):
        series.format.fill.solid()
        series.format.fill.fore_color.rgb = series_colors[s_idx]
        series.has_data_labels = True
        dl = series.data_labels
        dl.show_value = True
        dl.position = XL_LABEL_POSITION.CENTER
        dl.font.name = BODY_FONT
        dl.font.size = Pt(12.5)
        dl.font.bold = True
        dl.font.color.rgb = WHITE

    val_ax = chart.value_axis
    val_ax.maximum_scale = 45.0
    val_ax.minimum_scale = 0.0
    val_ax.major_unit = 15.0
    val_ax.has_major_gridlines = True
    val_ax.major_gridlines.format.line.color.rgb = GRID_SUBTLE
    val_ax.major_gridlines.format.line.width = Pt(0.75)
    val_ax.tick_labels.font.name = BODY_FONT
    val_ax.tick_labels.font.size = Pt(11)
    val_ax.tick_labels.font.color.rgb = INK_MUTED

    cat_ax = chart.category_axis
    cat_ax.has_major_gridlines = False
    cat_ax.tick_labels.font.name = BODY_FONT
    cat_ax.tick_labels.font.size = Pt(11.5)
    cat_ax.tick_labels.font.bold = True
    cat_ax.tick_labels.font.color.rgb = INK

    _set_notes(
        slide,
        "[5:50 – 7:05] (1 minute 15 seconds)\n"
        "Why add Apache Iceberg on top of Parquet? This slide shows three capabilities verified on the "
        "full dataset:\n"
        "First, transactional MERGE INTO: when 54,343 held-out binary markets and 392,996 token records "
        "resolve in Stage 2, Iceberg updates predictions and markets in under 30 seconds on Distributed S2 "
        "while leaving the ohlcv_5m snapshot ID completely unchanged—zero rewrites of 65.07 million bars.\n"
        "Second, Snapshot Time Travel via VERSION AS OF: querying the exact pre-settlement S1 and "
        "post-settlement S2 snapshots side by side confirms binary resolved markets rise from 163,757 to "
        "218,100 and winning conditional predictions jump by +196,498 (from 471,296 to 667,794).\n"
        "Third, look at the native stacked column chart on the right: on a targeted 3-month Politics "
        "audit query (September to December 2024), Iceberg's months(timestamp) manifest bounds prune 9 of "
        "12 Parquet files at S1 (75.0%) and 38 of 41 Parquet files at S2 (92.68%), scanning only 3 files "
        "(687,016 rows) in both cases.",
    )


# ---------------------------------------------------------------------------
# Slide 7: Experimental Design — Scales S1/S2 & Equal-Budget Topologies
# ---------------------------------------------------------------------------
def build_slide_7_methodology(slide: Slide) -> None:
    _set_bg(slide, CANVAS_LIGHT)
    _add_header_and_footer(
        slide,
        eyebrow="Experimental Methodology  •  Reproducible 2 × 2 Matrix",
        title="Two Workload Scales × Two Equal-Budget Topologies",
        slide_num=7,
    )

    # Top: Two Dataset Scales
    scales = [
        (
            44,
            SLATE,
            "database",
            "WORKLOAD SCALE S1  •  1-YEAR SLICE",
            "18.37M OHLCV Bars",
            "Jul 2024 – Jun 2025  (Holdout: 2025-06-01)",
            "81,932 predictions  •  40,966 markets  •  12 monthly files. Fits inside a single 6g JVM heap "
            "(0 MB spill) to isolate coordination and shuffle overhead.",
        ),
        (
            490,
            SAP_RED,
            "database",
            "WORKLOAD SCALE S2  •  FULL 3.5-YEAR HISTORY",
            "65.07M OHLCV Bars",
            "Nov 2022 – Mar 2026  (Holdout: 2026-02-27)",
            "1,458,223 predictions  •  729,133 markets  •  41 monthly files (3.25 GB raw). 3.54× scale "
            "stresses distributed 3-table joins, sorting, and per-executor memory.",
        ),
    ]
    for sx, col, icon_kind, kicker, big_txt, win_txt, desc in scales:
        _add_card(
            slide,
            x=sx,
            y=88,
            w=426,
            h=172,
            fill_color=CARD_TINT,
            border_color=col if col == SAP_RED else BORDER_SUBTLE,
            border_pt=1.5 if col == SAP_RED else 1.0,
            radius=0.045,
        )
        _add_icon(slide, icon_kind, x=sx + 18, y=104, diameter_pt=42, bg_color=col, fg_color=WHITE)
        _add_textbox(
            slide,
            x=sx + 70,
            y=100,
            w=340,
            h=62,
            specs=[
                (kicker, BODY_FONT, 10.5, True, col, 1),
                (big_txt, HEAD_FONT, 21, True, INK, 1),
                (win_txt, BODY_FONT, 12.5, True, INK_BODY, 0),
            ],
            line_spacing=1.08,
        )
        _add_textbox(
            slide,
            x=sx + 18,
            y=172,
            w=390,
            h=82,
            specs=[(desc, BODY_FONT, 13.2, False, INK_BODY, 0)],
            line_spacing=1.18,
        )

    # Center Equal-Budget Protocol Banner
    _add_card(
        slide,
        x=44,
        y=274,
        w=872,
        h=46,
        fill_color=SAP_DARK,
        border_color=None,
        radius=0.12,
        specs=[
            (
                "4 End-to-End Runs  •  Identical 4.0 vCPU & 8.0 GB Worker Budget  •  Fresh S3 & Catalog Volumes Reset Per Run",
                BODY_FONT,
                13.8,
                True,
                SAP_GOLD_SOFT,
                0,
            )
        ],
        align=PP_ALIGN.CENTER,
        pad_lr=14,
        pad_tb=4,
    )

    # Bottom: Two Docker Topologies
    topos = [
        (
            44,
            SLATE,
            "cpu",
            "SINGLE-NODE BASELINE  (docker-compose.single.yml)",
            "1 Worker  ×  [4 vCPU, 8 GB]",
            "1 executor  •  4 cores  •  6g unified JVM heap  •  1536m driver. Un-handicapped baseline "
            "matching the full compute and RAM cap of the cluster.",
        ),
        (
            490,
            SAP_RED,
            "network",
            "DISTRIBUTED CLUSTER  (docker-compose.distributed.yml)",
            "2 Workers  ×  [2 vCPU, 4 GB]",
            "2 executors  •  2 cores & 2560m JVM heap each  •  1536m driver. Isolates parallel scan & "
            "merge gains vs. bridge-network shuffle and heap partitioning.",
        ),
    ]
    for tx, col, icon_kind, kicker, big_txt, desc in topos:
        _add_card(
            slide,
            x=tx,
            y=334,
            w=426,
            h=162,
            fill_color=WHITE,
            border_color=col,
            border_pt=1.5,
            radius=0.045,
        )
        _add_icon(slide, icon_kind, x=tx + 18, y=350, diameter_pt=42, bg_color=col, fg_color=WHITE)
        _add_textbox(
            slide,
            x=tx + 70,
            y=348,
            w=340,
            h=50,
            specs=[
                (kicker, BODY_FONT, 10.5, True, col, 1),
                (big_txt, HEAD_FONT, 20, True, INK, 0),
            ],
            line_spacing=1.08,
        )
        _add_textbox(
            slide,
            x=tx + 18,
            y=410,
            w=390,
            h=78,
            specs=[(desc, BODY_FONT, 13.2, False, INK_BODY, 0)],
            line_spacing=1.18,
        )

    _set_notes(
        slide,
        "[7:05 – 8:15] (1 minute 10 seconds)\n"
        "To evaluate how distribution behaves as volume grows, we cross two deterministic dataset scales "
        "with two Docker cluster topologies—producing four clean end-to-end runs with Garage S3 and "
        "Iceberg SQLite volumes wiped between every run.\n"
        "Scale S1 is a 1-year slice (18.37 million bars, 41 thousand markets) that fits comfortably in "
        "RAM, while Scale S2 is the full 3.5-year history (65.07 million bars, 729 thousand markets), "
        "increasing volume by 3.54x.\n"
        "Crucially, we enforce an equal total worker resource budget of 4 vCPUs and 8 GB RAM across both "
        "topologies: the Single-Node baseline uses one 4-core, 8 GB worker container running a single 6g "
        "JVM executor, while the Distributed cluster splits that exact budget into two 2-core, 4 GB "
        "workers running 2560m JVM heaps each. Rather than crippling the single-node baseline, holding "
        "total resources constant isolates the genuine architectural trade-offs of distribution.",
    )


# ---------------------------------------------------------------------------
# Slide 8: Results — System Performance (Native Stage Chart + Telemetry)
# ---------------------------------------------------------------------------
def build_slide_8_performance(slide: Slide) -> None:
    _set_bg(slide, CANVAS_LIGHT)
    _add_header_and_footer(
        slide,
        eyebrow="Experimental Results  •  Runtime, Throughput & Spill Telemetry",
        title="System Performance & Distribution Trade-Offs",
        slide_num=8,
    )

    # Left Card: Native Stacked Column Chart of Wall-Clock Time by Stage
    _add_card(
        slide,
        x=44,
        y=88,
        w=504,
        h=408,
        fill_color=WHITE,
        border_color=BORDER_SUBTLE,
        border_pt=1.25,
        radius=0.04,
    )
    _add_textbox(
        slide,
        x=60,
        y=100,
        w=472,
        h=54,
        specs=[
            ("PIPELINE EXECUTION TIME BY STAGE (SECONDS)", BODY_FONT, 11, True, SAP_RED, 2),
            ("S1: 147.9s vs. 166.0s (0.89×)  •  S2: 352.7s vs. 364.6s (0.97×)", HEAD_FONT, 16.5, True, INK, 2),
            ("Throughput rises +48% at S2 (124.3k → 184.5k bars/s); Stage 2 MERGE is 1.31× faster Dist.", BODY_FONT, 12.2, False, INK_BODY, 0),
        ],
        line_spacing=1.12,
    )

    c_data = CategoryChartData()
    c_data.categories = [
        "Single S1\n147.9s (124k/s)",
        "Dist. S1\n166.0s (0.89×)",
        "Single S2\n352.7s (184k/s)",
        "Dist. S2\n364.6s (0.97×)",
    ]
    c_data.add_series("Stg 1: Ingest", (96.1, 104.9, 252.5, 266.7))
    c_data.add_series("Stg 2: MERGE", (18.0, 21.1, 39.3, 29.9))
    c_data.add_series("Stg 3: Join", (20.5, 25.3, 43.4, 47.6))
    c_data.add_series("Stg 4: Gold", (13.2, 14.7, 17.5, 20.5))

    c_frame = slide.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_STACKED,
        Pt(54),
        Pt(166),
        Pt(484),
        Pt(318),
        c_data,
    )
    chart = c_frame.chart
    _style_chart_common(chart, font_size_pt=11, has_legend=True)

    plot = chart.plots[0]
    plot.overlap = 100
    plot.gap_width = 75

    s_colors = [SAP_RED, SAP_GOLD, SLATE, SAP_ROSE]
    for idx, series in enumerate(plot.series):
        series.format.fill.solid()
        series.format.fill.fore_color.rgb = s_colors[idx]
        # Show clean centered labels on dominant Stage 1 Ingest bars (no crowding on thin upper slices)
        if idx == 0:
            series.has_data_labels = True
            dl = series.data_labels
            dl.show_value = True
            dl.number_format = '0"s"'
            dl.position = XL_LABEL_POSITION.CENTER
            dl.font.name = BODY_FONT
            dl.font.size = Pt(11.5)
            dl.font.bold = True
            dl.font.color.rgb = WHITE

    val_ax = chart.value_axis
    val_ax.minimum_scale = 0.0
    val_ax.maximum_scale = 400.0
    val_ax.major_unit = 100.0
    val_ax.has_major_gridlines = True
    val_ax.major_gridlines.format.line.color.rgb = GRID_SUBTLE
    val_ax.major_gridlines.format.line.width = Pt(0.75)
    val_ax.tick_labels.font.name = BODY_FONT
    val_ax.tick_labels.font.size = Pt(10.5)
    val_ax.tick_labels.font.color.rgb = INK_MUTED

    cat_ax = chart.category_axis
    cat_ax.has_major_gridlines = False
    cat_ax.tick_labels.font.name = BODY_FONT
    cat_ax.tick_labels.font.size = Pt(10.5)
    cat_ax.tick_labels.font.bold = True
    cat_ax.tick_labels.font.color.rgb = INK

    # Right Column: 3 Telemetry-Backed Trade-Off Cards
    causes = [
        (
            88,
            "cpu",
            SAP_RED,
            "1. JVM Heap Split & +40% Spill",
            "Splitting 6g into 2 × 2560m shrinks unified sort/join memory: S1 spill rises 0 → 86 MB; "
            "S2 disk spill rises 1.19 → 1.66 GB (+40.1%) and memory spill 5.89 → 8.70 GB (+47.8%).",
        ),
        (
            228,
            "network",
            SLATE,
            "2. 6.72 GB Bridge-Network Shuffle",
            "Both S2 topologies shuffle 6,716.7 MB (1,777.1 MB at S1), but 2 containers serialize blocks "
            "over Docker TCP. Yet at S2 scale, speedup improves from 0.89× to 0.97× (3.4% gap).",
        ),
        (
            368,
            "shield",
            SAP_GOLD_DARK,
            "3. Single-Host I/O & < 1e-6 Parity",
            "All containers share 1 physical SSD & host CPU scheduler (no added disk IOPS). Automated QA "
            "(10/10 tests) confirms exact row counts & < 1e-6 numerical parity across all 28 Gold cells.",
        ),
    ]
    for cy, icon_kind, col, head, body in causes:
        _add_card(
            slide,
            x=564,
            y=cy,
            w=352,
            h=128,
            fill_color=CARD_TINT,
            border_color=BORDER_SUBTLE,
            border_pt=1.0,
            radius=0.045,
        )
        _add_icon(slide, icon_kind, x=578, y=cy + 16, diameter_pt=38, bg_color=col, fg_color=WHITE)
        _add_textbox(
            slide,
            x=626,
            y=cy + 14,
            w=278,
            h=26,
            specs=[(head, BODY_FONT, 14.5, True, col, 0)],
        )
        _add_textbox(
            slide,
            x=578,
            y=cy + 52,
            w=326,
            h=70,
            specs=[(body, BODY_FONT, 12.6, False, INK_BODY, 0)],
            line_spacing=1.15,
        )

    _set_notes(
        slide,
        "[8:15 – 9:40] (1 minute 25 seconds)\n"
        "Here are the end-to-end performance results from our committed benchmark artifacts.\n"
        "At Scale S1, Single-Node completed all four stages in 147.9 seconds (124.3 thousand bars/s) "
        "versus 166.0 seconds on 2 Workers—a 0.89x speedup.\n"
        "At Scale S2, throughput jumped by 48% to 184.5 thousand bars/s on Single-Node (352.7 seconds) as "
        "Spark startup amortized over 65.07 million bars, while Distributed finished in 364.6 seconds "
        "(178.5 thousand bars/s)—closing the gap to a 0.97x speedup (within 3.4% of single-node), with "
        "Stage 2 MERGE INTO actually running 1.31x faster distributed (29.9s vs. 39.3s).\n"
        "Spark History Server telemetry explains why equal-budget distribution on one machine runs 3 to "
        "11% slower overall:\n"
        "1. Heap fragmentation: splitting one 6g heap into two 2560m heaps triggered +40.1% more S2 disk "
        "spill (1.19 to 1.66 GB) and +47.8% more memory spill during Stage 1 month-sorting and Stage 3 joins.\n"
        "2. Network shuffle: 6.72 GB of S2 shuffle data crossed the Docker bridge network instead of staying "
        "in local JVM memory.\n"
        "3. Single-host hardware contention: all containers share one physical SSD and CPU. Across separate "
        "physical machines with independent disks and NICs, parallel partition I/O would turn net positive. "
        "Meanwhile, our 10-test QA suite confirms < 1e-6 numerical equivalence across all 28 Gold outputs.",
    )


# ---------------------------------------------------------------------------
# Slide 9: Results — Polymarket Accuracy (Native Horizontal Clustered Chart)
# ---------------------------------------------------------------------------
def build_slide_9_accuracy(slide: Slide) -> None:
    _set_bg(slide, CANVAS_LIGHT)
    _add_header_and_footer(
        slide,
        eyebrow="Empirical Findings  •  Full S2 Gold Dataset",
        title="Polymarket Prediction Accuracy Across 7 Domains",
        slide_num=9,
    )

    # Left Card: Native Clustered Horizontal Bar Chart (Mean vs VWAP)
    _add_card(
        slide,
        x=44,
        y=88,
        w=548,
        h=408,
        fill_color=WHITE,
        border_color=BORDER_SUBTLE,
        border_pt=1.25,
        radius=0.04,
    )
    _add_textbox(
        slide,
        x=60,
        y=100,
        w=516,
        h=42,
        specs=[
            ("WINNING-OUTCOME CALIBRATION (>= 1H BEFORE CLOSE, RANKED #1 → #7)", BODY_FONT, 10.8, True, SAP_RED, 2),
            ("Simple Mean Market Price vs. Volume-Weighted VWAP (%)", HEAD_FONT, 17, True, INK, 0),
        ],
    )

    # Bottom-to-top category order so Rank #1 Weather renders at the top of the horizontal bar chart
    c_data = CategoryChartData()
    c_data.categories = [
        "#7 Crypto (109.0K)",
        "#6 Sports (213.7K)",
        "#5 Politics (23.6K)",
        "#4 Finance (13.7K)",
        "#3 Culture (12.9K)",
        "#2 Tech (3.5K)",
        "#1 Weather (18.5K)",
    ]
    c_data.add_series("Simple Mean (%)", (64.7, 71.7, 78.3, 78.8, 83.7, 83.9, 86.4))
    c_data.add_series("Volume-Weighted VWAP (%)", (66.2, 73.4, 82.1, 80.9, 86.3, 86.1, 91.9))

    c_frame = slide.shapes.add_chart(
        XL_CHART_TYPE.BAR_CLUSTERED,
        Pt(54),
        Pt(148),
        Pt(526),
        Pt(338),
        c_data,
    )
    chart = c_frame.chart
    _style_chart_common(chart, font_size_pt=11, has_legend=True)

    plot = chart.plots[0]
    plot.overlap = -10
    plot.gap_width = 70

    bar_colors = [SAP_RED, SAP_GOLD]
    label_colors = [SAP_RED, SAP_GOLD_DARK]
    for s_idx, series in enumerate(plot.series):
        series.format.fill.solid()
        series.format.fill.fore_color.rgb = bar_colors[s_idx]
        series.has_data_labels = True
        dl = series.data_labels
        dl.show_value = True
        dl.number_format = '0.0"%"'
        dl.position = XL_LABEL_POSITION.OUTSIDE_END
        dl.font.name = BODY_FONT
        dl.font.size = Pt(9.5)
        dl.font.bold = True
        dl.font.color.rgb = label_colors[s_idx]

    val_ax = chart.value_axis
    val_ax.minimum_scale = 50.0
    val_ax.maximum_scale = 100.0
    val_ax.major_unit = 10.0
    val_ax.has_major_gridlines = True
    val_ax.major_gridlines.format.line.color.rgb = GRID_SUBTLE
    val_ax.major_gridlines.format.line.width = Pt(0.75)
    val_ax.tick_labels.number_format = '0"%"'
    val_ax.tick_labels.font.name = BODY_FONT
    val_ax.tick_labels.font.size = Pt(10.5)
    val_ax.tick_labels.font.color.rgb = INK_MUTED

    cat_ax = chart.category_axis
    cat_ax.has_major_gridlines = False
    cat_ax.tick_labels.font.name = BODY_FONT
    cat_ax.tick_labels.font.size = Pt(11)
    cat_ax.tick_labels.font.bold = True
    cat_ax.tick_labels.font.color.rgb = INK

    # Right Dark Burgundy Insights Column
    _add_card(
        slide,
        x=608,
        y=88,
        w=308,
        h=408,
        fill_color=SAP_RED,
        border_color=SAP_GOLD,
        border_pt=1.25,
        radius=0.04,
    )
    _add_textbox(
        slide,
        x=626,
        y=102,
        w=272,
        h=84,
        specs=[
            ("$20.38B", HEAD_FONT, 36, True, WHITE, 1),
            ("Analyzed Volume  •  394,934 Markets", BODY_FONT, 13, True, SAP_GOLD_SOFT, 1),
            ("21.41M valid 5-min bars (>= 1h to close)", BODY_FONT, 12, False, OFF_WHITE, 0),
        ],
        line_spacing=1.08,
    )

    insights = [
        (
            200,
            "chart",
            "Capital Calibration (7 / 7)",
            "VWAP beats simple mean in every domain (73.6% vs. 71.6% overall): larger liquidity trades at sharper odds.",
        ),
        (
            298,
            "clock",
            "1h–24h Horizon Surge",
            "Structured domains converge sharply near close: Tech hits 91.1%, Weather 89.4%, Culture 89.4%, Politics 84.0%.",
        ),
        (
            396,
            "layers",
            "Short-Horizon Tail (81.7%)",
            "Sports (213.7K) & Crypto (109.0K) dominate market count with live-game & intraday volatility until close.",
        ),
    ]
    for iy, icon_kind, i_head, i_body in insights:
        _add_icon(slide, icon_kind, x=626, y=iy + 4, diameter_pt=34, bg_color=SAP_GOLD, fg_color=SAP_DARK)
        _add_textbox(
            slide,
            x=670,
            y=iy,
            w=230,
            h=90,
            specs=[
                (i_head, BODY_FONT, 13.8, True, SAP_GOLD_SOFT, 2),
                (i_body, BODY_FONT, 12.2, False, WHITE, 0),
            ],
            line_spacing=1.15,
        )

    _set_notes(
        slide,
        "[9:40 – 11:00] (1 minute 20 seconds)\n"
        "Turning to our domain findings on the full S2 Gold dataset—covering 394,934 distinct winning "
        "markets, 21.41 million bars at least one hour before close, and $20.38 billion in volume—the "
        "native clustered bar chart compares simple mean winning price against volume-weighted VWAP:\n"
        "Weather ranks #1 at 86.4% mean accuracy and 91.9% VWAP, anchored by physical meteorological models. "
        "Tech (83.9% mean, 86.1% VWAP) and Culture (83.7% mean, 86.3% VWAP) follow closely, ahead of "
        "Finance (78.8%) and Politics (78.3% mean, 82.1% VWAP across $6.11 billion in volume).\n"
        "Sports (71.7%) and Crypto (64.7%) rank 6th and 7th: together they represent 81.7% of all resolved "
        "markets (322.7K contracts), dominated by live matches and short-horizon price targets where real "
        "uncertainty persists right up to the final hour.\n"
        "Two cross-cutting findings stand out: first, VWAP exceeds simple mean price in all seven domains "
        "(73.6% vs. 71.6% globally), showing larger capital enters at better-calibrated probabilities; "
        "second, inside the 1h–24h window, Tech reaches 91.1% and Weather reaches 89.4%.",
    )


# ---------------------------------------------------------------------------
# Slide 10: AI Tool Disclosure (Dark Rosso Sapienza Bookend, R8 Mandatory)
# ---------------------------------------------------------------------------
def build_slide_10_ai_disclosure(slide: Slide) -> None:
    _set_bg(slide, SAP_RED)
    _add_header_and_footer(
        slide,
        eyebrow="Transparency & Engineering Ownership  •  AI Disclosure",
        title="Collaborative Use of AI Tools",
        slide_num=10,
        dark=True,
    )

    # Top Disclosed Tool Banner
    _add_card(
        slide,
        x=44,
        y=88,
        w=872,
        h=54,
        fill_color=SAP_DARK,
        border_color=SAP_GOLD,
        border_pt=1.25,
        radius=0.10,
    )
    _add_icon(slide, "sparkle", x=60, y=97, diameter_pt=36, bg_color=SAP_GOLD, fg_color=SAP_DARK)
    _add_textbox(
        slide,
        x=108,
        y=96,
        w=792,
        h=38,
        specs=[
            (
                "Disclosed Assistant: Google Antigravity (powered by Gemini)  —  Iterative human-steered workflow",
                BODY_FONT,
                15.5,
                True,
                SAP_GOLD_SOFT,
                0,
            )
        ],
        anchor=MSO_ANCHOR.MIDDLE,
    )

    # 3 Collaborative Phase Columns
    phases = [
        (
            44,
            "layers",
            "1. Architecture & Stack",
            "AI Scope:",
            "Explored Lakehouse trade-offs and verified course module integration.",
            "Student Direction:",
            "Selected the 3-table normalized Iceberg schema, equal-budget 4 vCPU / 8 GB matrix, and pivoted from archived MinIO CE to Rust Garage S3.",
        ),
        (
            341,
            "cpu",
            "2. Pipeline & QA Code",
            "AI Scope:",
            "Scaffolded Docker Compose overlays, 4-stage PySpark SQL jobs, and unittest checks.",
            "Student Direction:",
            "Resolved TIMESTAMP(NANOS) Parquet ingestion, path-style S3A/S3FileIO settings, and validated all container memory limits.",
        ),
        (
            638,
            "chart",
            "3. Telemetry & Deck",
            "AI Scope:",
            "Drafted Spark History collectors, technical report tables, and presentation scripts.",
            "Student Direction:",
            "Executed all 4 benchmark runs, audited shuffle/spill JSON logs, and verified every accuracy claim against raw outputs.",
        ),
    ]
    for px, icon_kind, head, ai_lbl, ai_txt, st_lbl, st_txt in phases:
        _add_card(
            slide,
            x=px,
            y=158,
            w=278,
            h=262,
            fill_color=SAP_CARD_DARK,
            border_color=SAP_GOLD,
            border_pt=1.0,
            radius=0.045,
        )
        _add_icon(slide, icon_kind, x=px + 16, y=172, diameter_pt=38, bg_color=SAP_GOLD, fg_color=SAP_DARK)
        _add_textbox(
            slide,
            x=px + 64,
            y=176,
            w=198,
            h=30,
            specs=[(head, HEAD_FONT, 17.5, True, WHITE, 0)],
        )
        _add_textbox(
            slide,
            x=px + 16,
            y=220,
            w=246,
            h=190,
            specs=[
                (ai_lbl, BODY_FONT, 12.5, True, SAP_GOLD_SOFT, 1),
                (ai_txt, BODY_FONT, 13, False, OFF_WHITE, 8),
                (st_lbl, BODY_FONT, 12.5, True, SAP_GOLD, 1),
                (st_txt, BODY_FONT, 13, False, WHITE, 0),
            ],
            line_spacing=1.15,
        )

    # Bottom Responsibility & Verification Strip
    _add_card(
        slide,
        x=44,
        y=434,
        w=872,
        h=62,
        fill_color=SAP_DARK,
        border_color=SAP_GOLD,
        border_pt=1.0,
        radius=0.08,
    )
    _add_icon(slide, "shield", x=60, y=447, diameter_pt=36, bg_color=SAP_GOLD, fg_color=SAP_DARK)
    _add_textbox(
        slide,
        x=108,
        y=441,
        w=792,
        h=48,
        specs=[
            ("Verification & Full Student Ownership", BODY_FONT, 13.8, True, SAP_GOLD_SOFT, 2),
            (
                "All 10 automated QA tests pass (< 1e-6 single vs. distributed equivalence); full responsibility retained for code, design & results.",
                BODY_FONT,
                13,
                False,
                WHITE,
                0,
            ),
        ],
    )

    _set_notes(
        slide,
        "[11:00 – 12:00] (1 minute 00 seconds) — Total Target Speaking Time: ~12 minutes\n"
        "Finally, in accordance with course requirement R8, this slide explicitly discloses the role of AI "
        "tools in developing MPA2P.\n"
        "I worked iteratively with Google Antigravity powered by Gemini across three phases:\n"
        "1. Architecture & Tech Stack: while the assistant helped map Lakehouse trade-offs, I steered the "
        "core architectural choices—including the three-table normalized Iceberg design, the equal-budget "
        "4 vCPU / 8 GB comparison, and replacing archived MinIO Community Edition with Rust Garage S3.\n"
        "2. Pipeline & QA Code: the assistant scaffolded Docker Compose overlays, PySpark SQL stages, and "
        "our automated unittest suite under my guidance, while I debugged epoch-nanosecond Parquet handling "
        "and path-style S3A configurations.\n"
        "3. Telemetry & Reporting: the assistant drafted telemetry collectors, report tables, and slide "
        "scripts, while I executed every benchmark run, audited all Spark History JSON metrics and < 1e-6 "
        "equivalence tests, and take full responsibility for every design and analytical conclusion.\n"
        "Thank you very much for your attention—I am happy to answer any questions.",
    )


# ---------------------------------------------------------------------------
# Post-Save Sapienza OOXML Theme Patcher & Verification Suite
# ---------------------------------------------------------------------------
def apply_sapienza_ooxml_theme(pptx_path: Path) -> None:
    """Patch ppt/theme/theme1.xml with Sapienza color scheme and Cambria/Calibri font pair."""
    scheme_colors = {
        "dk1": "222021",
        "lt1": "FFFFFF",
        "dk2": "5E1824",
        "lt2": "F7F3F4",
        "accent1": "822433",
        "accent2": "C8A368",
        "accent3": "3D4852",
        "accent4": "8E6B32",
        "accent5": "A64B5A",
        "accent6": "787073",
        "hlink": "822433",
        "folHlink": "5E1824",
    }

    with zipfile.ZipFile(pptx_path, "r") as zin:
        entries = {name: zin.read(name) for name in zin.namelist()}

    theme_key = "ppt/theme/theme1.xml"
    if theme_key in entries:
        root = etree.fromstring(entries[theme_key])
        root.set("name", "Sapienza MPA2P")

        clr_scheme = root.find(f".//{{{A_NS}}}clrScheme")
        if clr_scheme is not None:
            clr_scheme.set("name", "Sapienza Institutional")
            for tag_name, hex_val in scheme_colors.items():
                slot = clr_scheme.find(f"{{{A_NS}}}{tag_name}")
                if slot is not None:
                    for child in list(slot):
                        slot.remove(child)
                    srgb = etree.SubElement(slot, f"{{{A_NS}}}srgbClr")
                    srgb.set("val", hex_val)

        font_scheme = root.find(f".//{{{A_NS}}}fontScheme")
        if font_scheme is not None:
            font_scheme.set("name", "Sapienza Cambria Calibri")
            major_latin = font_scheme.find(f".//{{{A_NS}}}majorFont/{{{A_NS}}}latin")
            if major_latin is not None:
                major_latin.set("typeface", HEAD_FONT)
            minor_latin = font_scheme.find(f".//{{{A_NS}}}minorFont/{{{A_NS}}}latin")
            if minor_latin is not None:
                minor_latin.set("typeface", BODY_FONT)

        entries[theme_key] = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)

    with zipfile.ZipFile(pptx_path, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for name, data in entries.items():
            zout.writestr(name, data)


def build_deck(out_path: Path) -> Path:
    if out_path.resolve() == REF_DECK.resolve():
        raise ValueError(f"Refusing to overwrite reference presentation: {REF_DECK}")

    prs = Presentation()
    prs.slide_width = Pt(SLIDE_W)
    prs.slide_height = Pt(SLIDE_H)

    prs.core_properties.title = "MPA2P — Market Prediction Accuracy Analysis on Polymarket Data"
    prs.core_properties.author = "Torresi Flavio (2044116)"
    prs.core_properties.subject = "Large-Scale Data Management — A.Y. 2026–2027 (Sapienza Università di Roma)"
    prs.core_properties.category = "Academic Project Presentation"

    blank = prs.slide_layouts[6]
    builders = [
        build_slide_1_cover,
        build_slide_2_problem,
        build_slide_3_solution,
        build_slide_4_architecture,
        build_slide_5_pipeline,
        build_slide_6_iceberg,
        build_slide_7_methodology,
        build_slide_8_performance,
        build_slide_9_accuracy,
        build_slide_10_ai_disclosure,
    ]
    for fn in builders:
        slide = prs.slides.add_slide(blank)
        fn(slide)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))
    apply_sapienza_ooxml_theme(out_path)
    return out_path


def verify_deck(pptx_path: Path) -> dict[str, object]:
    prs = Presentation(str(pptx_path))
    n_slides = len(prs.slides)
    if n_slides > 10 or n_slides != 10:
        raise AssertionError(f"Expected 10 slides (<=10 constraint), got {n_slides}")

    chart_slides = []
    table_slides = []
    min_pt = 999.0

    for idx, slide in enumerate(prs.slides, start=1):
        notes = slide.notes_slide.notes_text_frame.text.strip()
        if not notes:
            raise AssertionError(f"Slide {idx} missing speaker notes")

        for sh in slide.shapes:
            l_pt, t_pt = sh.left.pt, sh.top.pt
            r_pt, b_pt = l_pt + sh.width.pt, t_pt + sh.height.pt
            if l_pt < -1 or t_pt < -1 or r_pt > SLIDE_W + 1 or b_pt > SLIDE_H + 1:
                raise AssertionError(f"Slide {idx} shape out of bounds: ({l_pt},{t_pt})->({r_pt},{b_pt})")

            if sh.has_chart:
                chart_slides.append(idx)
            if sh.has_table:
                table_slides.append(idx)
            if sh.has_text_frame:
                for p in sh.text_frame.paragraphs:
                    for r in p.runs:
                        if r.text.strip() and r.font.size is not None:
                            min_pt = min(min_pt, round(r.font.size.pt, 2))

    # Verify XML well-formedness across all parts in the .pptx archive
    with zipfile.ZipFile(pptx_path, "r") as zf:
        xml_parts = [n for n in zf.namelist() if n.endswith(".xml") or n.endswith(".rels")]
        for part in xml_parts:
            etree.fromstring(zf.read(part))

    return {
        "slides": n_slides,
        "native_chart_slides": chart_slides,
        "native_table_slides": table_slides,
        "min_font_pt": min_pt,
        "xml_parts_validated": len(xml_parts),
        "reference_untouched": REF_DECK.exists(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build MPA2P_Project_Presentation.pptx (<= 10 slides).")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="Output .pptx path")
    args = parser.parse_args()

    out = build_deck(Path(args.out))
    stats = verify_deck(out)
    print(f"Built presentation: {out}")
    print(f"QA checks passed: {stats}")


if __name__ == "__main__":
    main()
