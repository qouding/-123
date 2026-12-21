#!/usr/bin/env python3
"""Audit actual runtime artifacts and the original case contract, without fixed deck/PDF names."""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image
from pptx import Presentation


def load(path, default=None):
    target = Path(path)
    if not target.is_file():
        return default
    return json.loads(target.read_text(encoding="utf-8"))


def contract_fields(contract):
    if isinstance(contract, list):
        return [item if isinstance(item, str) else item.get("name") for item in contract]
    if isinstance(contract, dict):
        fields = contract.get("fields")
        if isinstance(fields, list):
            return [item if isinstance(item, str) else item.get("name") for item in fields]
        properties = contract.get("properties")
        if isinstance(properties, dict):
            required = contract.get("required")
            return list(required) if isinstance(required, list) else list(properties)
        return [key for key in contract if not key.startswith("$")]
    return []


def resolve(value, output):
    if not isinstance(value, str) or not value:
        return None
    path = Path(value)
    path = path if path.is_absolute() else output / path
    try:
        path = path.expanduser().resolve()
        path.relative_to(output)
    except (ValueError, OSError):
        return None
    return path if path.is_file() else None


def nested_artifact(value, output, suffix, keys=None):
    if isinstance(value, dict):
        for key, item in value.items():
            if keys is None or key in keys:
                if isinstance(item, str) and item.lower().endswith(suffix):
                    found = resolve(item, output)
                    if found:
                        return found
                if isinstance(item, dict) and isinstance(item.get("path"), str):
                    found = resolve(item["path"], output)
                    if found and found.name.lower().endswith(suffix):
                        return found
            found = nested_artifact(item, output, suffix, keys)
            if found:
                return found
    elif isinstance(value, list):
        for item in value:
            found = nested_artifact(item, output, suffix, keys)
            if found:
                return found
    return None


def declares_artifact(value, suffix):
    if isinstance(value, dict):
        return any(declares_artifact(item, suffix) for item in value.values())
    if isinstance(value, list):
        return any(declares_artifact(item, suffix) for item in value)
    return isinstance(value, str) and value.lower().endswith(suffix)


def discover(output, result, suffix, preferred=None, keys=None):
    if preferred:
        return resolve(preferred, output)
    found = nested_artifact(result, output, suffix, keys)
    if found:
        return found
    if declares_artifact(result, suffix):
        return None
    candidates = sorted(output.rglob(f"*{suffix}"), key=lambda p: (len(p.relative_to(output).parts), str(p)))
    return candidates[0] if candidates else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--deck", help="Optional actual deck path override")
    parser.add_argument("--pdf", help="Optional actual PDF path override")
    args = parser.parse_args()
    case = load(args.case, {})
    output = Path(args.output_dir).expanduser().resolve()
    result = load(output / "result.json")
    checks = []

    def add(code, passed, detail=""):
        checks.append({"code": code, "status": "passed" if passed else "failed", "detail": detail})

    add("RESULT_JSON", isinstance(result, dict), "result.json must contain a JSON object")
    if not isinstance(result, dict):
        result = {}
    expected_case = case.get("case_id", case.get("id"))
    add("CASE_ID", expected_case is None or result.get("case_id") == expected_case, f"expected {expected_case!r}")
    fields = [field for field in contract_fields(case.get("output_contract", {})) if field]
    missing_fields = [field for field in fields if field not in result]
    add("OUTPUT_CONTRACT_FIELDS", not missing_fields, f"missing={missing_fields}")

    deck_path = discover(output, result, ".pptx", args.deck, {"editable_presentation", "presentation", "deck", "pptx"})
    render = load(output / "render_report.json", {})
    if not isinstance(render, dict):
        render = {}
    render_pdf = render.get("pdf")
    pdf_hint = args.pdf or (render_pdf.get("path") if isinstance(render_pdf, dict) else None)
    pdf_path = discover(output, result, ".pdf", pdf_hint, {"exported_pdf", "pdf", "export"})
    required = [
        "slide_plan.json", "evidence_map.json", "evidence_audit.json", "deck_audit.json",
        "render_report.json", "visual_qa.json", "change_log.json", "input_manifest.json", "run_log.md",
    ]
    missing_files = [name for name in required if not (output / name).is_file() or (output / name).stat().st_size == 0]
    if deck_path is None:
        missing_files.append("actual .pptx deck")
    if pdf_path is None or pdf_path.stat().st_size == 0:
        missing_files.append("actual .pdf export")
    add("REQUIRED_ARTIFACTS", not missing_files, f"missing_or_empty={missing_files}")

    deck_count = None
    if deck_path:
        try:
            deck_count = len(Presentation(str(deck_path)).slides)
            add("PPTX_OPENABLE", True, f"path={deck_path.name}, slides={deck_count}")
        except Exception as exc:
            add("PPTX_OPENABLE", False, str(exc))
    plan = load(output / "slide_plan.json", {})
    planned_count = len(plan.get("slides", [])) if isinstance(plan, dict) else 0
    if deck_count is not None and planned_count:
        add("PLAN_DECK_SLIDE_COUNT", deck_count == planned_count, f"plan={planned_count}, deck={deck_count}")

    preview_paths = []
    for item in render.get("previews", []):
        found = resolve(item.get("path"), output) if isinstance(item, dict) else None
        if found:
            preview_paths.append(found)
    if not preview_paths:
        preview_paths = sorted(output.rglob("slide-*.png"))
    invalid = []
    for preview in preview_paths:
        try:
            with Image.open(preview) as image:
                image.verify()
        except Exception as exc:
            invalid.append({"file": preview.name, "error": str(exc)})
    add("PNG_PREVIEWS", bool(preview_paths) and not invalid, f"count={len(preview_paths)}, invalid={invalid}")
    if deck_count is not None:
        add("PREVIEW_COUNT_MATCHES_DECK", len(preview_paths) == deck_count, f"pptx={deck_count}, png={len(preview_paths)}")
    add("RENDER_STATUS", render.get("status") == "rendered_requires_visual_inspection", str(render.get("status", "missing")))
    add("RENDER_PAGE_COUNT", deck_count is None or render.get("page_count") == deck_count, f"render={render.get('page_count')}, deck={deck_count}")
    if pdf_path:
        agreement = not render_pdf or (isinstance(render_pdf, dict) and resolve(render_pdf.get("path"), output) == pdf_path)
        add("PDF_RENDER_AGREEMENT", agreement, str(pdf_path))

    evidence = load(output / "evidence_audit.json", {})
    add("EVIDENCE_AUDIT", evidence.get("status") == "passed", str(evidence.get("status", "missing")))
    deck_audit = load(output / "deck_audit.json", {})
    add("DECK_AUDIT", deck_audit.get("automated_status") == "passed", str(deck_audit.get("automated_status", "missing")))
    visual = load(output / "visual_qa.json", {})
    visual_slides = visual.get("slides", [])
    visual_ok = visual.get("status") == "passed" and bool(visual_slides)
    visual_ok = visual_ok and all(item.get("inspected") is True and item.get("status") == "passed" for item in visual_slides)
    if deck_count is not None:
        visual_ok = visual_ok and len(visual_slides) == deck_count
    add("VISUAL_QA", visual_ok, "Requires status=passed and one inspected, passed record per slide")
    all_passed = all(item["status"] == "passed" for item in checks)
    add("SUCCESS_STATUS_CONSISTENT", result.get("status") != "success" or all_passed, "success cannot precede failed/missing checks")
    report = {
        "status": "passed" if all(item["status"] == "passed" for item in checks) else "failed",
        "output_dir": str(output),
        "deck": str(deck_path) if deck_path else None,
        "pdf": str(pdf_path) if pdf_path else None,
        "preview_count": len(preview_paths),
        "output_contract_fields": fields,
        "checks": checks,
        "scope": "Artifact and contract checks only; no score or scientific-quality certification.",
        "audited_at": datetime.now(timezone.utc).isoformat(),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"out": str(out), "status": report["status"], "failed_checks": [c["code"] for c in checks if c["status"] == "failed"]}, ensure_ascii=False))
    raise SystemExit(0 if report["status"] == "passed" else 1)


if __name__ == "__main__":
    main()
