#!/usr/bin/env python3
"""Synthetic v5 story, real-render, failure-recovery and negative diagnostic tests.

The fixtures and fault injections are not organizer cases or scientific findings.
The final visual-review manifest is deliberately left pending for the Agent.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches, Pt

import realistic_case_test as fixture


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
from prepare_run import INITIAL_UNCERTAINTY
from run_pipeline import clear_operational_uncertainties


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise TypeError(f"Expected object: {path}")
    return value


def make_spec(case_id: str) -> dict[str, Any]:
    def page(page_id: str, title: str, duration: int, claim_id: str, quote: str, source_page: int, first: str, second: str, transition: str | None) -> dict[str, Any]:
        return {
            "id": page_id, "layout": "Title and Content", "title": title,
            "bullets": [{"text": quote, "claim_ids": [claim_id]}],
            "evidence": [fixture.evidence_entry(claim_id, quote, source_page)],
            "notes": "Synthetic v5 interface fixture; no external scientific inference is made.",
            "duration_sec": duration,
            "notes_beats": [
                {"beat_id": page_id + "-explain", "text": first, "duration_sec": duration // 2, "claim_ids": [claim_id], "visual_ids": []},
                {"beat_id": page_id + "-connect", "text": second, "duration_sec": duration - duration // 2, "claim_ids": [claim_id], "visual_ids": [], **({"transition_to": transition} if transition else {})},
            ],
        }

    slides = [
        page("question", "Research question", 10, "S2C1", fixture.PDF_PAGES[1]["lines"][0], 2, "Pose the DrawnQ question within the three generated conditions, without suggesting external observations.", "Connect the question to the frozen transform before presenting any values.", "method"),
        page("method", "Method and scope", 14, "S2C3", fixture.PDF_PAGES[1]["lines"][2], 2, "Explain that the frozen two-stage transform precedes scoring; this is the only method represented here.", "Move from the method definition to the endpoint results, retaining the synthetic scope.", "results"),
        page("results", "Source-bound results", 22, "S4C4", fixture.PDF_PAGES[3]["lines"][3], 4, "Read the three chart points and reconcile the table rows before comparing C0 with C2.", "State the 2.0-unit endpoint change as a fixture value, not as evidence of significance.", "limitations"),
        page("limitations", "Limitations", 14, "S7C1", fixture.PDF_PAGES[6]["lines"][0], 7, "State that three aggregate synthetic conditions cannot establish significance or causality.", "Carry this restriction into the conclusion instead of treating the endpoint difference as an empirical effect.", "conclusion"),
        page("conclusion", "Fixture-bounded conclusion", 10, "S8C1", fixture.PDF_PAGES[7]["lines"][0], 8, "Conclude only that C2 is 2.0 units above C0 within this synthetic fixture.", "End with the reuse boundary: mechanics and rendering are tested, not scientific validity or official scoring.", None),
    ]
    result = slides[2]
    result["layout_mode"] = "text_figure"
    result["text_width_ratio"] = 0.34
    result["charts"] = [{
        "id": "result-chart", "chart_type": "line", "categories": ["C0", "C1", "C2"],
        "series": [{"name": "Synthetic score", "values": [40.0, 41.2, 42.0]}], "font_pt": 12,
        "caption": "SYNTHETIC native chart; every point has a separate literal source quote.",
        "source": {"source_file": fixture.PDF_NAME, "page": 4},
        "native_visual_review": {"reviewed": True, "reviewer": "agent", "source_supported": True, "scope": "Authored synthetic values only; final rendered review remains pending"},
        "data_points": [fixture.native_datum(0, 40.0), fixture.native_datum(1, 41.2), fixture.native_datum(2, 42.0)],
    }]
    result["tables"] = [{
        "id": "result-table", "columns": ["Condition", "Synthetic score", "n"],
        "rows": [["C0", "40.0", "8"], ["C1", "41.2", "8"], ["C2", "42.0", "8"]], "font_pt": 13,
        "caption": "SYNTHETIC native table; every data row has its own source quote.",
        "source": {"source_file": fixture.PDF_NAME, "page": 5},
        "native_visual_review": {"reviewed": True, "reviewer": "agent", "source_supported": True, "scope": "Authored synthetic values only; final rendered review remains pending"},
        "data_points": [fixture.table_data_row(index) for index in range(3)],
    }]
    result["mapped_existing_text"] = ["Condition", "Synthetic score", "n", "C0", "40.0", "8", "C1", "41.2", "8", "C2", "42.0", "8"]
    for beat in result["notes_beats"]:
        beat["visual_ids"] = ["result-chart", "result-table"]
    slides[3]["uncertainties"] = [fixture.PDF_PAGES[6]["lines"][1]]
    return {
        "case_id": case_id, "synthetic_only": True, "synthetic_label": "SYNTHETIC V5 STORY/RENDER TEST",
        "slide_count": 5, "default_body_font_pt": 18, "min_body_font_pt": 16,
        "story": {
            "research_question": fixture.PDF_PAGES[1]["lines"][0],
            "required_roles": ["question", "method", "result", "limitation", "conclusion"],
            "coverage": [
                {"role": "question", "slide_ids": ["question"], "claim_ids": ["S2C1"]},
                {"role": "method", "slide_ids": ["method"], "claim_ids": ["S2C3"]},
                {"role": "result", "slide_ids": ["results"], "claim_ids": ["S4C4"]},
                {"role": "limitation", "slide_ids": ["limitations"], "claim_ids": ["S7C1"]},
                {"role": "conclusion", "slide_ids": ["conclusion"], "claim_ids": ["S8C1"], "depends_on_roles": ["question", "result", "limitation"], "uses_results": [{"slide_id": "results", "claim_id": "S4C4"}]},
            ],
            "key_results": [{"slide_id": "results", "claim_id": "S4C4"}],
        },
        "slides": slides,
        "uncertainties": ["All values are synthetic interface fixtures; no empirical or benchmark claim is supported."],
    }


def make_inputs(root: Path) -> tuple[Path, Path, Path, Path]:
    inputs = root / "inputs"
    inputs.mkdir(parents=True, exist_ok=True)
    fixture.make_pdf(inputs / fixture.PDF_NAME)
    template = Presentation()
    template.slide_width = Inches(13.333333)
    template.slide_height = Inches(7.5)
    template.core_properties.title = "SYNTHETIC V5 TEMPLATE - NOT AN OFFICIAL TEMPLATE"
    template.save(inputs / "template.pptx")
    case = fixture.make_case()
    case["case_id"] = "synthetic-v5-story-render-recovery"
    case["synthetic_label"] = "SYNTHETIC V5 STORY/RENDER TEST"
    write_json(inputs / "case.json", case)
    spec = make_spec(case["case_id"])
    write_json(root / "deck_spec.json", spec)
    requirements = {
        "case_id": case["case_id"], "expected_slide_count": 5, "expected_duration_sec": 70,
        "duration_tolerance_sec": 0, "require_notes": True, "require_target_template": True,
        "target_template": {"path": str(inputs / "template.pptx"), "sha256": fixture.sha256_file(inputs / "template.pptx")},
    }
    write_json(root / "run_requirements.json", requirements)
    return inputs, inputs / "case.json", root / "deck_spec.json", root / "run_requirements.json"


def native_audit_probe(root: Path, runtime: Path, check: Callable[[bool, str, Any], None]) -> None:
    low = root / "low_resolution.png"
    tiny = root / "tiny_high_dpi.png"
    Image.new("RGB", (100, 80), "white").save(low)
    Image.new("RGB", (50, 30), "white").save(tiny)
    deck = Presentation()
    deck.slide_width = Inches(13.333333)
    deck.slide_height = Inches(7.5)
    slide = deck.slides.add_slide(deck.slide_layouts[1])
    slide.shapes.title.text = "Synthetic native diagnostics"
    table_shape = slide.shapes.add_table(1, 1, Inches(6), Inches(2), Inches(3), Inches(1))
    table_shape.table.cell(0, 0).text = "Small native table text"
    table_shape.table.cell(0, 0).text_frame.paragraphs[0].runs[0].font.size = Pt(8)
    data = CategoryChartData()
    data.categories = ["A"]
    data.add_series("Synthetic", [1.0])
    chart = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(2.8), Inches(4), Inches(2.3), data).chart
    chart.font.size = Pt(8)
    low_picture = slide.shapes.add_picture(str(low), Inches(1), Inches(5.4), width=Inches(1.25), height=Inches(1))
    tiny_picture = slide.shapes.add_picture(str(tiny), Inches(12), Inches(0.5), width=Inches(0.25), height=Inches(0.15))
    for picture in (low_picture, tiny_picture):
        picture._element.nvPicPr.cNvPr.set("descr", "Synthetic effective-DPI probe")
    path = root / "native_audit_probe.pptx"
    deck.save(path)
    report = root / "native_audit_probe.json"
    result = fixture.execute([sys.executable, runtime / "audit_deck.py", "--pptx", path, "--out", report], timeout=60)
    check(result["returncode"] == 0, "native diagnostics remain reviewable warnings", result)
    document = read_json(report)
    codes = {item["code"] for item in document["issues"] if item["severity"] == "warning"}
    check("native_font_below_minimum" in codes, "small native table/chart text is surfaced", sorted(codes))
    check("low_effective_dpi" in codes, "low effective display DPI is surfaced", sorted(codes))
    pictures = [shape["picture"] for shape in document["slides"][0]["shapes"] if "picture" in shape]
    check(any(item.get("effective_dpi") == 80 for item in pictures), "cropped-pixel/display-inch DPI is measured", pictures)
    check(any(item.get("effective_dpi") == 200 for item in pictures), "small high-DPI logo is not rejected by pixel dimensions alone", pictures)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-dir", type=Path)
    args = parser.parse_args()
    root = args.work_dir.resolve() if args.work_dir else Path(tempfile.mkdtemp(prefix="ppt-v5-story-render-"))
    root.mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc).isoformat()
    deadline = time.time() + 900
    records: list[dict[str, Any]] = []

    def check(condition: bool, name: str, details: Any = None) -> None:
        records.append({"name": name, "passed": bool(condition), "details": details})
        print(f"{'PASS' if condition else 'FAIL'} {name}")
        if not condition:
            raise AssertionError(f"{name}: {details}")

    status = "failed"
    error = None
    output: Path | None = None
    work: Path | None = None
    try:
        inputs, case, spec_path, requirements = make_inputs(root)
        runtime = root / "runtime_scripts"
        shutil.copytree(SCRIPTS, runtime, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"), dirs_exist_ok=True)
        # Keep any prior Agent-finalized success immutable. Every test execution
        # gets a fresh mechanical output/work pair instead of resetting it.
        run_root = Path(tempfile.mkdtemp(prefix="mechanical-run-", dir=root))
        output = run_root / "output"
        work = run_root / "pipeline_work"

        def invoke(force_fresh: bool = False) -> dict[str, Any]:
            command = [sys.executable, runtime / "run_pipeline.py", "--case", case, "--input-dir", inputs, "--output-dir", output, "--work-dir", work, "--spec", spec_path, "--template", inputs / "template.pptx", "--requirements", requirements, "--deadline-epoch", str(deadline)]
            if force_fresh:
                command.append("--no-reuse")
            return fixture.execute(command, timeout=max(1, deadline - time.time()))

        first = invoke(force_fresh=True)
        check(first["returncode"] == 0, "fresh five-slide real pipeline", first)
        result = read_json(output / "result.json")
        story = read_json(output / "build" / "story_validation.json")
        fidelity_path = output / "rendered" / "render_fidelity.json"
        fidelity = read_json(fidelity_path)
        check(result.get("status") == "partial", "fresh pipeline remains pending actual visual review", result.get("status"))
        check(story.get("status") == "pass" and story.get("speaker_beats", {}).get("count") == 10, "five roles and ten actual speaker beats validate", story.get("errors"))
        deck = Presentation(str(output / "presentation.pptx"))
        notes = "\n".join(slide.notes_slide.notes_text_frame.text for slide in deck.slides)
        check(all(beat["text"] in notes for page in read_json(spec_path)["slides"] for beat in page["notes_beats"]), "beat text is present in reopened PPTX notes")
        check(fidelity.get("text_coverage", {}).get("status") == "available" and fidelity.get("text_coverage", {}).get("matched_span_count", 0) > 0, "actual PDF body/table text coverage is measured", fidelity.get("text_coverage", {}))
        check(fidelity.get("pdf_text_metrics", {}).get("status") == "available", "actual PDF text sizes are measured with pdftohtml", fidelity.get("pdf_text_metrics", {}))
        metric_pages = {item.get("slide"): item for item in fidelity.get("pdf_text_metrics", {}).get("pages", [])}
        check(metric_pages.get(3, {}).get("minimum_text_size_pt") == 11, "rendered font sizes use PDF points at zoom 1.0", metric_pages.get(3))
        check(bool(fidelity.get("fonts", {}).get("requested_records")) and bool(fidelity.get("fonts", {}).get("actual_pdf_base_fonts")), "requested/resolved and actual PDF fonts are recorded", fidelity.get("fonts", {}))
        check(len(fidelity.get("visual_review", {})) >= 2 and len(read_json(output / "rendered" / "render_report.json").get("output", {}).get("pngs", [])) == 5, "five current PDF-page PNGs exist")

        scientific_text = "External validity is not evaluated; retain this scientific limitation verbatim."
        scientific_object = {"message": "No confidence interval is defined; retain this scientific limitation verbatim."}
        cleanup_probe = {"uncertainties": [INITIAL_UNCERTAINTY, "render failed: injected renderer failure", {"message": "Run remains partial at render: injected renderer failure"}, scientific_text, scientific_object]}
        removed = clear_operational_uncertainties(cleanup_probe, [INITIAL_UNCERTAINTY, "render failed: injected renderer failure", "Run remains partial at render: injected renderer failure"])
        check(removed == 3 and cleanup_probe["uncertainties"] == [scientific_text, scientific_object], "operational cleanup preserves scientific uncertainties verbatim", cleanup_probe)

        valid_spec = read_json(spec_path)
        valid_evidence = read_json(output / "build" / "evidence_map.json")
        pptx_path = output / "presentation.pptx"

        def story_negative(name: str, mutation: Callable[[dict[str, Any], dict[str, Any]], None], expected_code: str, real_case: bool = False) -> None:
            candidate_spec = copy.deepcopy(valid_spec)
            candidate_evidence = copy.deepcopy(valid_evidence)
            mutation(candidate_spec, candidate_evidence)
            candidate_evidence["story"] = candidate_spec.get("story")
            evidence_pages = {page.get("id"): page for page in candidate_evidence.get("slides", [])}
            for page in candidate_spec.get("slides", []):
                if page.get("id") in evidence_pages:
                    evidence_pages[page["id"]]["notes_beats"] = page.get("notes_beats", [])
            directory = root / "negative" / name
            directory.mkdir(parents=True, exist_ok=True)
            candidate_case = read_json(case)
            if real_case:
                candidate_case["synthetic_only"] = False
            write_json(directory / "case.json", candidate_case)
            write_json(directory / "spec.json", candidate_spec)
            write_json(directory / "evidence.json", candidate_evidence)
            command = [sys.executable, runtime / "verify_story.py", "--spec", directory / "spec.json", "--evidence", directory / "evidence.json", "--pptx", pptx_path, "--case", directory / "case.json", "--out", directory / "report.json"]
            completed = fixture.execute(command, timeout=60)
            document = read_json(directory / "report.json")
            codes = {item.get("code") for item in document.get("errors", [])}
            check(completed["returncode"] == 2 and expected_code in codes, name, {"returncode": completed["returncode"], "codes": sorted(codes)})

        story_negative("missing limitation role", lambda spec, evidence: spec["story"].update({"coverage": [item for item in spec["story"]["coverage"] if item["role"] != "limitation"]}), "required_role_uncovered")
        story_negative("conclusion loses result dependency", lambda spec, evidence: next(item for item in spec["story"]["coverage"] if item["role"] == "conclusion").update({"uses_results": []}), "conclusion_key_result_missing")
        story_negative("cross-page visual reference", lambda spec, evidence: spec["slides"][0]["notes_beats"][0].update({"visual_ids": ["result-chart"]}), "beat_visual_cross_page_or_missing")
        story_negative("beat duration mismatch", lambda spec, evidence: spec["slides"][2]["notes_beats"][0].update({"duration_sec": 12}), "speaker_beat_schema")
        story_negative("real case cannot omit story", lambda spec, evidence: spec.pop("story"), "story_required", real_case=True)
        native_audit_probe(root, runtime, check)

        renderer = runtime / "render_deck.py"
        original_renderer = renderer.read_bytes()
        renderer_hash = hashlib.sha256(original_renderer).hexdigest()
        fault_program = '''#!/usr/bin/env python3
import argparse, hashlib, json
from pathlib import Path
p=argparse.ArgumentParser(); p.add_argument("--pptx",type=Path,required=True); p.add_argument("--outdir",type=Path,required=True); p.add_argument("--timeout",type=int,default=1); p.add_argument("--dpi",type=int,default=144); a=p.parse_args()
a.outdir.mkdir(parents=True,exist_ok=True)
pdf=a.outdir/(a.pptx.stem+".pdf")
if pdf.is_file(): pdf.unlink()
sha=hashlib.sha256(a.pptx.read_bytes()).hexdigest()
report={"schema_version":"1.0","status":"failed","source":{"path":str(a.pptx),"sha256":sha,"slide_count":5},"output":{"pdf":None,"pdf_sha256":None,"png_count":0,"pngs":[]},"warnings":[],"errors":[{"stage":"injected_renderer_failure","error":"SYNTHETIC FAULT INJECTION ONLY"}]}
(a.outdir/"render_report.json").write_text(json.dumps(report),encoding="utf-8")
print(json.dumps({"status":"failed","error":"injected renderer failure"}))
raise SystemExit(2)
'''
        try:
            renderer.write_text(fault_program, encoding="utf-8")
            failed = invoke()
            check(failed["returncode"] == 2, "injected renderer failure returns honest failure", failed)
            check(read_json(output / "result.json").get("status") == "partial", "renderer failure preserves contract-valid partial", read_json(output / "result.json").get("status"))
            metrics = read_json(output / "build" / "run_metrics.json")
            cache_hits = [event for event in metrics.get("current_invocation", {}).get("cache_events", []) if event.get("stage") == "build" and event.get("cache_hit") is True]
            check(bool(cache_hits), "failed rendering can reuse only the validated build stage", metrics.get("current_invocation", {}))
            check(metrics.get("request_count") is None, "model request count is not invented", metrics.get("request_count"))
            operational_log = json.loads((work / "operational_uncertainties.json").read_text(encoding="utf-8"))
            check(any("injected renderer failure" in value for value in operational_log), "controller errors are logged separately from scientific limitations", operational_log)
            check(not (output / "rendered" / "presentation.pdf").is_file(), "failed injected render does not leave a stale PDF accepted as current")
        finally:
            renderer.write_bytes(original_renderer)
        check(hashlib.sha256(renderer.read_bytes()).hexdigest() == renderer_hash, "runtime renderer is restored byte-for-byte")
        recovered = invoke()
        check(recovered["returncode"] == 0, "restored renderer completes recovery", recovered)
        check(read_json(output / "rendered" / "render_report.json").get("status") in {"rendered", "rendered_with_warnings"}, "recovery regenerates actual render outputs")
        recovery_metrics = read_json(output / "build" / "run_metrics.json")
        executed_names = {item.get("stage") for item in recovery_metrics.get("current_invocation", {}).get("executed_stages", [])}
        check("render" in executed_names and "render_fidelity" in executed_names and "build" not in executed_names, "recovery rerenders without rebuilding the unchanged editable deck", sorted(executed_names))

        probe = inputs / "runtime_change_probe.txt"
        probe.write_text("Synthetic input-inventory refresh probe; not a scientific source.\n", encoding="utf-8")
        refreshed = invoke()
        check(refreshed["returncode"] == 0, "changed input set completes a fresh mechanical pass", refreshed)
        inventory_text = (work / "input_inventory.json").read_text(encoding="utf-8")
        check(probe.name in inventory_text and hashlib.sha256(probe.read_bytes()).hexdigest() in inventory_text, "existing inventory is refreshed when inputs change")

        # Actual renderer/font fallback probe; the missing family name is intentional.
        font_deck = Presentation(str(pptx_path))
        body = next(shape for shape in font_deck.slides[0].shapes if getattr(shape, "has_text_frame", False) and shape != font_deck.slides[0].shapes.title and shape.text.strip())
        body.text_frame.paragraphs[0].runs[0].font.name = "No Such Academic Font 7391"
        font_pptx = root / "font_probe.pptx"
        font_deck.save(font_pptx)
        font_render = root / "font_render"
        rendered = fixture.execute([sys.executable, runtime / "render_deck.py", "--pptx", font_pptx, "--outdir", font_render], timeout=180)
        check(rendered["returncode"] == 0, "font-substitution probe really renders", rendered)
        font_fidelity_result = fixture.execute([sys.executable, runtime / "render_fidelity.py", "--pptx", font_pptx, "--render-report", font_render / "render_report.json", "--out", font_render / "render_fidelity.json"], timeout=90)
        font_fidelity = read_json(font_render / "render_fidelity.json")
        missing_font = next((item for item in font_fidelity.get("fonts", {}).get("requested_records", []) if item.get("requested") == "No Such Academic Font 7391"), None)
        check(font_fidelity_result["returncode"] == 0 and missing_font is not None and missing_font.get("substitution_suspected") is True, "actual fontconfig/PDF fallback is reported", missing_font)

        # Deliberate stale-content probe: a new text box is absent from the old PDF.
        coverage_deck = Presentation(str(pptx_path))
        sentinel = "UNIQUE PDF COVERAGE SENTINEL 7319"
        coverage_deck.slides[0].shapes.add_textbox(Inches(0.7), Inches(6.4), Inches(8), Inches(0.4)).text = sentinel
        coverage_pptx = root / "coverage_probe.pptx"
        coverage_deck.save(coverage_pptx)
        coverage_dir = root / "coverage_probe"
        coverage_dir.mkdir(exist_ok=True)
        stale_render = read_json(output / "rendered" / "render_report.json")
        stale_render["source"].update({"path": str(coverage_pptx), "sha256": fixture.sha256_file(coverage_pptx), "bytes": coverage_pptx.stat().st_size})
        write_json(coverage_dir / "render_report.json", stale_render)
        coverage_result = fixture.execute([sys.executable, runtime / "render_fidelity.py", "--pptx", coverage_pptx, "--render-report", coverage_dir / "render_report.json", "--out", coverage_dir / "render_fidelity.json"], timeout=90)
        coverage = read_json(coverage_dir / "render_fidelity.json")
        sentinel_records = [item for item in coverage.get("text_coverage", {}).get("records", []) if item.get("text") == sentinel]
        check(coverage_result["returncode"] == 0 and sentinel_records and sentinel_records[0].get("status") == "not_found_in_extracted_page_text", "missing PDF body text is flagged for inspection rather than silently passed", sentinel_records)
        check(any(item.get("stage") == "render_text_not_found" and item.get("slide") == 1 for item in coverage.get("warnings", [])), "missing text warning enters PNG-disposition channel")
        check(fidelity.get("text_contrast", {}).get("status") == "available" and not any(item.get("stage") == "render_text_color_matches_background" for item in fidelity.get("warnings", [])), "legible reviewed-colour deck has no invisible-text warning", fidelity.get("text_contrast", {}).get("pages"))

        # Explicit cover colours and compact native tables are builder features.
        layout_spec = copy.deepcopy(valid_spec)
        layout_spec["slides"][0]["title_color"] = "1A2B3C"
        layout_spec["slides"][2]["tables"][0].update({"height_in": 0.8, "vertical_align": "top"})
        layout_dir = root / "layout_probe"
        write_json(layout_dir / "spec.json", layout_spec)
        layout_build = fixture.execute([sys.executable, runtime / "build_deck.py", "--spec", layout_dir / "spec.json", "--template", inputs / "template.pptx", "--output", layout_dir / "layout.pptx", "--report-dir", layout_dir / "build"], timeout=120)
        layout_report = read_json(layout_dir / "build" / "build_report.json")
        check(layout_build["returncode"] == 0 and layout_report.get("status") == "success", "explicit colour and compact table build succeeds", layout_report.get("errors"))
        layout_deck = Presentation(str(layout_dir / "layout.pptx"))
        title_color = layout_deck.slides[0].shapes.title.text_frame.paragraphs[0].runs[0].font.color.rgb
        table_shape = next(shape for shape in layout_deck.slides[2].shapes if shape.has_table)
        check(str(title_color) == "1A2B3C", "explicit title colour is written into the reopened PPTX", str(title_color))
        check(table_shape.height <= Inches(0.8) + 2000 and table_shape.top <= Inches(2.2), "height_in compacts a native table without stretching it", {"height_in": table_shape.height / 914400, "top_in": table_shape.top / 914400})

        # Invisible-text probe: a white title on the white default template.
        invisible_spec = copy.deepcopy(valid_spec)
        invisible_spec["slides"][0]["title_color"] = "FFFFFF"
        write_json(layout_dir / "invisible_spec.json", invisible_spec)
        fixture.execute([sys.executable, runtime / "build_deck.py", "--spec", layout_dir / "invisible_spec.json", "--template", inputs / "template.pptx", "--output", layout_dir / "invisible.pptx", "--report-dir", layout_dir / "invisible_build"], timeout=120)
        fixture.execute([sys.executable, runtime / "render_deck.py", "--pptx", layout_dir / "invisible.pptx", "--outdir", layout_dir / "invisible_render"], timeout=180)
        fixture.execute([sys.executable, runtime / "render_fidelity.py", "--pptx", layout_dir / "invisible.pptx", "--render-report", layout_dir / "invisible_render" / "render_report.json", "--out", layout_dir / "invisible_render" / "render_fidelity.json"], timeout=90)
        invisible = read_json(layout_dir / "invisible_render" / "render_fidelity.json")
        invisible_warnings = [item for item in invisible.get("warnings", []) if item.get("stage") == "render_text_color_matches_background" and item.get("slide") == 1]
        check(bool(invisible_warnings) and any("Research question" in item.get("text", "") for item in invisible_warnings[0].get("text", [])), "text rendered in its background colour is flagged for PNG inspection", invisible_warnings)

        # A direct table value missing from its own quote is a precise error, not an internal crash.
        def table_mismatch(name: str, mutation: Callable[[dict[str, Any]], None], expected: str) -> None:
            mutated = copy.deepcopy(valid_evidence)
            mutation(next(page for page in mutated["slides"] if page.get("id") == "results"))
            directory = root / "table_mismatch" / name
            write_json(directory / "evidence.json", mutated)
            completed = fixture.execute([sys.executable, runtime / "verify_evidence.py", "--evidence", directory / "evidence.json", "--input-dir", inputs, "--inventory", work / "input_inventory.json", "--pptx", pptx_path, "--out", directory / "report.json"], timeout=90)
            document = read_json(directory / "report.json")
            codes = {item.get("code") for item in document.get("mechanical_checks", {}).get("errors", [])}
            check(completed["returncode"] == 2 and expected in codes and "internal_verification_error" not in codes, name, {"returncode": completed["returncode"], "codes": sorted(codes)})
        table_mismatch("declared row differing from actual cells is reported precisely", lambda page: page["figures"][next(index for index, figure in enumerate(page["figures"]) if figure.get("kind") == "table")]["data_points"][0].update({"values": ["C0", "99.9", "8"]}), "native_table_cells_mismatch")
        table_mismatch("direct value absent from its own quote is reported precisely", lambda page: page["figures"][next(index for index, figure in enumerate(page["figures"]) if figure.get("kind") == "table")]["data_points"][0].update({"quote": "Table row C1 records 41.2 units with n = 8."}), "native_table_value_not_in_quote")

        # Non-research scope: only a quotation from the current case description can exempt research roles.
        def story_run(name: str, mutation: Callable[[dict[str, Any], dict[str, Any]], None]) -> tuple[dict[str, Any], dict[str, Any]]:
            candidate_spec = copy.deepcopy(valid_spec)
            candidate_evidence = copy.deepcopy(valid_evidence)
            mutation(candidate_spec, candidate_evidence)
            candidate_evidence["story"] = candidate_spec.get("story")
            directory = root / "story_scope" / name
            directory.mkdir(parents=True, exist_ok=True)
            candidate_case = read_json(case)
            candidate_case["synthetic_only"] = False
            write_json(directory / "case.json", candidate_case)
            write_json(directory / "spec.json", candidate_spec)
            write_json(directory / "evidence.json", candidate_evidence)
            completed = fixture.execute([sys.executable, runtime / "verify_story.py", "--spec", directory / "spec.json", "--evidence", directory / "evidence.json", "--pptx", pptx_path, "--case", directory / "case.json", "--out", directory / "report.json"], timeout=60)
            return completed, read_json(directory / "report.json")

        def non_research(quote: str) -> Callable[[dict[str, Any], dict[str, Any]], None]:
            def apply(spec: dict[str, Any], evidence: dict[str, Any]) -> None:
                story = spec["story"]
                story.update({"case_kind": "non_research", "justification": {"quote": quote}, "required_roles": ["question", "method"], "key_results": []})
                story["coverage"] = [item for item in story["coverage"] if item["role"] in {"question", "method"}]
            return apply
        case_description = str(read_json(case).get("description", ""))
        completed, document = story_run("sourced_non_research", non_research(case_description))
        check(completed["returncode"] == 0 and document.get("status") == "pass" and document.get("case_kind") == "non_research" and any(item.get("code") == "non_research_story_scope" for item in document.get("warnings", [])), "sourced non-research case passes with the omitted roles recorded", document.get("errors"))
        completed, document = story_run("unsourced_non_research", non_research("This declaration is not present in the case description."))
        check(completed["returncode"] == 2 and "non_research_justification_unsourced" in {item.get("code") for item in document.get("errors", [])}, "non-research scope without a case quotation is rejected", document.get("errors"))
        completed, document = story_run("research_cannot_drop_roles", lambda spec, evidence: None)
        check(completed["returncode"] == 0 and document.get("status") == "pass" and document.get("case_kind") == "research", "a research case keeps every declared role validated", document.get("errors"))

        # Review hints narrow the inspection work; grouped dispositions keep one record per warning code.
        hint_manifest = root / "review_hints" / "slide_reviews.json"
        hint_manifest.parent.mkdir(parents=True, exist_ok=True)
        fixture.execute([sys.executable, runtime / "review_slides.py", "init", "--pptx", pptx_path, "--render-report", output / "rendered" / "render_report.json", "--audit", output / "build" / "audit.json", "--evidence", output / "build" / "evidence_map.json", "--manifest", hint_manifest], timeout=60)
        hint_document = read_json(hint_manifest)
        hints = {item["slide"]: item.get("inspection_hint") for item in hint_document["slides"]}
        check(hints.get(3) == "full_png_required" and hints.get(1) == "contact_sheet_permitted_if_legible", "slides with visuals are marked for full-resolution inspection", hints)
        current = read_json(output / "rendered" / "render_report.json").get("warnings", [])
        grouped: dict[tuple[str, str], list[int]] = {}
        page_less = [{"origin": "render", "code": str(item.get("stage")), "slide": None, "action": "accepted_after_inspection", "reviewer": "agent", "visual_confirmation": True, "reason": "SYNTHETIC VALIDATOR PROBE ONLY; not an actual visual review"} for item in current if isinstance(item, dict) and not isinstance(item.get("slide"), int)]
        for item in current:
            if isinstance(item, dict) and isinstance(item.get("slide"), int):
                grouped.setdefault(("render", str(item.get("stage"))), []).append(item["slide"])
        audit_warnings = read_json(output / "build" / "audit.json").get("issues", [])
        audit_grouped: dict[str, list[int]] = {}
        for item in audit_warnings:
            if isinstance(item, dict) and item.get("severity") == "warning" and isinstance(item.get("slide"), int):
                audit_grouped.setdefault(str(item.get("code")), []).append(item["slide"])
        page_less += [{"origin": "audit", "code": code, "slides": numbers, "action": "accepted_after_inspection", "reviewer": "agent", "visual_confirmation": True, "reason": "SYNTHETIC VALIDATOR PROBE ONLY; not an actual visual review"} for code, numbers in audit_grouped.items()]
        hint_document["warning_dispositions"] = page_less + [{"origin": origin, "code": code, "slides": numbers, "action": "accepted_after_inspection", "reviewer": "agent", "visual_confirmation": True, "reason": "SYNTHETIC VALIDATOR PROBE ONLY; not an actual visual review"} for (origin, code), numbers in grouped.items()]
        write_json(hint_manifest, hint_document)
        fixture.execute([sys.executable, runtime / "review_slides.py", "validate", "--pptx", pptx_path, "--render-report", output / "rendered" / "render_report.json", "--audit", output / "build" / "audit.json", "--manifest", hint_manifest, "--out", hint_manifest.parent / "validation.json"], timeout=60)
        hint_codes = {item.get("code") for item in read_json(hint_manifest.parent / "validation.json").get("errors", [])}
        check("warning_disposition_missing" not in hint_codes and "warning_disposition_targets_stale_issue" not in hint_codes and "slide_review_incomplete" in hint_codes, "grouped dispositions cover same-code warnings while pending slides still fail", sorted(hint_codes))

        status = "passed_mechanical_and_negative_diagnostics_pending_agent_visual_review"
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
        print(f"FAIL: {error}")
    report = {
        "schema_version": "1.0", "status": status, "synthetic_only": True, "started_utc": started,
        "finished_utc": datetime.now(timezone.utc).isoformat(), "work_dir": str(root),
        "output_dir": str(output) if output is not None else None, "pipeline_work_dir": str(work) if work is not None else None,
        "checks": records,
        "check_count": len(records), "passed_checks": sum(item["passed"] for item in records), "error": error,
        "request_count": None, "visual_review": "pending actual Agent inspection of output_dir; fault-probe decks are not release candidates",
        "scope_limit": "Synthetic interfaces, real LibreOffice/Poppler diagnostics and fault recovery only; no scientific correctness, baseline-Agent gain or official score is established",
    }
    write_json(root / "story_render_recovery_report.json", report)
    print(json.dumps({"status": status, "checks": len(records), "report": str(root / "story_render_recovery_report.json")}, ensure_ascii=False))
    return 0 if status.startswith("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
