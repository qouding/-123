#!/usr/bin/env python3
"""Synthetic software regression test; does not measure scientific presentation quality."""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.util import Inches

from deck_tools import dump_json, load_json
from evidence_audit import evaluate_expression, normalized_quote


def run(command: list[str]) -> subprocess.CompletedProcess:
    result = subprocess.run(command, capture_output=True, text=True, timeout=180)
    if result.returncode:
        raise RuntimeError(f"Command failed ({result.returncode}): {' '.join(command)}\n{result.stdout}\n{result.stderr}")
    return result


def synthetic_evidence(evidence_id: str) -> dict:
    return {"evidence_id": evidence_id, "source_id": "synthetic-paper", "kind": "section", "page": 1, "section": "Synthetic software fixture", "supports": "Software-only test content", "verification": "synthetic_example_only"}


def create_edit_fixture(root: Path) -> tuple[Path, dict]:
    source = root / "edit-source.pptx"
    prs = Presentation()
    first = prs.slides.add_slide(prs.slide_layouts[1])
    first.shapes.title.text = "Original title"
    body = first.placeholders[1].text_frame
    body.text = "old "
    paragraph = body.paragraphs[0]
    paragraph.runs[0].text = "old "
    paragraph.runs[0].font.bold = True
    second_run = paragraph.add_run()
    second_run.text = "word old word"
    second_run.font.italic = True
    second = prs.slides.add_slide(prs.slide_layouts[1])
    second.shapes.title.text = "Evidence slide"
    second.placeholders[1].text = "Original body"
    old_image = root / "old.png"
    new_image = root / "new.png"
    Image.new("RGB", (200, 100), "#CC3333").save(old_image)
    Image.new("RGB", (400, 200), "#3333CC").save(new_image)
    picture = second.shapes.add_picture(str(old_image), Inches(6), Inches(2), Inches(3), Inches(1.5))
    picture.name = "EvidencePicture"
    picture.crop_left, picture.crop_right, picture.crop_top, picture.crop_bottom = 0.05, 0.06, 0.04, 0.03
    table = second.shapes.add_table(2, 2, Inches(1), Inches(2), Inches(3), Inches(1)).table
    table.cell(0, 0).text = "Method"
    table.cell(0, 1).text = "Value"
    table.cell(1, 0).text = "Synthetic"
    table.cell(1, 1).text = "old"
    table_shape = next(shape for shape in second.shapes if shape.has_table)
    table_shape.name = "DataTable"
    third = prs.slides.add_slide(prs.slide_layouts[1])
    third.shapes.title.text = "Delete me"
    third.placeholders[1].text = "Unique redundant slide text"
    prs.save(source)
    operations = {"operations": [
        {"op": "set_text", "slide": 1, "placeholder_idx": 0, "text": "Edited title", "reason": "Synthetic title edit"},
        {"op": "replace_text", "slide": 1, "placeholder_idx": 1, "find": "old word", "replace": "new old", "all": True, "reason": "Cross-run replacement"},
        {"op": "replace_image", "slide": 2, "shape_name": "EvidencePicture", "path": str(new_image), "alt_text": "Synthetic replacement", "reason": "Image relationship test"},
        {"op": "set_cell", "slide": 2, "shape_name": "DataTable", "row": 1, "column": 1, "text": "2.0 arbitrary-unit", "reason": "Native table edit"},
        {"op": "set_notes", "slide": 1, "text": "Synthetic edited speaker notes", "append": False},
        {"op": "move_slide", "from": 2, "to": 1, "reason": "Synthetic order test"},
        {"op": "delete_slide", "match_slide_text": "Unique redundant slide text", "reason": "Synthetic deletion test"}
    ]}
    operations_path = root / "edits.json"
    dump_json(operations_path, operations)
    expected = {"left": picture.left, "top": picture.top, "width": picture.width, "height": picture.height, "crop": [picture.crop_left, picture.crop_right, picture.crop_top, picture.crop_bottom]}
    return source, {"operations_path": operations_path, "new_image": new_image, "geometry": expected}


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
        # A contract-valid result must exist before paper interpretation or deck generation.
        dump_json(root / "run_record.json", {"case_id": "synthetic-interface-example", "started_at_utc": datetime.now(timezone.utc).isoformat(), "uncertainties": [], "change_records": []})
        run([sys.executable, str(scripts / "finalize_result.py"), "--case", str(examples / "case.example.json"), "--output-dir", str(root), "--status", "partial", "--uncertainty", "Synthetic initialization; artifacts pending"])
        early = load_json(root / "result.json")
        checks["early_partial_result_created"] = early["status"] == "partial"
        checks["early_contract_preserved"] = early.get("custom_required_field") == "preserve-this-example-value"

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
            work_renders = root / "work" / "rendered"
            run([sys.executable, str(scripts / "render_check.py"), "--pptx", str(pptx), "--spec", str(spec), "--out", str(work_renders), "--delivery-dir", str(root / "rendered"), "--report", str(root / "render_report.json")])
            checks["real_pdf_exported"] = (root / "presentation.pdf").is_file()
            checks["two_real_png_renders"] = len(list(work_renders.glob("slide-*.png"))) == 2
            delivered = root / "rendered"
            checks["single_contact_sheet_delivered"] = (delivered / "contact-sheet.png").is_file() and not list(delivered.glob("slide-*.png"))
        else:
            dump_json(root / "render_report.json", {"technical_status": "not_run", "visual_inspection": {"status": "not_performed"}})
        current_record = load_json(root / "run_record.json")
        current_record.setdefault("change_records", []).append({"operation": "synthetic_self_test", "detail": "Software-only test; no scientific or visual approval asserted."})
        dump_json(root / "run_record.json", current_record)
        run([sys.executable, str(scripts / "finalize_result.py"), "--case", str(examples / "case.example.json"), "--output-dir", str(root), "--status", "complete"])
        result = load_json(root / "result.json")
        checks["unaudited_complete_downgrades_to_partial"] = result["status"] == "partial"
        checks["custom_contract_field_preserved"] = result.get("custom_required_field") == "preserve-this-example-value"
        checks["contract_presentation_populated"] = result.get("presentation") == "presentation.pptx"
        checks["first_deck_timestamp_recorded"] = bool(load_json(root / "run_record.json").get("first_deck_generated_at_utc"))
        efficiency = result.get("efficiency_record", {})
        checks["efficiency_runtime_record_computed"] = efficiency.get("seconds_to_first_deck") is not None and efficiency.get("total_runtime_seconds") is not None and efficiency.get("deck_build_event_count", 0) >= 1
        if not args.skip_render:
            review_command = [sys.executable, str(scripts / "finalize_result.py"), "--case", str(examples / "case.example.json"), "--output-dir", str(root), "--status", "complete"]
            run(review_command + ["--visual-inspected-pages", "1-2", "--scientific-audited-pages", "1-2", "--review-note", "Synthetic interface attestation only"])
            result = load_json(root / "result.json")
            checks["explicit_full_reviews_enable_complete"] = result["status"] == "complete" and result["verification"]["expected_final_pages"] == [1, 2]
            run(review_command + ["--visual-inspected-pages", "1", "--scientific-audited-pages", "1-2"])
            checks["incomplete_visual_coverage_downgrades"] = load_json(root / "result.json")["status"] == "partial"
            complete_mapping = load_json(root / "evidence_map.json")
            incomplete_mapping = dict(complete_mapping)
            incomplete_mapping["mapped_slide_numbers"] = [1]
            dump_json(root / "evidence_map.json", incomplete_mapping)
            run(review_command + ["--visual-inspected-pages", "1-2", "--scientific-audited-pages", "1-2"])
            checks["incomplete_evidence_coverage_downgrades"] = load_json(root / "result.json")["status"] == "partial"
            dump_json(root / "evidence_map.json", complete_mapping)
            shutil.copy2(work_renders / "slide-001.png", root / "rendered" / "slide-001.png")
            run(review_command + ["--visual-inspected-pages", "1-2", "--scientific-audited-pages", "1-2"])
            checks["extra_slide_png_delivery_downgrades"] = load_json(root / "result.json")["status"] == "partial"
            (root / "rendered" / "slide-001.png").unlink()

        # Local starting-deck editing, including cross-run text and image geometry.
        fixture, fixture_data = create_edit_fixture(root)
        edited = root / "edited.pptx"
        edit_report = root / "edit_operations.json"
        run([sys.executable, str(scripts / "edit_deck.py"), "--input", str(fixture), "--operations", str(fixture_data["operations_path"]), "--out", str(edited), "--report", str(edit_report)])
        edited_deck = Presentation(edited)
        first = edited_deck.slides[1]
        body = first.placeholders[1]
        checks["local_cross_run_text_and_format"] = body.text == "new old new old" and body.text_frame.paragraphs[0].runs[0].font.bold is True
        picture = next(shape for shape in edited_deck.slides[0].shapes if shape.name == "EvidencePicture")
        expected_geometry = fixture_data["geometry"]
        actual_geometry = {"left": picture.left, "top": picture.top, "width": picture.width, "height": picture.height, "crop": [picture.crop_left, picture.crop_right, picture.crop_top, picture.crop_bottom]}
        checks["local_image_geometry_preserved"] = actual_geometry == expected_geometry
        edited_table = next(shape for shape in edited_deck.slides[0].shapes if shape.name == "DataTable")
        checks["local_native_table_cell"] = edited_table.table.cell(1, 1).text == "2.0 arbitrary-unit"
        checks["local_move_delete_and_notes"] = len(edited_deck.slides) == 2 and edited_deck.slides[0].shapes.title.text == "Evidence slide" and first.shapes.title.text == "Edited title" and "Synthetic edited speaker notes" in first.notes_slide.notes_text_frame.text
        edit_data = load_json(edit_report)
        checks["local_masters_and_change_records"] = edit_data["master_count_before"] == edit_data["master_count_after"] and len(edit_data["change_records"]) == 7

        # Multi-block content follows the actual template body placeholder.
        template_path = root / "template.pptx"
        template = Presentation()
        guide = template.slide_layouts[1].placeholders[1]
        guide.left, guide.top, guide.width, guide.height = Inches(1.0), Inches(1.7), Inches(8.0), Inches(3.4)
        template.save(template_path)
        templated_path = root / "templated.pptx"
        run([sys.executable, str(scripts / "build_deck.py"), "--spec", str(spec), "--template", str(template_path), "--output", str(templated_path), "--mode", "new"])
        templated = Presentation(templated_path)
        bullet = next(shape for shape in templated.slides[1].shapes if shape.name == "EG_Bullets")
        table_shape = next(shape for shape in templated.slides[1].shapes if shape.name == "EG_Table")
        checks["template_body_bounds_used"] = bullet.left == guide.left and bullet.top == guide.top and table_shape.left + table_shape.width <= guide.left + guide.width + 100 and table_shape.top >= guide.top

        # Retained slides receive evidence records and template title inheritance remains intact.
        adapt_spec = {
            "schema_version": "1.0", "case_id": "synthetic-adapt", "source_documents": [{"source_id": "synthetic-paper", "path": "/input/SYNTHETIC.pdf"}],
            "constraints": {"exact_slides": 2, "mode": "adapt"},
            "slides": [{"id": "A1", "title": "Rebuilt evidence slide", "claim": "Synthetic targeted adaptation", "target_slide": 1, "clear_content": True, "blocks": [{"type": "callout", "text": "Synthetic replacement"}], "evidence": [synthetic_evidence("A-E1")], "notes": "Synthetic targeted notes"}],
            "unchanged_slide_evidence": [{"slide_number": 2, "title": "Edited title", "claim": "Synthetic retained claim", "evidence": [synthetic_evidence("A-E2")]}]
        }
        adapt_spec_path = root / "adapt.json"
        dump_json(adapt_spec_path, adapt_spec)
        adapted_path = root / "adapted.pptx"
        run([sys.executable, str(scripts / "build_deck.py"), "--spec", str(adapt_spec_path), "--starting-deck", str(edited), "--output", str(adapted_path), "--mode", "adapt"])
        adapted = Presentation(adapted_path)
        adapted_map = load_json(root / "evidence_map.json")
        checks["adapt_all_final_slides_mapped"] = [item["slide_number"] for item in adapted_map["slides"]] == [1, 2]
        title_runs = adapted.slides[1].shapes.title.text_frame.paragraphs[0].runs
        checks["adapt_title_style_inherited"] = all(run.font.size is None and run.font.color.type is None for run in title_runs)

        checks["quote_unicode_and_linebreak_normalization"] = normalized_quote("inter-\nnational — result") == "international - result" and normalized_quote("SYNTHETIC · TEST") == "SYNTHETIC - TEST"
        checks["derivation_safe_recalculation"] = evaluate_expression("(after-before)/before", {"before": 1.0, "after": 2.0}) == 1.0

        # Real PDF extraction, selective rendering, and full evidence-audit path.
        import fitz
        pdf_path = root / "audit-source.pdf"
        pdf = fitz.open()
        pdf.new_page().insert_text((72, 72), "Synthetic title page", fontsize=14)
        second_page = pdf.new_page()
        second_page.insert_text((72, 72), "Table 1 Synthetic values in arbitrary-unit.", fontsize=12)
        second_page.insert_text((72, 110), "Baseline A 1.0 arbitrary-unit; Method B 2.0 arbitrary-unit.", fontsize=11)
        pdf.save(pdf_path)
        pdf.close()
        source_index_dir = root / "pdf-index"
        run([sys.executable, str(scripts / "extract_pdf.py"), "--pdf", str(pdf_path), "--source-id", "audit-paper", "--out", str(source_index_dir), "--no-render"])
        checks["pdf_text_only_first_pass"] = not list((source_index_dir / "page_images").glob("*.png")) if (source_index_dir / "page_images").exists() else True
        run([sys.executable, str(scripts / "extract_pdf.py"), "--pdf", str(pdf_path), "--source-id", "audit-paper", "--out", str(source_index_dir), "--render-pages", "2"])
        checks["pdf_selected_page_rendering"] = (source_index_dir / "page_images" / "page-002.png").is_file() and not (source_index_dir / "page_images" / "page-001.png").exists()
        audit_dir = root / "audit"
        audit_spec = {"schema_version": "1.0", "case_id": "synthetic-audit", "source_documents": [{"source_id": "audit-paper", "path": str(pdf_path)}], "slides": [{
            "id": "D1", "title": "Synthetic derived evidence", "claim": "A synthetic derived 100% increase", "blocks": [{"type": "callout", "text": "Derived change: 100%"}],
            "evidence": [{"evidence_id": "D-E1", "source_id": "audit-paper", "kind": "table", "page": 2, "label": "Table 1", "quote": "Baseline A 1.0 arbitrary-unit; Method B 2.0 arbitrary-unit.", "supports": "Synthetic derived change", "derivation": {"expression": "(after-before)/before", "inputs": {"before": 1.0, "after": 2.0}, "result": 1.0, "units": "fraction displayed as 100%", "rounding": "exact"}}],
            "notes": "Synthetic derivation explanation only"
        }]}
        audit_spec_path = root / "audit.json"
        dump_json(audit_spec_path, audit_spec)
        audit_deck_path = audit_dir / "presentation.pptx"
        run([sys.executable, str(scripts / "build_deck.py"), "--spec", str(audit_spec_path), "--output", str(audit_deck_path), "--mode", "new"])
        run([sys.executable, str(scripts / "evidence_audit.py"), "--evidence", str(audit_dir / "evidence_map.json"), "--index", "audit-paper=" + str(source_index_dir / "source_index.json"), "--deck", str(audit_deck_path), "--out", str(audit_dir / "evidence_audit.json")])
        checks["evidence_audit_real_pdf_passed"] = load_json(audit_dir / "evidence_audit.json")["status"] == "passed"
        negative_deck = Presentation(audit_deck_path)
        callout = next(shape for shape in negative_deck.slides[0].shapes if shape.name == "EG_Callout")
        callout.text_frame.text = "Unsupported 3.0 arbitrary-unit"
        negative_path = audit_dir / "negative.pptx"
        negative_deck.save(negative_path)
        negative = subprocess.run([sys.executable, str(scripts / "evidence_audit.py"), "--evidence", str(audit_dir / "evidence_map.json"), "--index", "audit-paper=" + str(source_index_dir / "source_index.json"), "--deck", str(negative_path), "--out", str(audit_dir / "negative_audit.json")], capture_output=True, text=True, timeout=60)
        negative_report = load_json(audit_dir / "negative_audit.json")
        checks["evidence_audit_rejects_unsupported_number"] = negative.returncode == 1 and negative_report["slides"][0]["unsupported_visible_numbers"] == ["3.0"]

        current_record = load_json(root / "run_record.json")
        current_record.setdefault("change_records", []).extend(edit_data["change_records"])
        dump_json(root / "run_record.json", current_record)
        run([sys.executable, str(scripts / "finalize_result.py"), "--case", str(examples / "case.example.json"), "--output-dir", str(root), "--status", "complete"])
        final_efficiency = load_json(root / "result.json").get("efficiency_record", {})
        checks["efficiency_changed_pages_recorded"] = final_efficiency.get("recorded_changed_page_count") == 3 and final_efficiency.get("pages_with_recorded_changes") == [1, 2, 3]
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
