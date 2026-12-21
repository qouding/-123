#!/usr/bin/env python3
"""Synthetic create/edit/render/audit smoke test; never uses formal cases or scientific results."""

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from pptx import Presentation
from pptx.util import Inches


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(command, expected=0):
    proc = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False)
    if proc.returncode != expected:
        raise RuntimeError(f"Expected exit {expected}, got {proc.returncode}: {' '.join(command)}\n{proc.stdout}\n{proc.stderr}")
    return proc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skill-dir", default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument("--work-dir")
    args = parser.parse_args()
    skill = Path(args.skill_dir).resolve()
    root = Path(args.work_dir).resolve() if args.work_dir else Path(tempfile.mkdtemp(prefix="academic-slides-smoke-"))
    work, output = root / "work", root / "output"
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    python = sys.executable

    with PdfPages(work / "paper.pdf") as pdf:
        fig = plt.figure(figsize=(8.27, 11.69))
        fig.text(0.08, 0.93, "Synthetic software test", size=18)
        fig.text(0.08, 0.88, "Results: The control value was 12.5 units (n = 3).", size=12)
        fig.text(0.08, 0.84, "Figure 1. Synthetic bars for tool testing only.", size=11)
        ax = fig.add_axes([0.12, 0.55, 0.75, 0.2])
        ax.bar(["A", "B"], [12.5, 14.0])
        ax.set_ylabel("units")
        pdf.savefig(fig)
        plt.close(fig)
    for name, color in [("figure1.png", "#2878b5"), ("figure2.png", "#c82423")]:
        fig, ax = plt.subplots(figsize=(4, 2.5))
        ax.bar(["A", "B"], [12.5, 14.0], color=color)
        ax.set_ylabel("units")
        fig.tight_layout()
        fig.savefig(work / name, dpi=160)
        plt.close(fig)
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(10), Inches(7.5)
    prs.slides.add_slide(prs.slide_layouts[0])
    prs.save(work / "template.pptx")

    plan = {
        "case_id": "synthetic-smoke-test",
        "mode": "create_from_template",
        "template": str(work / "template.pptx"),
        "slide_count": 2,
        "style": {"font_name": "DejaVu Sans", "title_size": 25, "body_size": 18},
        "slides": [
            {"slide": 1, "role": "title", "layout_name": "Title Slide", "title": "Synthetic smoke test", "bullets": [], "notes": "Synthetic title notes.", "evidence_required": False, "evidence_ids": []},
            {"slide": 2, "role": "result", "layout_name": "Title and Content", "title": "Control value is 12.5 units", "bullets": ["Source-linked synthetic test statement"], "visuals": [{"path": str(work / "figure1.png"), "caption": "Figure 1. Synthetic test bars.", "source": "paper.pdf, PDF p. 1"}], "source_line": "Template year 2026", "notes": "Synthetic result notes.", "evidence_ids": ["E001"]}
        ]
    }
    evidence = {"case_id": "synthetic-smoke-test", "claims": [{"id": "E001", "slide": 2, "kind": "result", "claim": "The control value was 12.5 units.", "source_file": "paper.pdf", "pdf_page": 1, "locator": "Results", "quote": "The control value was 12.5 units (n = 3).", "transform": "compressed"}]}
    write_json(work / "plan.json", plan)
    write_json(work / "evidence.json", evidence)
    write_json(work / "numeric_review.json", {"reviews": [{"slide": 2, "number": "2026", "classification": "non_scientific", "reason": "Synthetic structural template year, not a study value."}]})
    write_json(work / "case.json", {"case_id": "synthetic-smoke-test", "output_contract": {"fields": ["case_id", "status", "editable_presentation"]}})

    run([python, str(skill / "scripts/pdf_index.py"), "--pdf", str(work / "paper.pdf"), "--out", str(work / "paper.index.json")])
    run([python, str(skill / "scripts/pdf_visual.py"), "--pdf", str(work / "paper.pdf"), "--page", "1", "--crop-normalized", "0.05,0.2,0.85,0.3", "--out", str(work / "figure-region.png")])
    run([python, str(skill / "scripts/deck_tool.py"), "build", "--plan", str(work / "plan.json"), "--out", str(work / "initial.pptx"), "--report", str(work / "build.json")])
    run([python, str(skill / "scripts/deck_tool.py"), "inspect", "--deck", str(work / "initial.pptx"), "--out", str(work / "initial.inspect.json")])
    inspection = json.loads((work / "initial.inspect.json").read_text(encoding="utf-8"))
    picture = next(shape for shape in inspection["slides"][1]["shapes"] if shape.get("image_sha1"))
    operations = {"operations": [
        {"op": "replace_text", "slide": 2, "shape_id": 2, "old": "Control value", "new": "Synthetic control value", "reason": "Test run-preserving text edit"},
        {"op": "replace_picture", "slide": 2, "shape_id": picture["id"], "path": str(work / "figure2.png"), "alt_text": "Replacement synthetic figure", "reason": "Test picture replacement"},
        {"op": "set_geometry", "slide": 2, "shape_id": picture["id"], "box_inches": [5.2, 1.4, 4.1, 3.8], "reason": "Test local geometry"},
        {"op": "set_notes", "slide": 2, "notes": "Updated synthetic notes.\n\nEvidence: E001", "reason": "Test notes synchronization"}
    ]}
    write_json(work / "edits.json", operations)
    run([python, str(skill / "scripts/deck_tool.py"), "edit", "--input", str(work / "initial.pptx"), "--operations", str(work / "edits.json"), "--out", str(output / "custom_talk.pptx"), "--report", str(output / "edit_operations.json")])
    run([python, str(skill / "scripts/deck_tool.py"), "diff", "--old", str(work / "initial.pptx"), "--new", str(output / "custom_talk.pptx"), "--out", str(output / "version_diff.json")])
    version_diff = json.loads((output / "version_diff.json").read_text(encoding="utf-8"))
    assert any(change["kind"] == "image" for slide in version_diff["slides"] for change in slide.get("changes", [])), "Picture replacement was not observable in diff"
    run([python, str(skill / "scripts/render_deck.py"), "--deck", str(output / "custom_talk.pptx"), "--pdf-name", "custom_talk.pdf", "--out-dir", str(output), "--work-dir", str(work / "render")])
    run([python, str(skill / "scripts/deck_tool.py"), "audit", "--deck", str(output / "custom_talk.pptx"), "--expected-slides", "2", "--out", str(output / "deck_audit.json")])
    run([python, str(skill / "scripts/evidence_audit.py"), "--evidence", str(work / "evidence.json"), "--index", str(work / "paper.index.json"), "--plan", str(work / "plan.json"), "--deck", str(output / "custom_talk.pptx"), "--review", str(work / "numeric_review.json"), "--out", str(output / "evidence_audit.json")])

    wrong_ops = {"operations": [{"op": "replace_text", "slide": 2, "shape_id": 2, "old": "12.5", "new": "99.9", "reason": "Negative test"}]}
    write_json(work / "wrong.json", wrong_ops)
    run([python, str(skill / "scripts/deck_tool.py"), "edit", "--input", str(output / "custom_talk.pptx"), "--operations", str(work / "wrong.json"), "--out", str(work / "wrong.pptx"), "--report", str(work / "wrong_report.json")])
    run([python, str(skill / "scripts/evidence_audit.py"), "--evidence", str(work / "evidence.json"), "--index", str(work / "paper.index.json"), "--plan", str(work / "plan.json"), "--deck", str(work / "wrong.pptx"), "--review", str(work / "numeric_review.json"), "--out", str(work / "wrong_audit.json")], expected=1)
    wrong_audit = json.loads((work / "wrong_audit.json").read_text(encoding="utf-8"))
    assert "99.9" in wrong_audit["slide_coverage"][1]["unsupported_visible_numbers"]

    for name, source in [("slide_plan.json", work / "plan.json"), ("evidence_map.json", work / "evidence.json")]:
        (output / name).write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    write_json(output / "result.json", {"case_id": "synthetic-smoke-test", "status": "partial", "editable_presentation": str(output / "custom_talk.pptx"), "exported_pdf": str(output / "custom_talk.pdf")})
    visual_qa = {"status": "partial", "deck_sha256": sha256(output / "custom_talk.pptx"), "source_comparison_completed": True, "slides": [{"slide": 1, "inspected": False, "status": "pending"}, {"slide": 2, "inspected": False, "status": "pending"}]}
    write_json(output / "visual_qa.json", visual_qa)
    write_json(output / "change_log.json", {"versions": [{"version": "initial", "path": str(work / "initial.pptx")}, {"version": "edited", "path": str(output / "custom_talk.pptx")}], "changes": operations["operations"]})
    write_json(output / "input_manifest.json", {"inputs": [{"file": str(work / "paper.pdf"), "role": "synthetic source"}, {"file": str(work / "template.pptx"), "role": "synthetic template"}]})
    (output / "run_log.md").write_text("Synthetic tool smoke test only; visual inspection intentionally pending.\n", encoding="utf-8")
    run([python, str(skill / "scripts/package_audit.py"), "--case", str(work / "case.json"), "--output-dir", str(output), "--out", str(output / "package_audit.json")], expected=1)
    package = json.loads((output / "package_audit.json").read_text(encoding="utf-8"))
    failed = [check["code"] for check in package["checks"] if check["status"] == "failed"]
    assert failed == ["VISUAL_QA"], failed

    wrong_visual = dict(visual_qa)
    wrong_visual["deck_sha256"] = "0" * 64
    write_json(output / "visual_qa.json", wrong_visual)
    run([python, str(skill / "scripts/package_audit.py"), "--case", str(work / "case.json"), "--output-dir", str(output), "--out", str(output / "package_audit.json")], expected=1)
    package = json.loads((output / "package_audit.json").read_text(encoding="utf-8"))
    assert "VISUAL_QA_DECK_SHA256" in [check["code"] for check in package["checks"] if check["status"] == "failed"]

    write_json(output / "visual_qa.json", visual_qa)
    write_json(output / "result.json", {"case_id": "synthetic-smoke-test", "status": "partial", "editable_presentation": str(output / "missing.pptx"), "exported_pdf": str(output / "custom_talk.pdf")})
    run([python, str(skill / "scripts/package_audit.py"), "--case", str(work / "case.json"), "--output-dir", str(output), "--out", str(output / "package_audit.json")], expected=1)
    package = json.loads((output / "package_audit.json").read_text(encoding="utf-8"))
    failed = [check["code"] for check in package["checks"] if check["status"] == "failed"]
    assert "RESULT_ARTIFACT_PATHS" in failed and "DECK_DISCOVERY" in failed, failed

    empty_notes_plan = dict(plan)
    empty_notes_plan["slides"] = [dict(slide) for slide in plan["slides"]]
    empty_notes_plan["slides"][0]["notes"] = ""
    write_json(work / "empty-notes-plan.json", empty_notes_plan)
    run([python, str(skill / "scripts/deck_tool.py"), "build", "--plan", str(work / "empty-notes-plan.json"), "--out", str(work / "empty-notes.pptx"), "--report", str(work / "empty-notes-report.json")], expected=1)
    print(json.dumps({"status": "passed_except_intentional_visual_pending", "root": str(root), "custom_deck": str(output / "custom_talk.pptx"), "custom_pdf": str(output / "custom_talk.pdf"), "negative_numeric_test": "rejected", "stale_visual_hash_test": "rejected", "wrong_explicit_artifact_test": "rejected", "empty_notes_test": "rejected", "next": "Inspect both full-size PNGs before marking visual_qa passed."}, ensure_ascii=False))


if __name__ == "__main__":
    main()
