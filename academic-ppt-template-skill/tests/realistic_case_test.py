#!/usr/bin/env python3
"""Prepared-then-reviewed synthetic cross-template stress case for the actual CLI.

The fixture is SYNTHETIC RESEARCH-TYPE STRESS CASE material only.  It is not an
organizer case, scientific evidence, an agent baseline comparison, or a score.

``prepare`` creates eight source slides, a distinct target template, a real PDF,
bitmaps, and an evidence-rich specification, then renders ONLY the source deck.
It deliberately stops with every migration source_review pending so the Agent
can inspect the returned source images.  ``run`` refuses to invoke the pipeline
until those reviews are marked reviewed/agent.  It then invokes the identical
run_pipeline command twice with one absolute 900-second deadline and checks real
mechanical reuse without changing the specification or attempting final review.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER
from pptx.util import Inches, Pt
from reportlab.pdfgen import canvas


SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL_ROOT / "scripts"
RUN_PIPELINE = SCRIPTS / "run_pipeline.py"
RENDER_DECK = SCRIPTS / "render_deck.py"
LABEL = "SYNTHETIC RESEARCH-TYPE STRESS CASE"
CASE_ID = "synthetic-cross-template-a-to-b-research-stress-v1"
PDF_NAME = "synthetic_research_source.pdf"
SOURCE_A_NAME = "source_deck_A.pptx"
TARGET_B_NAME = "target_template_B.pptx"
DRAWNQ_NAME = "synthetic_drawnq_workflow.png"
DATASET_NAME = "synthetic_dataset_design.png"
BUDGET_SECONDS = 900
SLIDE_COUNT = 8
DURATIONS = [20, 45, 45, 50, 45, 45, 40, 30]
EXPECTED_DURATION = sum(DURATIONS)
REVIEWED = {"reviewed": True, "reviewer": "agent", "source_supported": True}
SEMANTIC_REVIEW = {"status": "reviewed", "reviewer": "agent", "claim_supported": True}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise TypeError(f"Expected a JSON object: {path}")
    return value


def sha256_file(path: Path) -> str:
    import hashlib

    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalized(text: str) -> str:
    return "".join(unicodedata.normalize("NFKC", text).casefold().split())


def execute(command: list[str | Path], timeout: float) -> dict[str, Any]:
    """Execute a real command and retain its real status and measured seconds."""

    actual = [str(item) for item in command]
    started = time.monotonic()
    environment = dict(os.environ)
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    try:
        completed = subprocess.run(
            actual,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=max(1.0, timeout),
            env=environment,
            check=False,
        )
        return {
            "command": actual,
            "returncode": completed.returncode,
            "elapsed_seconds": round(time.monotonic() - started, 3),
            "stdout": completed.stdout[-12000:],
            "stderr": completed.stderr[-12000:],
        }
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {
            "command": actual,
            "returncode": None,
            "elapsed_seconds": round(time.monotonic() - started, 3),
            "stdout": getattr(exc, "stdout", "") or "",
            "stderr": f"{type(exc).__name__}: {exc}",
            "error": f"{type(exc).__name__}: {exc}",
        }


def require_command_ok(record: dict[str, Any], stage: str) -> None:
    if record.get("returncode") != 0:
        raise RuntimeError(
            f"{stage} failed with returncode={record.get('returncode')}\n"
            f"command={record.get('command')}\nstdout={record.get('stdout')}\nstderr={record.get('stderr')}"
        )


def stdout_json(record: dict[str, Any]) -> dict[str, Any]:
    lines = [line for line in str(record.get("stdout", "")).splitlines() if line.strip()]
    if not lines:
        raise ValueError(f"Command emitted no JSON status line: {record.get('command')}")
    value = json.loads(lines[-1])
    if not isinstance(value, dict):
        raise TypeError("Command JSON status line is not an object")
    return value


# Every line below is intentionally ASCII and is placed verbatim on its stated
# reportlab page.  The same strings are used for ordinary and per-point quotes.
PDF_PAGES: list[dict[str, Any]] = [
    {
        "title": "Fixture scope and disclosure",
        "lines": [
            "All values and methods are fabricated interface fixtures, not scientific conclusions.",
            "This is not an official case, an organizer artifact, or a benchmark score.",
            "No empirical claim is made; the material exercises citation and rendering checks.",
        ],
    },
    {
        "title": "Research question, dataset, and method",
        "lines": [
            "Research question: Does DrawnQ change the synthetic score across three conditions?",
            "Dataset: conditions C0, C1, and C2 contain eight paired synthetic records each.",
            "Method: DrawnQ applies a frozen two-stage synthetic transform before scoring.",
            "The generated dataset contains no external observations or human participants.",
        ],
    },
    {
        "title": "DrawnQ workflow and generated dataset",
        "lines": [
            "DrawnQ stage 1 normalizes each synthetic input; stage 2 applies the scoring rule.",
            "Dataset construction uses only generated values and contains no external observations.",
            "The bitmap workflow is an illustrative drawing, not an empirical systems diagram.",
        ],
    },
    {
        "title": "Synthetic results for native chart verification",
        "lines": [
            "Result C0: the synthetic score is 40.0 units.",
            "Result C1: the synthetic score is 41.2 units.",
            "Result C2: the synthetic score is 42.0 units.",
            "The endpoint increase from C0 to C2 is 2.0 units.",
        ],
    },
    {
        "title": "Synthetic results table",
        "lines": [
            "Table row C0 records 40.0 units with n = 8.",
            "Table row C1 records 41.2 units with n = 8.",
            "Table row C2 records 42.0 units with n = 8.",
            "All table cells are invented solely for native table verification.",
        ],
    },
    {
        "title": "Transparent arithmetic",
        "lines": [
            "Computed endpoint change: 42.0 - 40.0 = 2.0 units.",
            "Computed relative endpoint change: 2.0 / 40.0 * 100 = 5.0 percent.",
            "These calculations transform only the displayed synthetic endpoint values.",
        ],
    },
    {
        "title": "Limitations and uncertainty",
        "lines": [
            "Limitation: three aggregate synthetic conditions do not establish significance or causality.",
            "Uncertainty: no confidence interval or inferential test is defined for this fixture.",
            "External validity is not evaluated and cannot be inferred from this stress material.",
        ],
    },
    {
        "title": "Fixture-bounded conclusion",
        "lines": [
            "Conclusion: within this synthetic fixture only, C2 is 2.0 units above C0.",
            "Reuse scope: mechanics only, not a benchmark score or agent baseline comparison.",
            "Final slide-image and semantic reviews remain necessary after mechanical execution.",
        ],
    },
]


def make_pdf(path: Path) -> None:
    """Create a real eight-page research-style PDF with extractable quotes."""

    path.parent.mkdir(parents=True, exist_ok=True)
    document = canvas.Canvas(str(path), pagesize=(612, 792), pageCompression=1)
    document.setTitle(LABEL)
    document.setAuthor("Synthetic fixture generator; no scientific authorship claim")
    for page_number, page in enumerate(PDF_PAGES, start=1):
        document.setFillColorRGB(0.08, 0.16, 0.27)
        document.setFont("Helvetica-Bold", 10)
        document.drawString(42, 758, LABEL)
        document.setFont("Helvetica", 9)
        document.drawRightString(570, 758, f"SYNTHETIC PAGE {page_number} / {len(PDF_PAGES)}")
        document.setStrokeColorRGB(0.16, 0.42, 0.62)
        document.setLineWidth(1.5)
        document.line(42, 744, 570, 744)
        document.setFillColorRGB(0.06, 0.10, 0.16)
        document.setFont("Helvetica-Bold", 16)
        title = str(page["title"])
        if document.stringWidth(title, "Helvetica-Bold", 16) > 520:
            raise ValueError(f"PDF title is too wide: {title}")
        document.drawString(42, 712, title)
        document.setFont("Helvetica", 11)
        for line_index, line in enumerate(page["lines"]):
            if document.stringWidth(line, "Helvetica", 11) > 518:
                raise ValueError(f"Quote would be clipped on PDF page {page_number}: {line}")
            y = 660 - line_index * 46
            document.setFillColorRGB(0.12, 0.18, 0.24)
            document.drawString(48, y, line)
            document.setStrokeColorRGB(0.78, 0.84, 0.89)
            document.line(48, y - 13, 564, y - 13)

        # Simple vector drawings make the source research-like without adding
        # any unregistered scientific claim or depending on complex plotting.
        document.setStrokeColorRGB(0.18, 0.42, 0.64)
        document.setFillColorRGB(0.91, 0.95, 0.98)
        if page_number == 2:
            for index, x in enumerate((135, 306, 477)):
                document.roundRect(x - 58, 180, 116, 100, 8, stroke=1, fill=1)
                document.setFillColorRGB(0.08, 0.16, 0.27)
                document.setFont("Helvetica-Bold", 13)
                document.drawCentredString(x, 250, f"C{index}")
                document.setFont("Helvetica", 10)
                document.drawCentredString(x, 220, "8 paired records")
                document.drawCentredString(x, 200, "SYNTHETIC")
                document.setFillColorRGB(0.91, 0.95, 0.98)
        elif page_number == 3:
            for x, caption in ((95, "Input"), (260, "Normalize"), (425, "Score")):
                document.roundRect(x, 190, 105, 66, 6, stroke=1, fill=1)
                document.setFillColorRGB(0.08, 0.16, 0.27)
                document.setFont("Helvetica-Bold", 11)
                document.drawCentredString(x + 52, 218, caption)
                document.setFillColorRGB(0.91, 0.95, 0.98)
            document.setStrokeColorRGB(0.18, 0.42, 0.64)
            document.line(200, 223, 250, 223)
            document.line(365, 223, 415, 223)
        elif page_number == 4:
            values = [40.0, 41.2, 42.0]
            points = []
            for index, value in enumerate(values):
                x = 150 + index * 155
                y = 155 + (value - 40.0) * 45
                points.append((x, y))
                document.circle(x, y, 5, stroke=1, fill=1)
                document.setFillColorRGB(0.08, 0.16, 0.27)
                document.setFont("Helvetica", 10)
                document.drawCentredString(x, y + 15, f"{value:.1f}")
                document.drawCentredString(x, 115, f"C{index}")
                document.setFillColorRGB(0.91, 0.95, 0.98)
            document.setStrokeColorRGB(0.18, 0.42, 0.64)
            for first, second in zip(points, points[1:]):
                document.line(first[0], first[1], second[0], second[1])
        else:
            document.roundRect(90, 170, 432, 90, 8, stroke=1, fill=1)
            document.setFillColorRGB(0.08, 0.16, 0.27)
            document.setFont("Helvetica-Bold", 12)
            document.drawCentredString(306, 211, "SYNTHETIC ILLUSTRATION - NOT EVIDENCE")
        document.setFillColorRGB(0.30, 0.34, 0.38)
        document.setFont("Helvetica-Oblique", 9)
        document.drawString(42, 48, "Fabricated stress material; do not cite as research.")
        document.showPage()
    document.save()


def load_font(size: int, bold: bool = False) -> Any:
    candidates = ["DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf", "Arial.ttf"]
    for candidate in candidates:
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            continue
    return ImageFont.load_default()


def make_bitmaps(input_dir: Path) -> None:
    """Create two labelled synthetic bitmap assets used by source deck A."""

    navy = "#17324D"
    blue = "#3278A8"
    pale = "#EAF3F8"
    gray = "#536471"
    for kind, filename in (("drawnq", DRAWNQ_NAME), ("dataset", DATASET_NAME)):
        image = Image.new("RGB", (1600, 900), "white")
        draw = ImageDraw.Draw(image)
        title_font = load_font(42, True)
        label_font = load_font(27, True)
        body_font = load_font(25)
        small_font = load_font(20)
        draw.text((55, 32), LABEL, fill=navy, font=label_font)
        if kind == "drawnq":
            draw.text((55, 92), "DrawnQ: fabricated two-stage workflow", fill=navy, font=title_font)
            boxes = [(95, 275, 420, 540), (590, 275, 915, 540), (1085, 275, 1410, 540)]
            captions = [("Input", "Generated records"), ("Normalize", "Frozen transform"), ("Score", "Synthetic units")]
            for box, (heading, detail) in zip(boxes, captions):
                draw.rounded_rectangle(box, radius=22, fill=pale, outline=blue, width=5)
                cx = (box[0] + box[2]) // 2
                draw.text((cx, 340), heading, fill=navy, font=label_font, anchor="mm")
                draw.text((cx, 420), detail, fill=gray, font=body_font, anchor="mm")
                draw.text((cx, 475), "NOT EMPIRICAL", fill=gray, font=small_font, anchor="mm")
            for start, end in ((420, 590), (915, 1085)):
                draw.line((start + 25, 408, end - 25, 408), fill=blue, width=8)
                draw.polygon([(end - 25, 390), (end - 25, 426), (end + 3, 408)], fill=blue)
        else:
            draw.text((55, 92), "Generated paired dataset design", fill=navy, font=title_font)
            draw.line((180, 700, 1410, 700), fill=navy, width=4)
            draw.line((180, 210, 180, 700), fill=navy, width=4)
            for condition in range(3):
                x = 420 + condition * 360
                draw.text((x, 745), f"C{condition}", fill=navy, font=label_font, anchor="mm")
                for record in range(8):
                    angle = record * math.pi / 4
                    dx = int(72 * math.cos(angle))
                    y = 600 - record * 38 - condition * 24
                    draw.ellipse((x + dx - 10, y - 10, x + dx + 10, y + 10), fill=blue)
                draw.text((x, 185), "8 synthetic pairs", fill=gray, font=body_font, anchor="mm")
            # Place the axis name above the y-axis with a visible left margin;
            # centering a long label at x=80 can clip its first character.
            draw.text((55, 196), "Synthetic score", fill=gray, font=body_font, anchor="ls")
        draw.line((55, 825, 1545, 825), fill="#A8BAC7", width=2)
        draw.text((55, 843), "SYNTHETIC bitmap only; no observations, inference, or official result.", fill=gray, font=small_font)
        image.save(input_dir / filename, format="PNG")


SOURCE_TITLES = [
    LABEL,
    "SYNTHETIC STRESS | Research question and method",
    "SYNTHETIC STRESS | DrawnQ workflow",
    "SYNTHETIC STRESS | Native chart results",
    "SYNTHETIC STRESS | Native results table",
    "SYNTHETIC STRESS | Calculation and robustness",
    "SYNTHETIC STRESS | Limitations",
    "SYNTHETIC STRESS | Conclusion",
]

BODY_QUOTES: dict[int, list[str]] = {
    2: PDF_PAGES[1]["lines"][:3],
    3: PDF_PAGES[2]["lines"][:2],
    4: PDF_PAGES[3]["lines"][:4],
    5: PDF_PAGES[4]["lines"][:3],
    6: PDF_PAGES[5]["lines"][:2],
    7: PDF_PAGES[6]["lines"][:3],
    8: [PDF_PAGES[7]["lines"][0]],
}


def set_source_body(slide: Any, lines: list[str]) -> None:
    body = slide.placeholders[1]
    body.text_frame.clear()
    body.text_frame.word_wrap = True
    for index, line in enumerate(lines):
        paragraph = body.text_frame.paragraphs[0] if index == 0 else body.text_frame.add_paragraph()
        paragraph.text = line
        paragraph.space_after = Pt(15)
        for run in paragraph.runs:
            run.font.size = Pt(20)
            run.font.color.rgb = RGBColor(23, 50, 77)


def add_source_label(slide: Any) -> None:
    label = slide.shapes.add_textbox(Inches(0.65), Inches(7.10), Inches(12.0), Inches(0.20))
    label.name = "SyntheticLabel"
    label.text_frame.text = LABEL
    for paragraph in label.text_frame.paragraphs:
        for run in paragraph.runs:
            run.font.size = Pt(9)
            run.font.color.rgb = RGBColor(83, 100, 113)


def make_presentations(input_dir: Path) -> None:
    """Create source A with eight real slides and an empty distinct target B."""

    source = Presentation()
    source.slide_width = Inches(13.333333)
    source.slide_height = Inches(7.5)
    source.slide_masters[0].name = "SYNTHETIC SOURCE A MASTER"
    for index, layout in enumerate(source.slide_layouts):
        layout.name = {0: "A Cover", 1: "A Research Content"}.get(index, f"A Layout {index}")
    source.core_properties.title = f"{LABEL} - SOURCE A"
    source.core_properties.subject = "Synthetic source deck; not a scientific or official case"

    for number in range(1, SLIDE_COUNT + 1):
        slide = source.slides.add_slide(source.slide_layouts[0] if number == 1 else source.slide_layouts[1])
        slide.shapes.title.text = SOURCE_TITLES[number - 1]
        for paragraph in slide.shapes.title.text_frame.paragraphs:
            for run in paragraph.runs:
                run.font.size = Pt(28 if number > 1 else 30)
                run.font.color.rgb = RGBColor(23, 50, 77)
        if number == 1:
            slide.placeholders[1].text = "Cross-template A to B migration fixture; no scientific conclusion or official score."
        else:
            set_source_body(slide, BODY_QUOTES[number])
        if number in {3, 6}:
            body = slide.placeholders[1]
            body.width = Inches(4.6)
            bitmap = input_dir / (DRAWNQ_NAME if number == 3 else DATASET_NAME)
            slide.shapes.add_picture(str(bitmap), Inches(5.65), Inches(1.55), width=Inches(6.95), height=Inches(3.91))
        elif number == 4:
            body = slide.placeholders[1]
            body.width = Inches(4.3)
            data = CategoryChartData()
            data.categories = ["C0", "C1", "C2"]
            data.add_series("Synthetic score", [40.0, 41.2, 42.0])
            chart = slide.shapes.add_chart(
                XL_CHART_TYPE.LINE,
                Inches(5.35), Inches(1.55), Inches(7.1), Inches(4.55), data,
            ).chart
            chart.has_legend = False
        elif number == 5:
            body = slide.placeholders[1]
            body.width = Inches(4.3)
            frame = slide.shapes.add_table(4, 3, Inches(5.15), Inches(1.65), Inches(7.25), Inches(3.3))
            table = frame.table
            values = [
                ["Condition", "Synthetic score", "n"],
                ["C0", "40.0", "8"],
                ["C1", "41.2", "8"],
                ["C2", "42.0", "8"],
            ]
            for row_index, row in enumerate(values):
                for column_index, value in enumerate(row):
                    table.cell(row_index, column_index).text = value
        slide.notes_slide.notes_text_frame.text = (
            f"{LABEL}\nSource slide {number}. Agent must inspect this rendered source page before migration review."
        )
        add_source_label(slide)
    source.save(input_dir / SOURCE_A_NAME)

    target = Presentation()
    target.slide_width = Inches(13.333333)
    target.slide_height = Inches(7.5)
    target.slide_masters[0].name = "SYNTHETIC TARGET B MASTER"
    for index, layout in enumerate(target.slide_layouts):
        layout.name = {0: "B Cover", 1: "B Research Content"}.get(index, f"B Layout {index}")
    target.core_properties.title = f"{LABEL} - DISTINCT TARGET B"
    target.core_properties.subject = "Distinct target layout and master names for synthetic migration"
    target.save(input_dir / TARGET_B_NAME)


def evidence_entry(claim_id: str, claim: str, page: int) -> dict[str, Any]:
    return {
        "claim_id": claim_id,
        "claim": claim,
        "source_file": PDF_NAME,
        "page": page,
        "quote": claim,
        "support_type": "direct",
        "semantic_review": dict(SEMANTIC_REVIEW),
    }


def claims_for_slide(number: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    bullets = []
    evidence = []
    for index, quote in enumerate(BODY_QUOTES.get(number, [])):
        claim_id = f"S{number}C{index + 1}"
        bullets.append({"text": quote, "claim_ids": [claim_id]})
        evidence.append(evidence_entry(claim_id, quote, number))
    return bullets, evidence


def source_picture_id(slide: Any) -> int:
    pictures = [shape for shape in slide.shapes if shape.shape_type == MSO_SHAPE_TYPE.PICTURE]
    if len(pictures) != 1:
        raise AssertionError(f"Expected exactly one source picture, found {len(pictures)}")
    return int(pictures[0].shape_id)


def pending_source_review(slide: Any, slide_number: int) -> dict[str, Any]:
    """Inventoried decisions are prefilled, but visual attestation stays pending."""

    objects = []
    for shape in slide.shapes:
        if shape.is_placeholder and shape.placeholder_format.type in {
            PP_PLACEHOLDER.TITLE,
            PP_PLACEHOLDER.CENTER_TITLE,
            PP_PLACEHOLDER.VERTICAL_TITLE,
        }:
            action, target = "rebuild", "title"
        elif shape.is_placeholder and shape.placeholder_format.type == PP_PLACEHOLDER.SUBTITLE:
            action, target = "retain_text", "subtitle"
        elif shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
            action, target = "rebuild", "figure:0"
        elif getattr(shape, "has_chart", False):
            action, target = "rebuild", "native_chart:0"
        elif getattr(shape, "has_table", False):
            action, target = "rebuild", "native_table:0"
        elif shape.name == "SyntheticLabel":
            action, target = "retain_text", "notes:synthetic_disclosure"
        else:
            claim_targets = [item["claim_ids"][0] for item in claims_for_slide(slide_number)[0]]
            action, target = "retain_text", "claims:" + ",".join(claim_targets)
        objects.append(
            {
                "shape_id": int(shape.shape_id),
                "source_shape_name": shape.name,
                "source_shape_type": str(shape.shape_type),
                "action": action,
                "target": target,
            }
        )
    return {
        "status": "pending",
        "reviewer": "agent",
        "summary": (
            "PENDING: Agent must open the returned source contact sheet and relevant per-slide PNGs "
            "before changing this record to reviewed. This generator has not viewed the source images "
            "on the Agent's behalf; do not pretend otherwise. Decisions are inventory-derived proposals."
        ),
        "objects": objects,
    }


def native_datum(point_index: int, value: float) -> dict[str, Any]:
    return {
        "series_index": 0,
        "point_index": point_index,
        "value": value,
        "support_type": "direct",
        "source_file": PDF_NAME,
        "page": 4,
        "quote": PDF_PAGES[3]["lines"][point_index],
        "semantic_review": dict(SEMANTIC_REVIEW),
    }


def table_data_row(row_index: int) -> dict[str, Any]:
    values = ["40.0", "41.2", "42.0"]
    return {
        "row_index": row_index,
        "values": [f"C{row_index}", values[row_index], "8"],
        "support_type": "direct",
        "source_file": PDF_NAME,
        "page": 5,
        "quote": PDF_PAGES[4]["lines"][row_index],
        "semantic_review": dict(SEMANTIC_REVIEW),
    }


def attach_story(slides: list[dict[str, Any]]) -> dict[str, Any]:
    """Create an explicit synthetic narrative, not a generic scientific approval."""

    keys = ["scope", "question", "workflow", "results-chart", "results-table", "analysis", "limitations", "conclusion"]
    texts = {
        "scope": [
            "Frame this as an eight-page synthetic migration exercise; no empirical finding or benchmark comparison is being presented.",
            "Preview the question, method, results and limitations before stating the fixture-bounded conclusion.",
        ],
        "question": [
            "Ask whether DrawnQ changes the synthetic score across C0, C1 and C2; do not imply external observations.",
            "Define the frozen two-stage transform before showing its workflow, establishing what the later values represent.",
        ],
        "workflow": [
            "Walk through normalization followed by the scoring rule, keeping the diagram identified as an illustrative drawing.",
            "Clarify that the dataset is generated rather than externally observed, then move to the three source-supported results.",
        ],
        "results-chart": [
            "Read C0, C1 and C2 as 40.0, 41.2 and 42.0 units; each point has a separate source quote.",
            "Compare the endpoints as a 2.0-unit increase within this fixture; do not describe statistical significance.",
        ],
        "results-table": [
            "Use the table to reconcile each condition with its value and n=8; distinguish row evidence from chart-point evidence.",
            "Move from displayed values to explicit endpoint arithmetic, keeping table and chart as two editable views of the same fixture.",
        ],
        "analysis": [
            "Show 42.0 minus 40.0 equals 2.0 units, then 2.0 divided by 40.0 times 100 equals 5.0 percent; label both as computed transformations.",
            "State that these calculations transform only the displayed endpoints, then introduce limitations before interpreting the difference.",
        ],
        "limitations": [
            "Limit interpretation: three aggregate synthetic conditions establish neither significance nor causality.",
            "Add the absent confidence interval and inferential test, plus unevaluated external validity, before bounding the conclusion.",
        ],
        "conclusion": [
            "Conclude only that C2 is 2.0 units above C0 within this synthetic fixture.",
            "Close by delimiting reuse to mechanics and retaining source, semantic and final image review as separate checks.",
        ],
    }
    claim_plan = {
        "question": ([0, 1], [2]), "workflow": ([0], [1]), "results-chart": ([0, 1, 2], [3]),
        "results-table": ([0, 1, 2], [0, 1, 2]), "analysis": ([0, 1], [2]),
        "limitations": ([0], [1, 2]), "conclusion": ([0], [1, 2]),
    }
    visual_plan = {"workflow": ("figures", "workflow-visual"), "results-chart": ("charts", "results-chart-visual"), "results-table": ("tables", "results-table-visual")}
    for index, (key, page) in enumerate(zip(keys, slides)):
        page["id"] = key
        if key in visual_plan:
            collection, visual_id = visual_plan[key]
            page[collection][0]["id"] = visual_id
        first_duration = int(page["duration_sec"] * 0.4)
        durations = [first_duration, page["duration_sec"] - first_duration]
        claim_indices = claim_plan.get(key, ([], []))
        claims = [[item["claim_id"] for item in page["evidence"]] for _ in range(2)]
        selected = [[claims[0][position] for position in indices if position < len(claims[0])] for indices in claim_indices]
        visual_ids = [visual_plan[key][1]] if key in visual_plan else []
        page["notes_beats"] = []
        for beat_index in range(2):
            beat = {
                "beat_id": f"{key}-{'frame' if beat_index == 0 else 'link'}",
                "text": texts[key][beat_index],
                "duration_sec": durations[beat_index],
                "claim_ids": selected[beat_index],
                "visual_ids": visual_ids,
            }
            if beat_index == 1 and index + 1 < len(keys):
                beat["transition_to"] = keys[index + 1]
            page["notes_beats"].append(beat)
    return {
        "research_question": "Does DrawnQ change the synthetic score across the three generated conditions C0, C1 and C2?",
        "audience": "Reviewers of a synthetic cross-template mechanical stress case, not consumers of an empirical study",
        "required_roles": ["question", "method", "result", "limitation", "conclusion"],
        "speaker_beats_required": True,
        "coverage": [
            {"role": "question", "slide_ids": ["question"], "claim_ids": ["S2C1"]},
            {"role": "method", "slide_ids": ["question", "workflow"], "claim_ids": ["S2C3", "S3C1", "S3C2"]},
            {"role": "result", "slide_ids": ["results-chart", "results-table", "analysis"], "claim_ids": ["S4C1", "S4C2", "S4C3", "S4C4", "S5C1", "S5C2", "S5C3", "S6C1", "S6C2"]},
            {"role": "limitation", "slide_ids": ["limitations"], "claim_ids": ["S7C1", "S7C2", "S7C3"]},
            {"role": "conclusion", "slide_ids": ["conclusion"], "claim_ids": ["S8C1"], "depends_on_roles": ["question", "result", "limitation"], "uses_results": [{"slide_id": "results-chart", "claim_id": "S4C4"}]},
        ],
        "key_results": [{"slide_id": "results-chart", "claim_id": "S4C4"}],
    }


def make_deck_spec(input_dir: Path) -> dict[str, Any]:
    source = Presentation(str(input_dir / SOURCE_A_NAME))
    target = Presentation(str(input_dir / TARGET_B_NAME))
    target_layouts = {layout.name for layout in target.slide_layouts}
    if not {"B Cover", "B Research Content"} <= target_layouts:
        raise AssertionError("Distinct target B layouts were not created")
    if target.slide_masters[0].name != "SYNTHETIC TARGET B MASTER":
        raise AssertionError("Target B master name is incorrect")

    slides = []
    for number, source_slide in enumerate(source.slides, start=1):
        bullets, evidence = claims_for_slide(number)
        page: dict[str, Any] = {
            "source_slide": number,
            "layout": "B Cover" if number == 1 else "B Research Content",
            "title": SOURCE_TITLES[number - 1],
            "bullets": bullets,
            "notes": (
                f"{LABEL}. Migrated source slide {number}. Speaker notes are synthetic; "
                "mechanical output does not replace actual source/final PNG review."
            ),
            "duration_sec": DURATIONS[number - 1],
            "evidence": evidence,
            "uncertainties": ["Synthetic fixture only; no scientific conclusion or benchmark comparison."],
            "source_review": pending_source_review(source_slide, number),
        }
        if number == 1:
            page["subtitle"] = "Cross-template A to B migration fixture; no scientific conclusion or official score."
        if number in {3, 6}:
            page["layout_mode"] = "text_figure"
            page["figures"] = [
                {
                    "source_shape_id": source_picture_id(source_slide),
                    "caption": "SYNTHETIC source bitmap exported from deck A; illustrative only.",
                    "alt_text": f"{LABEL}: {'DrawnQ workflow' if number == 3 else 'dataset design'}",
                    "fit": "contain",
                    "source": {"source_file": PDF_NAME, "page": number, "section": "Synthetic bitmap source"},
                }
            ]
        if number == 4:
            page["layout_mode"] = "text_figure"
            page["charts"] = [
                {
                    "chart_type": "line",
                    "categories": ["C0", "C1", "C2"],
                    "series": [{"name": "Synthetic score", "values": [40.0, 41.2, 42.0]}],
                    "caption": "SYNTHETIC native chart; each point has its own page-4 literal quote.",
                    "source": {"source_file": PDF_NAME, "page": 4, "section": "Synthetic results"},
                    "native_visual_review": {
                        **REVIEWED,
                        "scope": "Authored synthetic PDF values only; final rendered slide review remains pending.",
                    },
                    "data_points": [native_datum(0, 40.0), native_datum(1, 41.2), native_datum(2, 42.0)],
                }
            ]
        if number == 5:
            page["layout_mode"] = "text_figure"
            table_cells = ["Condition", "Synthetic score", "n", "C0", "40.0", "8", "C1", "41.2", "C2", "42.0"]
            page["tables"] = [
                {
                    "columns": ["Condition", "Synthetic score", "n"],
                    "rows": [["C0", "40.0", "8"], ["C1", "41.2", "8"], ["C2", "42.0", "8"]],
                    "caption": "SYNTHETIC native table; all text is registered for mechanical coverage.",
                    "source": {"source_file": PDF_NAME, "page": 5, "section": "Synthetic results table"},
                    "data_points": [table_data_row(row_index) for row_index in range(3)],
                    "native_visual_review": {
                        **REVIEWED,
                        "scope": "Authored synthetic PDF table values only; final rendered slide review remains pending.",
                    },
                }
            ]
            # Required because table-cell paragraphs are not ordinary bullets.
            page["mapped_existing_text"] = table_cells
        slides.append(page)
    story = attach_story(slides)
    return {
        "case_id": CASE_ID,
        "synthetic_label": LABEL,
        "synthetic_only": True,
        "story": story,
        "slide_count": SLIDE_COUNT,
        "preserve_template_slides": False,
        "default_body_font_pt": 20,
        "min_body_font_pt": 16,
        "uncertainties": ["All material is synthetic and fixture-bounded; no scientific inference is supported."],
        "slides": slides,
    }


def make_case() -> dict[str, Any]:
    return {
        "case_id": CASE_ID,
        "synthetic_label": LABEL,
        "synthetic_only": True,
        "description": "Eight-page synthetic research-type cross-template A-to-B mechanical stress case.",
        "output_contract": {
            "type": "object",
            "required": ["case_id", "status", "primary_output", "evidence", "sources", "uncertainties", "changes"],
            "properties": {
                "case_id": {"type": "string"},
                "status": {"type": "string", "enum": ["success", "partial", "failed"]},
                "primary_output": {"type": "string"},
                "evidence": {"type": "string"},
                "sources": {"type": "array"},
                "uncertainties": {"type": "array"},
                "changes": {"type": "array"},
            },
        },
    }


def validate_quotes(spec: dict[str, Any], pdf_path: Path, operations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Extract each cited real PDF page and require exact normalized quotes."""

    executable = shutil.which("pdftotext")
    if not executable:
        raise RuntimeError("pdftotext is unavailable; prepare cannot validate real page-specific quotes")
    by_page: dict[int, list[str]] = {}
    for page in spec["slides"]:
        for item in page.get("evidence", []):
            by_page.setdefault(item["page"], []).append(item["quote"])
        for chart in page.get("charts", []):
            for point in chart["data_points"]:
                by_page.setdefault(point["page"], []).append(point["quote"])
        for table in page.get("tables", []):
            for row in table.get("data_points", []):
                by_page.setdefault(row["page"], []).append(row["quote"])
    checks = []
    for page_number, quotes in sorted(by_page.items()):
        record = execute([executable, "-f", page_number, "-l", page_number, "-layout", pdf_path, "-"], timeout=60)
        operations.append({"stage": f"quote_extraction_page_{page_number}", **record})
        require_command_ok(record, f"PDF quote extraction page {page_number}")
        page_text = record["stdout"]
        for quote in quotes:
            matched = normalized(quote) in normalized(page_text)
            checks.append({"page": page_number, "quote": quote, "matched": matched})
            if not matched:
                raise AssertionError(f"Quote is not verbatim on real PDF page {page_number}: {quote}")
    return checks


def validate_prepared_fixture(root: Path, spec: dict[str, Any]) -> None:
    input_dir = root / "inputs"
    source = Presentation(str(input_dir / SOURCE_A_NAME))
    target = Presentation(str(input_dir / TARGET_B_NAME))
    if len(source.slides) != SLIDE_COUNT or len(spec["slides"]) != SLIDE_COUNT or spec["slide_count"] != SLIDE_COUNT:
        raise AssertionError("The stress fixture must contain exactly eight source/spec slides")
    if source.slide_masters[0].name == target.slide_masters[0].name:
        raise AssertionError("Source A and target B must have different master names")
    if source.slide_layouts[1].name == target.slide_layouts[1].name:
        raise AssertionError("Source A and target B must have different layout names")
    for number, (source_slide, page) in enumerate(zip(source.slides, spec["slides"]), start=1):
        review = page["source_review"]
        if review["status"] != "pending" or review["reviewer"] != "agent" or "must open" not in review["summary"]:
            raise AssertionError(f"Slide {number} does not stop for actual Agent source-image review")
        actual_ids = {shape.shape_id for shape in source_slide.shapes}
        reviewed_ids = [item["shape_id"] for item in review["objects"]]
        if set(reviewed_ids) != actual_ids or len(reviewed_ids) != len(actual_ids):
            raise AssertionError(f"Slide {number} source shape review is not exhaustive and unique")
        if page["layout"] not in {layout.name for layout in target.slide_layouts}:
            raise AssertionError(f"Slide {number} target layout does not really exist")
        if not page["notes"].strip() or page["duration_sec"] <= 0:
            raise AssertionError(f"Slide {number} lacks notes or a positive duration")
        if not page.get("id") or not page.get("notes_beats"):
            raise AssertionError(f"Slide {number} lacks its narrative id or speaker beats")
        if abs(sum(beat["duration_sec"] for beat in page["notes_beats"]) - page["duration_sec"]) > 0.01:
            raise AssertionError(f"Slide {number} speaker beats do not sum to its planned duration")
    if len({page["id"] for page in spec["slides"]}) != SLIDE_COUNT:
        raise AssertionError("Narrative slide ids are not unique")
    chart = spec["slides"][3]["charts"][0]
    if chart["series"][0]["values"] != [40.0, 41.2, 42.0]:
        raise AssertionError("Native chart actual fixture values changed")
    points = chart["data_points"]
    if [(p["series_index"], p["point_index"], p["value"]) for p in points] != [(0, 0, 40.0), (0, 1, 41.2), (0, 2, 42.0)]:
        raise AssertionError("Native chart needs three distinct indexed data_points")
    if any(p["page"] != 4 or p["value"] not in [float(v) for v in __import__("re").findall(r"\d+\.\d+", p["quote"])] for p in points):
        raise AssertionError("Every native chart point must cite its own literal value on PDF page 4")
    if not isinstance(chart["native_visual_review"], dict):
        raise AssertionError("Invalid native visual review")
    for key, value in REVIEWED.items():
        if chart["native_visual_review"].get(key) != value:
            raise AssertionError("Native chart source-data review must be reviewed/agent/source_supported")
    table = spec["slides"][4]["tables"][0]
    mapped = set(spec["slides"][4]["mapped_existing_text"])
    required_cells = set(table["columns"]) | {str(cell) for row in table["rows"] for cell in row}
    if not required_cells <= mapped:
        raise AssertionError("Every native table header/row cell must occur in mapped_existing_text")
    row_records = table.get("data_points", [])
    assert len(row_records) == len(table["rows"])
    for document in row_records:
        assert document["values"] == table["rows"][document["row_index"]]
        assert document["semantic_review"]["status"] == "reviewed"
        assert document["quote"] in PDF_PAGES[4]["lines"]
    if sum(page["duration_sec"] for page in spec["slides"]) != EXPECTED_DURATION:
        raise AssertionError("Slide durations do not sum to the fixed total requirement")


def base_report(root: Path, mode: str) -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "case_id": CASE_ID,
        "synthetic_label": LABEL,
        "synthetic_only": True,
        "formal_case": False,
        "scientific_conclusion": False,
        "official_score": None,
        "score_status": "not_scored_synthetic_mechanical_fixture_only",
        "baseline_agent_comparison": "not_performed",
        "work_dir": str(root),
        "mode": mode,
        "status": "running",
        "started_utc": utc_now(),
        "full_mechanical_run_time_sec": None,
        "cached_run_time_sec": None,
        "cache": {"reused": False, "status": "not_run"},
        "operations": [],
    }


def prepare(root: Path) -> dict[str, Any]:
    report = base_report(root, "prepare")
    operations: list[dict[str, Any]] = report["operations"]
    input_dir = root / "inputs"
    source_render = root / "source_A_render"
    input_dir.mkdir(parents=True, exist_ok=True)
    source_render.mkdir(parents=True, exist_ok=True)

    make_pdf(input_dir / PDF_NAME)
    make_bitmaps(input_dir)
    make_presentations(input_dir)
    spec = make_deck_spec(input_dir)
    spec_path = root / "deck_spec.json"
    requirements_path = root / "run_requirements.json"
    case_path = input_dir / "case.json"
    write_json(spec_path, spec)
    write_json(case_path, make_case())
    target_path = input_dir / TARGET_B_NAME
    requirements = {
        "case_id": CASE_ID,
        "synthetic_label": LABEL,
        "expected_slide_count": SLIDE_COUNT,
        "expected_duration_sec": EXPECTED_DURATION,
        "duration_tolerance_sec": 0,
        "require_notes": True,
        "require_target_template": True,
        "target_template": {"path": str(target_path), "sha256": sha256_file(target_path)},
        "starting_deck": {"path": str(input_dir / SOURCE_A_NAME), "sha256": sha256_file(input_dir / SOURCE_A_NAME)},
        "pipeline_budget_seconds": BUDGET_SECONDS,
    }
    write_json(requirements_path, requirements)
    validate_prepared_fixture(root, spec)
    report["quote_checks"] = validate_quotes(spec, input_dir / PDF_NAME, operations)

    # This is intentionally the source renderer, not run_pipeline and not the
    # final deck renderer.  The Agent receives real source pixels for review.
    render_record = execute(
        [sys.executable, RENDER_DECK, "--pptx", input_dir / SOURCE_A_NAME, "--outdir", source_render, "--timeout", 180],
        timeout=240,
    )
    operations.append({"stage": "render_source_A_only", **render_record})
    require_command_ok(render_record, "Source A render")
    render_document = read_json(source_render / "render_report.json")
    pngs = [item["path"] for item in render_document["output"]["pngs"]]
    contact_sheet = render_document["output"]["contact_sheet"].get("path")
    if len(pngs) != SLIDE_COUNT or any(not Path(path).is_file() for path in pngs):
        raise AssertionError("Source renderer did not return eight real source PNGs")
    if not contact_sheet or not Path(contact_sheet).is_file():
        raise AssertionError("Source renderer did not return a contact sheet")

    source_materials = [input_dir / SOURCE_A_NAME, input_dir / PDF_NAME, input_dir / DRAWNQ_NAME, input_dir / DATASET_NAME]
    report.update(
        {
            "status": "waiting_for_agent_source_image_review",
            "finished_utc": utc_now(),
            "source_materials": [str(path) for path in source_materials],
            "source_pdf": str(input_dir / PDF_NAME),
            "target_template": str(target_path),
            "deck_spec": str(spec_path),
            "requirements": str(requirements_path),
            "case": str(case_path),
            "source_render_report": str(source_render / "render_report.json"),
            "source_contact_sheet": contact_sheet,
            "source_pngs": pngs,
            "source_pdf_render": render_document["output"]["pdf"],
            "pending_source_reviews": SLIDE_COUNT,
            "next": (
                "Agent: open source_contact_sheet and relevant source_pngs, inspect every source shape decision, "
                "then change all eight source_review.status values to reviewed before using run mode."
            ),
            "not_performed": ["final pipeline", "final deck render", "cached run", "resume-after-review", "score or baseline comparison"],
        }
    )
    write_json(root / "realistic_case_report.json", report)
    return report


def artifact_hashes(paths: dict[str, Path]) -> dict[str, str]:
    missing = [name for name, path in paths.items() if not path.is_file()]
    if missing:
        raise AssertionError(f"Required mechanical artifacts are missing: {missing}")
    return {name: sha256_file(path) for name, path in paths.items()}


def run_case(root: Path) -> dict[str, Any]:
    report = base_report(root, "run")
    spec_path = root / "deck_spec.json"
    requirements_path = root / "run_requirements.json"
    case_path = root / "inputs" / "case.json"
    if not spec_path.is_file():
        raise FileNotFoundError(f"Prepared deck_spec is absent: {spec_path}; run prepare in this work-dir first")
    spec = read_json(spec_path)
    reviews = [page.get("source_review", {}) for page in spec.get("slides", [])]
    pending = [index + 1 for index, review in enumerate(reviews) if review.get("status") != "reviewed"]
    wrong_reviewers = [index + 1 for index, review in enumerate(reviews) if review.get("reviewer") != "agent"]
    if len(reviews) != SLIDE_COUNT or pending or wrong_reviewers:
        report.update(
            {
                "status": "waiting_for_agent_source_image_review",
                "finished_utc": utc_now(),
                "pending_source_review_slides": pending,
                "non_agent_reviewer_slides": wrong_reviewers,
                "pipeline_invoked": False,
                "error": "run refused: every one of eight source_review records must be reviewed/agent after actual source PNG inspection",
            }
        )
        write_json(root / "realistic_case_report.json", report)
        return report

    input_dir = root / "inputs"
    output = root / "output"
    pipeline_work = root / "pipeline_work"
    deadline = time.time() + BUDGET_SECONDS
    command: list[str | Path] = [
        sys.executable,
        RUN_PIPELINE,
        "--case", case_path,
        "--input-dir", input_dir,
        "--output-dir", output,
        "--work-dir", pipeline_work,
        "--spec", spec_path,
        "--template", input_dir / TARGET_B_NAME,
        "--starting-deck", input_dir / SOURCE_A_NAME,
        "--requirements", requirements_path,
        "--deadline-epoch", f"{deadline:.6f}",
    ]
    # Deliberately do not pass --no-reuse: the default run must exercise reuse.
    report.update(
        {
            "absolute_deadline_epoch": deadline,
            "budget_seconds": BUDGET_SECONDS,
            "pipeline_command": [str(item) for item in command],
            "no_reuse_forced_for_either_run": False,
            "deck_spec_sha256_before_runs": sha256_file(spec_path),
        }
    )

    write_json(root / "realistic_case_report.json", report)
    first = execute(command, timeout=deadline - time.time())
    report["operations"].append({"stage": "first_full_mechanical_run", **first})
    report["full_mechanical_run_time_sec"] = first["elapsed_seconds"]
    report["first_elapsed_sec"] = first["elapsed_seconds"]
    first_status = stdout_json(first) if first.get("returncode") == 0 else {}
    report["first_status"] = first_status
    write_json(root / "realistic_case_report.json", report)
    require_command_ok(first, "First full mechanical run")
    if first_status.get("status") != "partial" or first_status.get("mechanical_reuse") is not False:
        raise AssertionError(f"First run was not a fresh mechanical partial: {first_status}")
    result = read_json(output / "result.json")
    verification = read_json(output / "build" / "evidence_verification.json")
    story_validation = read_json(output / "build" / "story_validation.json")
    render = read_json(output / "rendered" / "render_report.json")
    fidelity = read_json(output / "rendered" / "render_fidelity.json")
    if result.get("status") != "partial":
        raise AssertionError("Fresh mechanical result must remain partial pending visual review")
    if verification.get("status") != "pass" or verification.get("success_gate", {}).get("accepted") is not True:
        raise AssertionError("Fresh run did not obtain evidence verification pass")
    if story_validation.get("status") != "pass" or story_validation.get("speaker_beats", {}).get("count") != 16:
        raise AssertionError(f"Narrative validation did not cover all sixteen speaker beats: {story_validation.get('errors')}")
    if fidelity.get("status") not in {"pass", "review"} or fidelity.get("text_coverage", {}).get("status") != "available":
        raise AssertionError("Actual PDF fidelity diagnostics were not completed")
    pptx_path = output / "presentation.pptx"
    pdf_path = output / "rendered" / "presentation.pdf"
    manifest_path = output / "review" / "slide_reviews.json"
    tracked = {
        "pptx": pptx_path,
        "pdf": pdf_path,
        "manifest": manifest_path,
        "evidence_map": output / "build" / "evidence_map.json",
        "story_validation": output / "build" / "story_validation.json",
        "render_report": output / "rendered" / "render_report.json",
        "render_fidelity": output / "rendered" / "render_fidelity.json",
        "mechanical_cache": pipeline_work / "mechanical_cache.json",
        "build_stage_cache": pipeline_work / "build_stage_cache.json",
    }
    before = artifact_hashes(tracked)
    pptx_pages = len(Presentation(str(pptx_path)).slides)
    pdf_pages = render["output"]["pdf_pages"]
    pngs = render["output"]["pngs"]
    if pptx_pages != SLIDE_COUNT or pdf_pages != SLIDE_COUNT or len(pngs) != SLIDE_COUNT:
        raise AssertionError(f"Expected actual PPTX/PDF/PNG count 8, got {pptx_pages}/{pdf_pages}/{len(pngs)}")
    if any(not Path(item["path"]).is_file() for item in pngs):
        raise AssertionError("At least one rendered final PNG is absent")

    # The exact command object is reused.  No spec edit, resume, or third run.
    second = execute(command, timeout=deadline - time.time())
    report["operations"].append({"stage": "second_identical_cached_run", **second})
    report["cached_run_time_sec"] = second["elapsed_seconds"]
    report["second_elapsed_sec"] = second["elapsed_seconds"]
    second_status = stdout_json(second) if second.get("returncode") == 0 else {}
    report["second_status"] = second_status
    write_json(root / "realistic_case_report.json", report)
    require_command_ok(second, "Second identical mechanical run")
    if second_status.get("mechanical_reuse") is not True:
        raise AssertionError("Default reuse behavior was bypassed; this test never passes --no-reuse")
    expected_skipped = {"inventory", "build", "audit", "evidence_verification", "story_validation", "render", "render_fidelity"}
    skipped = set(second_status.get("stages_skipped", []))
    if second_status.get("status") != "partial" or second_status.get("mechanical_reuse") is not True:
        raise AssertionError(f"Second run did not mechanically reuse the unchanged fingerprint: {second_status}")
    if not {"build", "render"} <= skipped or not expected_skipped <= skipped:
        raise AssertionError(f"Second run skipped stages are incomplete: {sorted(skipped)}")
    after = artifact_hashes(tracked)
    unchanged = {name: before[name] == after[name] for name in before}
    if not all(unchanged.values()):
        raise AssertionError(f"Cached run changed protected artifact hashes: {unchanged}")
    spec_after = sha256_file(spec_path)
    if spec_after != report["deck_spec_sha256_before_runs"]:
        raise AssertionError("deck_spec changed during the two runs")
    final_presentation = Presentation(str(pptx_path))
    if len(final_presentation.slides) != SLIDE_COUNT:
        raise AssertionError("PPTX page count changed after reuse")
    cache_document = read_json(pipeline_work / "mechanical_cache.json")
    report.update(
        {
            "status": "passed_mechanical_reuse_pending_visual_review",
            "finished_utc": utc_now(),
            "first_elapsed_sec": first["elapsed_seconds"],
            "second_elapsed_sec": second["elapsed_seconds"],
            "full_mechanical_run_time_sec": first["elapsed_seconds"],
            "cached_run_time_sec": second["elapsed_seconds"],
            "identical_command_for_both_runs": first["command"] == second["command"],
            "cache": {
                "reused": True,
                "mechanical_reuse": True,
                "stage": cache_document.get("stage"),
                "stages_skipped": second_status.get("stages_skipped"),
                "fingerprint_reused": True,
                "artifact_hashes_unchanged": unchanged,
            },
            "artifact_hashes_before_second": before,
            "artifact_hashes_after_second": after,
            "cache_differences": {},
            "page_counts": {"pptx": pptx_pages, "pdf": pdf_pages, "pngs": len(pngs)},
            "deck_spec_sha256_after_second": spec_after,
            "evidence_status": verification.get("status"),
            "story_status": story_validation.get("status"),
            "speaker_beat_count": story_validation.get("speaker_beats", {}).get("count"),
            "render_fidelity_status": fidelity.get("status"),
            "pdf_text_coverage": {key: fidelity.get("text_coverage", {}).get(key) for key in ("expected_span_count", "matched_span_count", "not_found_span_count", "ambiguous_span_count")},
            "render_warning_count": len(render.get("warnings", [])),
            "build_stage_cache_created": (pipeline_work / "build_stage_cache.json").is_file(),
            "request_count": None,
            "result_status": result.get("status"),
            "primary_output": str(pptx_path),
            "rendered_pdf": str(pdf_path),
            "current_rendered_pngs": [item["path"] for item in pngs],
            "pending_visual_review_manifest": str(manifest_path),
            "third_run_performed": False,
            "resume_after_review_performed": False,
            "next": "Agent must inspect the current contact sheet/final PNGs and complete the pending visual-review manifest before any separate resume.",
        }
    )
    # Written explicitly to avoid any accidental speculative cache delta data.
    report["cache_differences"] = {
        name: {"changed": not unchanged[name], "before": before[name], "after": after[name]}
        for name in before
    }
    write_json(root / "realistic_case_report.json", report)
    return report


def concise_summary(report: dict[str, Any]) -> dict[str, Any]:
    keys = [
        "status", "work_dir", "source_materials", "target_template", "deck_spec", "requirements", "case",
        "source_contact_sheet", "source_pngs", "source_render_report", "full_mechanical_run_time_sec",
        "cached_run_time_sec", "cache", "page_counts", "pending_source_review_slides", "error",
    ]
    summary = {key: report[key] for key in keys if key in report}
    summary["report"] = str(Path(report["work_dir"]) / "realistic_case_report.json")
    summary["synthetic_only"] = True
    summary["official_score"] = None
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["prepare", "run"], help="prepare source images, or run after all source reviews are reviewed")
    parser.add_argument("--work-dir", type=Path, help="Retained fixture directory; default is a newly created temporary directory")
    # run_pipeline's real default is intentional; --no-reuse would defeat the
    # required second-run cache assertion and therefore is not exposed here.
    args = parser.parse_args()
    root = args.work_dir.expanduser().resolve() if args.work_dir else Path(tempfile.mkdtemp(prefix="realistic-synthetic-cross-template-"))
    root.mkdir(parents=True, exist_ok=True)
    report: dict[str, Any] = base_report(root, args.mode)
    try:
        report = prepare(root) if args.mode == "prepare" else run_case(root)
        print(json.dumps(concise_summary(report), ensure_ascii=False))
        if report["status"] == "waiting_for_agent_source_image_review":
            return 0 if args.mode == "prepare" else 2
        return 0 if report["status"] == "passed_mechanical_reuse_pending_visual_review" else 1
    except Exception as exc:
        # Preserve any real operations already performed when possible, and
        # never convert a failed executable/check into a fabricated pass.
        existing_path = root / "realistic_case_report.json"
        if existing_path.is_file():
            try:
                report = read_json(existing_path)
            except Exception:
                report = base_report(root, args.mode)
        report.update(
            {
                "status": "failed",
                "finished_utc": utc_now(),
                "synthetic_only": True,
                "official_score": None,
                "baseline_agent_comparison": "not_performed",
                "error": f"{type(exc).__name__}: {exc}",
                "third_run_performed": False,
                "resume_after_review_performed": False,
            }
        )
        write_json(existing_path, report)
        print(json.dumps(concise_summary(report), ensure_ascii=False))
        print(f"REAL FAILURE: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
