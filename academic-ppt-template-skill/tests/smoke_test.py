#!/usr/bin/env python3
"""Generate synthetic fixtures and regression-test the Skill's actual CLI scripts.

No organizer case, paper, answer, whiteboard, or score is used. The generated
values are illustrative only. A work directory is retained for inspection.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.util import Inches, Pt


SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL_ROOT / "scripts"
TOOL = {name: SCRIPTS / f"{name}.py" for name in ("inventory_inputs", "pptx_inventory", "build_deck", "audit_deck", "render_deck", "check_result")}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def make_pdf(path: Path) -> None:
    """Write a tiny valid one-page ASCII PDF for parser testing only."""
    lines = [
        "SYNTHETIC SELF-TEST NOTE - NOT SCIENTIFIC EVIDENCE",
        "Synthetic measurement: 42.0 units at condition 2.",
        "The change from 40.0 to 42.0 units is 2.0 units.",
        "Limitation: four synthetic points cannot support inference.",
    ]
    commands = ["BT", "/F1 12 Tf"]
    for index, line in enumerate(lines):
        commands.extend([f"1 0 0 1 60 {760 - index * 24} Tm", f"({line}) Tj"])
    commands.append("ET")
    stream = "\n".join(commands).encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    document = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, obj in enumerate(objects, start=1):
        offsets.append(len(document))
        document.extend(f"{index} 0 obj\n".encode("ascii") + obj + b"\nendobj\n")
    xref = len(document)
    document.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    document.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        document.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    document.extend(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii"))
    path.write_bytes(document)


def make_figure(path: Path) -> None:
    image = Image.new("RGB", (1600, 900), "white")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 32)
        small = ImageFont.truetype("DejaVuSans.ttf", 26)
    except OSError:
        font = small = ImageFont.load_default()
    draw.rectangle((150, 100, 1480, 760), outline="#333333", width=4)
    draw.text((500, 25), "Synthetic self-test data", fill="black", font=font)
    draw.text((570, 805), "Synthetic condition", fill="black", font=small)
    values = [40.0, 41.2, 42.0, 42.4]
    points = []
    for index, value in enumerate(values):
        x = 230 + index * 360
        y = 700 - int((value - 40.0) * 220)
        points.append((x, y))
        draw.ellipse((x - 10, y - 10, x + 10, y + 10), fill="#215a8e")
        draw.text((x - 40, 720), str(index), fill="black", font=small)
    draw.line(points, fill="#215a8e", width=8)
    image.save(path)


def make_presentations(input_dir: Path) -> None:
    prs = Presentation()
    prs.slide_width = Inches(13.333333)
    prs.slide_height = Inches(7.5)
    prs.core_properties.title = "SYNTHETIC SELF-TEST TEMPLATE"
    prs.save(input_dir / "template.pptx")
    start = Presentation(input_dir / "template.pptx")
    cover = start.slides.add_slide(start.slide_layouts[0])
    cover.shapes.title.text = "Old synthetic cover"
    cover.placeholders[1].text = "Old subtitle"
    second = start.slides.add_slide(start.slide_layouts[1])
    second.shapes.title.text = "Old synthetic result"
    second.placeholders[1].text = "Old result body"
    third = start.slides.add_slide(start.slide_layouts[1])
    third.shapes.title.text = "Old extra slide to prune"
    third.placeholders[1].text = "Unspecified old content"
    start.save(input_dir / "starting_deck.pptx")


def evidence(claim_id: str, claim: str = "Synthetic measurement is 42.0 units.") -> list[dict[str, Any]]:
    return [{"claim_id": claim_id, "claim": claim, "source_file": "synthetic_note.pdf", "page": 1, "quote": "Synthetic measurement: 42.0 units at condition 2.", "support_type": "synthetic_direct"}]


def run_case(records: list[dict[str, Any]], name: str, tool: str, arguments: list[str | Path], expected: int = 0) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, str(TOOL[tool]), *map(str, arguments)]
    environment = dict(os.environ)
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    completed = subprocess.run(command, capture_output=True, text=True, errors="replace", env=environment, check=False)
    record = {"name": name, "tool": tool, "command": command, "returncode": completed.returncode, "expected_returncode": expected, "stdout": completed.stdout[-4000:], "stderr": completed.stderr[-4000:], "passed": completed.returncode == expected}
    records.append(record)
    print(f"{'PASS' if record['passed'] else 'FAIL'} {name}: rc={completed.returncode}, expected={expected}")
    if not record["passed"]:
        raise AssertionError(f"{name} failed\nstdout={completed.stdout}\nstderr={completed.stderr}")
    return completed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-dir", type=Path, help="Directory for retained synthetic artifacts; default is a new /tmp directory")
    args = parser.parse_args()
    root = args.work_dir.resolve() if args.work_dir else Path(tempfile.mkdtemp(prefix="academic-slide-skill-test-"))
    input_dir = root / "input"
    work = root / "work"
    output = root / "app" / "output"
    input_dir.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    records: list[dict[str, Any]] = []
    started = datetime.now(timezone.utc).isoformat()
    try:
        make_pdf(input_dir / "synthetic_note.pdf")
        make_figure(input_dir / "synthetic_figure.png")
        make_presentations(input_dir)
        figure_path = str(input_dir / "synthetic_figure.png")
        case = {
            "case_id": "synthetic-regression-v1",
            "output_contract": {
                "type": "object",
                "required": ["case_id", "status", "primary_output", "evidence", "sources", "uncertainties", "changes"],
                "properties": {"case_id": {"type": "string"}, "status": {"type": "string", "enum": ["success", "partial", "failed"]}, "primary_output": {"type": "string"}, "evidence": {"type": "string"}, "sources": {"type": "array"}, "uncertainties": {"type": "array"}, "changes": {"type": "array"}},
            },
        }
        write_json(input_dir / "case.json", case)
        spec = {
            "case_id": case["case_id"],
            "slide_count": 2,
            "slides": [
                {"layout": "Title Slide", "title": "Synthetic template test", "subtitle": "Not an organizer case or scientific finding", "notes": "Synthetic cover.", "duration_sec": 10, "evidence": []},
                {
                    "layout": "Title and Content", "layout_mode": "takeaway", "title": "Synthetic result is 42.0 units", "takeaway": "Claim, image and source must survive layout.", "bullets": [{"text": "Synthetic measurement is 42.0 units.", "claim_ids": ["C1"]}],
                    "figures": [{"path": figure_path, "caption": "Synthetic figure, page 1", "alt_text": "Synthetic four-point chart", "source": {"source_file": "synthetic_note.pdf", "page": 1}}],
                    "notes": "Explain only the synthetic mapping.", "duration_sec": 30, "evidence": evidence("C1"), "uncertainties": ["Synthetic data cannot support inference."],
                },
            ],
        }
        spec_path = work / "deck_spec.json"
        write_json(spec_path, spec)
        run_case(records, "input inventory", "inventory_inputs", ["--input-dir", input_dir, "--out", work / "input_inventory.json", "--text-dir", work / "source_text"])
        run_case(records, "template inventory", "pptx_inventory", ["--deck", input_dir / "template.pptx", "--out", work / "template_inventory.json"])
        # Use the populated starting deck as a template here: its three example pages must be excluded.
        run_case(records, "new deck with takeaway and template-example removal", "build_deck", ["--spec", spec_path, "--template", input_dir / "starting_deck.pptx", "--output", output / "presentation.pptx", "--report-dir", output / "build"])
        deck = Presentation(output / "presentation.pptx")
        assert len(deck.slides) == 2
        text = "\n".join(shape.text for slide in deck.slides for shape in slide.shapes if getattr(shape, "has_text_frame", False))
        assert "Synthetic measurement is 42.0 units." in text and "Old extra slide" not in text
        run_case(records, "structural and evidence audit", "audit_deck", ["--pptx", output / "presentation.pptx", "--evidence", output / "build" / "evidence_map.json", "--out", output / "build" / "audit.json"])

        reverse_spec = {
            "case_id": case["case_id"], "slide_count": 2, "prune_unspecified": True,
            "slides": [
                {"source_slide": 2, "title": "Original page 2 now first", "bullets": [{"text": "Synthetic measurement is 42.0 units.", "claim_ids": ["R1"]}], "notes": "Reordered.", "evidence": evidence("R1")},
                {"source_slide": 1, "title": "Original page 1 now second", "subtitle": "Synthetic reorder", "notes": "Reordered cover.", "evidence": []},
            ],
        }
        write_json(work / "reverse_spec.json", reverse_spec)
        run_case(records, "starting-deck reverse order", "build_deck", ["--spec", work / "reverse_spec.json", "--starting-deck", input_dir / "starting_deck.pptx", "--output", work / "reordered.pptx", "--report-dir", work / "reorder_build"])
        run_case(records, "reordered evidence audit", "audit_deck", ["--pptx", work / "reordered.pptx", "--evidence", work / "reorder_build" / "evidence_map.json", "--out", work / "reorder_build" / "audit.json"])
        assert [slide.shapes.title.text for slide in Presentation(work / "reordered.pptx").slides] == ["Original page 2 now first", "Original page 1 now second"]

        blank_spec = {"case_id": case["case_id"], "slide_count": 1, "slides": [{"layout": "Blank", "title": "Title-only blank layout", "notes": "No body claims.", "evidence": []}]}
        write_json(work / "blank_spec.json", blank_spec)
        run_case(records, "textbox-title navigation page", "build_deck", ["--spec", work / "blank_spec.json", "--template", input_dir / "template.pptx", "--output", work / "blank_title.pptx", "--report-dir", work / "blank_build", "--allow-slide-count-mismatch"])
        run_case(records, "textbox-title does not require body evidence", "audit_deck", ["--pptx", work / "blank_title.pptx", "--evidence", work / "blank_build" / "evidence_map.json", "--out", work / "blank_build" / "audit.json"])

        invalid_spec = dict(spec)
        invalid_spec["slide_count"] = 1
        invalid_page = dict(spec["slides"][1])
        invalid_page["layout_mode"] = "text"
        invalid_spec["slides"] = [invalid_page]
        write_json(work / "invalid_layout_spec.json", invalid_spec)
        run_case(records, "text/figure conflict is not silent", "build_deck", ["--spec", work / "invalid_layout_spec.json", "--template", input_dir / "template.pptx", "--output", work / "invalid_layout.pptx", "--report-dir", work / "invalid_build", "--allow-slide-count-mismatch"], expected=2)
        assert any("cannot be placed" in item for item in json.loads((work / "invalid_build" / "build_report.json").read_text(encoding="utf-8"))["errors"])

        overflow_page = dict(spec["slides"][1])
        overflow_page.pop("figures")
        overflow_page["layout_mode"] = "text"
        overflow_page["bullets"] = [{"text": "合成溢出测试" * 1500, "claim_ids": ["O1"]}]
        overflow_page["evidence"] = evidence("O1")
        overflow_spec = {"case_id": case["case_id"], "slide_count": 1, "slides": [overflow_page]}
        write_json(work / "overflow_spec.json", overflow_spec)
        run_case(records, "minimum-size unresolved overflow is partial", "build_deck", ["--spec", work / "overflow_spec.json", "--template", input_dir / "template.pptx", "--output", work / "overflow.pptx", "--report-dir", work / "overflow_build", "--allow-slide-count-mismatch"], expected=2)

        table_prs = Presentation(input_dir / "template.pptx")
        table_slide = table_prs.slides.add_slide(table_prs.slide_layouts[1])
        table_slide.shapes.title.text = "Native table needs evidence"
        table = table_slide.shapes.add_table(2, 2, Inches(1), Inches(2), Inches(5), Inches(1.5)).table
        table.cell(0, 0).text = "Synthetic quantity"
        table.cell(0, 1).text = "Value"
        table.cell(1, 0).text = "Measurement"
        table.cell(1, 1).text = "42.0 units"
        table_prs.save(work / "native_table.pptx")
        table_map = {"case_id": case["case_id"], "slide_count": 1, "output_deck": {"sha256": sha256_file(work / "native_table.pptx")}, "slides": [{"output_slide": 1, "title": "Native table needs evidence", "evidence": [], "figures": []}]}
        write_json(work / "native_table_evidence.json", table_map)
        run_case(records, "native table cannot bypass evidence check", "audit_deck", ["--pptx", work / "native_table.pptx", "--evidence", work / "native_table_evidence.json", "--out", work / "native_table_audit.json"], expected=2)

        distorted = Presentation(output / "presentation.pptx")
        picture = next(shape for slide in distorted.slides for shape in slide.shapes if shape.shape_type == 13)
        picture.width = picture.height = Inches(4)
        distorted.save(work / "distorted.pptx")
        run_case(records, "distorted picture and stale hash rejected", "audit_deck", ["--pptx", work / "distorted.pptx", "--evidence", output / "build" / "evidence_map.json", "--out", work / "distorted_audit.json"], expected=2)
        distortion_codes = {item["code"] for item in json.loads((work / "distorted_audit.json").read_text(encoding="utf-8"))["issues"]}
        assert {"picture_aspect_ratio", "stale_evidence_map"} <= distortion_codes
        (work / "list_evidence.json").write_text("[]", encoding="utf-8")
        run_case(records, "non-object evidence produces failure report", "audit_deck", ["--pptx", output / "presentation.pptx", "--evidence", work / "list_evidence.json", "--out", work / "invalid_evidence_audit.json"], expected=2)
        assert (work / "invalid_evidence_audit.json").is_file()

        run_case(records, "real PDF and PNG rendering", "render_deck", ["--pptx", output / "presentation.pptx", "--outdir", output / "rendered"], expected=0)
        assert (output / "rendered" / "presentation.pdf").is_file()
        run_case(records, "early render failure invalidates stale success", "render_deck", ["--pptx", input_dir / "does-not-exist" / "presentation.pptx", "--outdir", output / "rendered"], expected=2)
        assert not (output / "rendered" / "presentation.pdf").exists()
        assert json.loads((output / "rendered" / "render_report.json").read_text(encoding="utf-8"))["status"] == "failed"
        run_case(records, "restore successful render", "render_deck", ["--pptx", output / "presentation.pptx", "--outdir", output / "rendered"], expected=0)

        result = {
            "case_id": case["case_id"], "status": "success", "primary_output": str(output / "presentation.pptx"), "evidence": str(output / "build" / "evidence_map.json"),
            "artifacts": {"pptx": str(output / "presentation.pptx"), "pdf": str(output / "rendered" / "presentation.pdf"), "png_dir": str(output / "rendered" / "slides")},
            "sources": [{"source_file": "synthetic_note.pdf", "path": str(input_dir / "synthetic_note.pdf"), "sha256": sha256_file(input_dir / "synthetic_note.pdf")}],
            "uncertainties": ["Synthetic regression data only; no scientific or benchmark claim."],
            "changes": ["Built from a populated synthetic template and excluded its three example slides.", "Audited and rendered two editable slides."],
            "reproduction": {"build_command": "See self_test_report.json for exact commands"}, "visual_review": {"status": "not_performed_by_smoke_test"},
        }
        write_json(output / "result.json", result)
        run_case(records, "valid result contract and linked hashes", "check_result", ["--case", input_dir / "case.json", "--result", output / "result.json", "--output-dir", output, "--out", output / "result_validation.json"])
        run_case(records, "missing reports cannot pass success gate", "check_result", ["--case", input_dir / "case.json", "--result", output / "result.json", "--output-dir", root / "gate_without_reports", "--out", work / "missing_reports_validation.json"], expected=2)
        audit_bytes = (output / "build" / "audit.json").read_bytes()
        try:
            (output / "build" / "audit.json").write_text("{not-json", encoding="utf-8")
            run_case(records, "damaged audit cannot pass success gate", "check_result", ["--case", input_dir / "case.json", "--result", output / "result.json", "--output-dir", output, "--out", work / "damaged_audit_validation.json"], expected=2)
        finally:
            (output / "build" / "audit.json").write_bytes(audit_bytes)
        run_case(records, "restore valid final validation", "check_result", ["--case", input_dir / "case.json", "--result", output / "result.json", "--output-dir", output, "--out", output / "result_validation.json"])
        status = "passed"
        error = None
    except Exception as exc:
        status = "failed"
        error = f"{type(exc).__name__}: {exc}"
        print(f"FAIL: {error}")
    report = {
        "schema_version": "1.0", "status": status, "synthetic_only": True, "started_utc": started, "finished_utc": datetime.now(timezone.utc).isoformat(),
        "work_dir": str(root), "python": sys.version, "checks": records, "check_count": len(records), "passed_checks": sum(record["passed"] for record in records), "error": error,
        "scope_limit": "Interface and regression checks only; not organizer cases, scientific validation, baseline comparison or an official score.",
    }
    write_json(root / "self_test_report.json", report)
    print(json.dumps({"status": status, "checks": len(records), "report": str(root / "self_test_report.json")}, ensure_ascii=False))
    return 0 if status == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
