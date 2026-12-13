#!/usr/bin/env python3
"""Synthetic software regression test; does not measure scientific presentation quality."""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from pptx import Presentation

from deck_tools import dump_json, load_json


def run(command: list[str]) -> subprocess.CompletedProcess:
    result = subprocess.run(command, capture_output=True, text=True, timeout=180)
    if result.returncode:
        raise RuntimeError(f"Command failed ({result.returncode}): {' '.join(command)}\n{result.stdout}\n{result.stderr}")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep", help="Optional directory for retained synthetic outputs")
    parser.add_argument("--skip-render", action="store_true")
    parser.add_argument("--report", help="Optional JSON report path")
    args = parser.parse_args()
    skill = Path(__file__).resolve().parent.parent
    scripts = skill / "scripts"
    examples = skill / "examples"
    temporary = None
    if args.keep:
        root = Path(args.keep).resolve()
        root.mkdir(parents=True, exist_ok=True)
    else:
        temporary = tempfile.TemporaryDirectory(prefix="eg-skill-self-test-")
        root = Path(temporary.name)
    checks: dict[str, bool] = {}
    try:
        pptx = root / "presentation.pptx"
        spec = examples / "deck_spec.example.json"
        run([sys.executable, str(scripts / "build_deck.py"), "--spec", str(spec), "--output", str(pptx), "--mode", "new"])
        deck = Presentation(pptx)
        checks["pptx_reopens_with_two_slides"] = len(deck.slides) == 2
        checks["native_table_present"] = any(shape.has_table for shape in deck.slides[1].shapes)
        checks["notes_survive_reopen"] = all("SPEAKER NOTES" in slide.notes_slide.notes_text_frame.text for slide in deck.slides)
        mapping = load_json(root / "evidence_map.json")
        checks["evidence_ids_resolve"] = len({item["evidence_id"] for slide in mapping["slides"] for item in slide["evidence"]}) == 2
        shutil.copyfile(spec, root / "deck_spec.json")
        if not args.skip_render:
            run([sys.executable, str(scripts / "render_check.py"), "--pptx", str(pptx), "--spec", str(spec), "--out", str(root / "rendered"), "--report", str(root / "render_report.json")])
            checks["real_pdf_exported"] = (root / "presentation.pdf").is_file()
            checks["two_real_png_renders"] = len(list((root / "rendered").glob("slide-*.png"))) == 2
        else:
            dump_json(root / "render_report.json", {"technical_status": "not_run", "visual_inspection": {"status": "not_performed"}})
        dump_json(root / "run_record.json", {"case_id": "synthetic-interface-example", "uncertainties": [], "change_records": [{"operation": "synthetic_self_test", "detail": "Software-only test; no scientific or visual approval asserted."}]})
        run([sys.executable, str(scripts / "finalize_result.py"), "--case", str(examples / "case.example.json"), "--output-dir", str(root), "--status", "complete"])
        result = load_json(root / "result.json")
        checks["unaudited_complete_downgrades_to_partial"] = result["status"] == "partial"
        checks["custom_contract_field_preserved"] = result.get("custom_required_field") == "preserve-this-example-value"
        checks["contract_presentation_populated"] = result.get("presentation") == "presentation.pptx"
        report = {
            "test_type": "synthetic_software_regression_only",
            "root": str(root),
            "checks": checks,
            "passed": all(checks.values()),
            "scientific_quality_tested": False,
            "visual_inspection_performed_by_this_script": False,
        }
        if args.report:
            dump_json(args.report, report)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["passed"] else 1
    finally:
        if temporary is not None:
            temporary.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
