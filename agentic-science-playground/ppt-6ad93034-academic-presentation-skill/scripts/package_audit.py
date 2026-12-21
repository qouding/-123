#!/usr/bin/env python3
"""Audit actual runtime artifacts and the original case contract, without fixed deck/PDF names."""

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image
from pptx import Presentation


DECK_KEYS = {"editable_presentation", "presentation", "deck", "pptx"}
PDF_KEYS = {"exported_pdf", "pdf", "export"}
ARTIFACT_KEYS = DECK_KEYS | PDF_KEYS | {
    "preview", "previews", "contact_sheet", "slide_plan", "evidence_map", "render_report",
    "visual_qa", "evidence_audit", "versions", "changes", "run_log",
}
JSON_TYPES = {"string", "number", "integer", "boolean", "object", "array", "null"}


def load(path, default=None):
    target = Path(path)
    if not target.is_file():
        return default
    return json.loads(target.read_text(encoding="utf-8"))


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def parse_contract(contract):
    errors = []
    for _ in range(2):
        if not isinstance(contract, str):
            break
        try:
            contract = json.loads(contract)
        except (TypeError, ValueError) as exc:
            errors.append(f"output_contract is not valid stringified JSON: {exc}")
            return contract, errors
    if isinstance(contract, str):
        errors.append("output_contract JSON must describe an object or field list")
    elif not isinstance(contract, (dict, list)):
        errors.append("output_contract must be an object, field list, or stringified JSON")
    return contract, errors


def field_schema(value):
    if isinstance(value, dict):
        schema = value.get("schema") if isinstance(value.get("schema"), dict) else value
        return schema
    if isinstance(value, str) and value.lower() in JSON_TYPES:
        return {"type": value.lower()}
    return {}


def contract_specifications(contract):
    """Return required names, per-field schemas, and malformed-contract errors."""
    contract, errors = parse_contract(contract)
    schemas = {}

    def add_item(item):
        if isinstance(item, str):
            schemas[item] = {}
        elif isinstance(item, dict):
            name = item.get("name", item.get("field"))
            if isinstance(name, str) and name:
                schemas[name] = field_schema(item)
            else:
                errors.append(f"field descriptor has no valid name: {item!r}")
        else:
            errors.append(f"invalid field descriptor: {item!r}")

    if isinstance(contract, list):
        for item in contract:
            add_item(item)
    elif isinstance(contract, dict):
        fields_value = contract.get("fields")
        properties = contract.get("properties")
        if fields_value is not None:
            if isinstance(fields_value, list):
                for item in fields_value:
                    add_item(item)
            elif isinstance(fields_value, dict):
                for name, spec in fields_value.items():
                    if isinstance(name, str) and name:
                        schemas[name] = field_schema(spec)
                    else:
                        errors.append(f"invalid field name: {name!r}")
            else:
                errors.append("output_contract.fields must be an object or list")
        elif isinstance(properties, dict):
            required = contract.get("required")
            required_names = set(required) if isinstance(required, list) else set(properties)
            for name, spec in properties.items():
                if not isinstance(name, str):
                    errors.append(f"invalid property name: {name!r}")
                    continue
                if name in required_names:
                    schemas[name] = field_schema(spec)
                elif isinstance(spec, dict) and "type" in spec:
                    # Optional properties need not exist, but must have the declared type when present.
                    schemas[name] = {**field_schema(spec), "_optional": True}
        else:
            metadata = {"title", "description", "type", "required", "additionalProperties", "artifacts"}
            for key, spec in contract.items():
                if not key.startswith("$") and key not in metadata:
                    schemas[key] = field_schema(spec)
    required_fields = [name for name, schema in schemas.items() if not schema.get("_optional")]
    return required_fields, schemas, errors


def contract_fields(contract):
    return contract_specifications(contract)[0]


def json_type_matches(value, expected):
    if isinstance(expected, list):
        return any(json_type_matches(value, item) for item in expected)
    if not isinstance(expected, str):
        return True
    expected = expected.lower()
    if expected == "string":
        return isinstance(value, str)
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "null":
        return value is None
    return True


def declared_path(value, output):
    if not isinstance(value, str) or not value.strip():
        return None
    path = Path(value).expanduser()
    path = path if path.is_absolute() else output / path
    try:
        path = path.resolve()
        path.relative_to(output)
    except (ValueError, OSError):
        return None
    return path


def resolve(value, output):
    path = declared_path(value, output)
    return path if path and path.is_file() else None


def keyed_values(value):
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict) and isinstance(value.get("path"), str):
        return [value["path"]]
    if isinstance(value, list):
        found = []
        for item in value:
            if isinstance(item, str):
                found.append(item)
            elif isinstance(item, dict) and isinstance(item.get("path"), str):
                found.append(item["path"])
        return found
    return []


def collect_declarations(value, keys):
    found = []
    if isinstance(value, dict):
        for key, item in value.items():
            if key in keys:
                found.extend(keyed_values(item))
            found.extend(collect_declarations(item, keys))
    elif isinstance(value, list):
        for item in value:
            found.extend(collect_declarations(item, keys))
    return found


def discover(output, result, suffix, preferred=None, keys=None, extra=None):
    """Resolve explicit pointers strictly; otherwise accept exactly one filesystem candidate."""
    declarations = [preferred] if preferred is not None else collect_declarations(result, keys or set())
    if preferred is None and extra:
        declarations.extend(extra)
    problems = []
    if declarations:
        paths = set()
        for raw in declarations:
            path = declared_path(raw, output)
            if path is None:
                problems.append(f"invalid or outside output_dir: {raw!r}")
            elif not path.name.lower().endswith(suffix):
                problems.append(f"explicit path does not end with {suffix}: {raw}")
            elif not path.is_file() or path.stat().st_size == 0:
                problems.append(f"explicit path missing or empty: {raw}")
            else:
                paths.add(path)
        if problems:
            return None, problems
        if len(paths) != 1:
            problems.append(f"conflicting explicit paths: {sorted(str(path) for path in paths)}")
            return None, problems
        return next(iter(paths)), []

    candidates = sorted(
        (path for path in output.rglob("*") if path.is_file() and path.name.lower().endswith(suffix)),
        key=lambda p: (len(p.relative_to(output).parts), str(p)),
    )
    if len(candidates) > 1:
        relative = [str(path.relative_to(output)) for path in candidates]
        return None, [f"no unambiguous explicit path; multiple candidates: {relative}"]
    return (candidates[0] if candidates else None), []


def validate_result_artifacts(result, output):
    """Check declared output paths, while ignoring descriptive strings in artifacts objects."""
    problems = []
    seen = set()

    def check(raw, label):
        marker = (label, raw)
        if marker in seen:
            return
        seen.add(marker)
        path = declared_path(raw, output)
        if path is None:
            problems.append(f"{label}: invalid or outside output_dir: {raw!r}")
        elif not path.is_file() or path.stat().st_size == 0:
            problems.append(f"{label}: missing or empty: {raw}")

    def walk(value, inside_artifacts=False):
        if not isinstance(value, dict):
            return
        for key, item in value.items():
            now_inside_artifacts = inside_artifacts or key == "artifacts"
            if key in ARTIFACT_KEYS:
                # package_audit is being created by this run and need not pre-exist.
                if key == "previews" and isinstance(item, list):
                    for index, raw in enumerate(keyed_values(item)):
                        check(raw, f"previews[{index}]")
                elif key in {"versions", "changes"} and isinstance(item, list):
                    pass
                else:
                    for raw in keyed_values(item):
                        check(raw, key)
            elif inside_artifacts and isinstance(item, dict) and isinstance(item.get("path"), str):
                # A path member is an explicit pointer even for a custom artifact name.
                check(item["path"], f"artifacts.{key}.path")
            if isinstance(item, dict):
                walk(item, now_inside_artifacts)

    walk(result)
    return problems


def provenance_entry(report, name):
    containers = [report]
    for key in ("inputs", "provenance"):
        if isinstance(report.get(key), dict):
            containers.append(report[key])
    for container in containers:
        for key in (name, f"{name}_path"):
            if key in container:
                return container[key]
    return None


def provenance_path(entry):
    if isinstance(entry, str):
        return entry
    if isinstance(entry, dict) and isinstance(entry.get("path"), str):
        return entry["path"]
    return None


def existing_unrestricted_path(raw, output):
    if not isinstance(raw, str) or not raw:
        return None
    path = Path(raw).expanduser()
    path = path if path.is_absolute() else output / path
    try:
        path = path.resolve()
    except OSError:
        return None
    return path if path.is_file() else None


def evidence_provenance_problems(evidence, plan, plan_path, deck_path, output, deck_count):
    problems = []
    plan_entry = provenance_entry(evidence, "plan")
    deck_entry = provenance_entry(evidence, "deck")
    plan_raw = provenance_path(plan_entry)
    deck_raw = provenance_path(deck_entry)
    observed_plan = existing_unrestricted_path(plan_raw, output)
    observed_deck = existing_unrestricted_path(deck_raw, output)
    if observed_plan is None:
        problems.append("missing --plan provenance path or referenced plan file")
    elif sha256(observed_plan) != sha256(plan_path):
        problems.append("--plan provenance content differs from final slide_plan.json")
    if observed_deck is None:
        problems.append("missing --deck provenance path or referenced deck file")
    elif observed_deck != deck_path and sha256(observed_deck) != sha256(deck_path):
        problems.append("--deck provenance differs from final PPTX")

    plan_hash = evidence.get("plan_sha256")
    if plan_hash is None and isinstance(plan_entry, dict):
        plan_hash = plan_entry.get("sha256")
    if plan_hash is not None and plan_hash != sha256(plan_path):
        problems.append("plan_sha256 differs from final slide_plan.json")

    planned = plan.get("slides", []) if isinstance(plan, dict) else []
    planned_numbers = [item.get("slide", index) for index, item in enumerate(planned, 1) if isinstance(item, dict)]
    coverage = evidence.get("slide_coverage")
    if not isinstance(coverage, list) or not coverage:
        problems.append("slide_coverage is absent; regenerate with --plan and --deck")
        return problems
    coverage_numbers = [item.get("slide") if isinstance(item, dict) else None for item in coverage]
    if coverage_numbers != planned_numbers or len(coverage) != deck_count:
        problems.append(f"slide_coverage must exactly match plan/deck slides {planned_numbers}")

    claims = evidence.get("claims", []) if isinstance(evidence.get("claims", []), list) else []
    by_number = {item.get("slide"): item for item in coverage if isinstance(item, dict)}
    for index, slide in enumerate(planned, 1):
        if not isinstance(slide, dict):
            continue
        number = slide.get("slide", index)
        item = by_number.get(number)
        if item is None:
            continue
        required = slide.get("evidence_required", True)
        if item.get("required") != required:
            problems.append(f"slide {number}: coverage required flag differs from plan")
        expected_ids = slide.get("evidence_ids", [])
        if item.get("evidence_ids", []) != expected_ids:
            problems.append(f"slide {number}: coverage evidence_ids differ from plan")
        if item.get("status") != "passed":
            problems.append(f"slide {number}: evidence coverage status is {item.get('status')!r}")
        if required:
            linked = bool(item.get("evidence_ids")) or any(
                isinstance(claim, dict) and claim.get("slide") == number and claim.get("status") == "traceable"
                for claim in claims
            )
            if not linked:
                problems.append(f"slide {number}: required evidence is not linked")
            if "visible_numbers_checked" not in item:
                problems.append(f"slide {number}: no --deck visible-number check recorded")
    return problems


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

    fields, schemas, contract_errors = contract_specifications(case.get("output_contract", {}))
    add("OUTPUT_CONTRACT_SCHEMA", not contract_errors, "; ".join(contract_errors))
    missing_fields = [field for field in fields if field not in result and not schemas[field].get("_optional")]
    add("OUTPUT_CONTRACT_FIELDS", not missing_fields, f"missing={missing_fields}")
    wrong_types = {}
    for field, schema in schemas.items():
        if field in result and "type" in schema and not json_type_matches(result[field], schema["type"]):
            wrong_types[field] = {"expected": schema["type"], "actual": type(result[field]).__name__}
    add("OUTPUT_CONTRACT_TYPES", not wrong_types, json.dumps(wrong_types, ensure_ascii=False))
    artifact_path_problems = validate_result_artifacts(result, output)
    add("RESULT_ARTIFACT_PATHS", not artifact_path_problems, "; ".join(artifact_path_problems))

    render = load(output / "render_report.json", {})
    if not isinstance(render, dict):
        render = {}
    deck_path, deck_problems = discover(output, result, ".pptx", args.deck, DECK_KEYS)
    add("DECK_DISCOVERY", not deck_problems, "; ".join(deck_problems))
    render_pdf = render.get("pdf")
    render_pdf_hint = render_pdf.get("path") if isinstance(render_pdf, dict) else None
    extra_pdf = [render_pdf_hint] if args.pdf is None and render_pdf_hint else []
    pdf_path, pdf_problems = discover(output, result, ".pdf", args.pdf, PDF_KEYS, extra_pdf)
    add("PDF_DISCOVERY", not pdf_problems, "; ".join(pdf_problems))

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
    deck_sha256 = None
    if deck_path:
        deck_sha256 = sha256(deck_path)
        try:
            deck_count = len(Presentation(str(deck_path)).slides)
            add("PPTX_OPENABLE", True, f"path={deck_path.name}, slides={deck_count}")
        except Exception as exc:
            add("PPTX_OPENABLE", False, str(exc))
    plan_path = output / "slide_plan.json"
    plan = load(plan_path, {})
    planned = plan.get("slides", []) if isinstance(plan, dict) else []
    planned_count = len(planned)
    if deck_count is not None:
        add("PLAN_DECK_SLIDE_COUNT", deck_count == planned_count, f"plan={planned_count}, deck={deck_count}")

    preview_paths = []
    preview_path_problems = []
    render_previews = render.get("previews")
    if isinstance(render_previews, list) and render_previews:
        for index, item in enumerate(render_previews):
            raw = item.get("path") if isinstance(item, dict) else None
            found = resolve(raw, output)
            if found:
                preview_paths.append(found)
            else:
                preview_path_problems.append(f"previews[{index}] missing or invalid: {raw!r}")
    elif not render_previews:
        preview_paths = sorted(output.rglob("slide-*.png"))
    add("RENDER_PREVIEW_PATHS", not preview_path_problems, "; ".join(preview_path_problems))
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
    render_count_ok = deck_count is None or render.get("page_count") == deck_count
    if deck_count is not None and render.get("pdf_page_count") is not None:
        render_count_ok = render_count_ok and render.get("pdf_page_count") == deck_count
    add(
        "RENDER_PAGE_COUNT",
        render_count_ok,
        f"render={render.get('page_count')}, pdfinfo={render.get('pdf_page_count')}, deck={deck_count}",
    )
    if pdf_path:
        add("PDF_RENDER_AGREEMENT", not render_pdf or resolve(render_pdf_hint, output) == pdf_path, str(pdf_path))

    evidence = load(output / "evidence_audit.json", {})
    if not isinstance(evidence, dict):
        evidence = {}
    add("EVIDENCE_AUDIT", evidence.get("status") == "passed", str(evidence.get("status", "missing")))
    deck_audit = load(output / "deck_audit.json", {})
    if not isinstance(deck_audit, dict):
        deck_audit = {}
    add("DECK_AUDIT", deck_audit.get("automated_status") == "passed", str(deck_audit.get("automated_status", "missing")))

    # Every successful package must bind all observations to this exact final PPTX.
    deck_audit_hash = deck_audit.get("deck_sha256", deck_audit.get("sha256"))
    deck_hash_detail = (
        f"expected={deck_sha256}, observed={deck_audit_hash}"
        if deck_audit_hash else "missing deck hash; regenerate deck_audit.json for the final PPTX"
    )
    add("DECK_AUDIT_HASH", bool(deck_sha256) and deck_audit_hash == deck_sha256, deck_hash_detail)

    evidence_hash = evidence.get("deck_sha256")
    if evidence_hash is None:
        deck_entry = provenance_entry(evidence, "deck")
        if isinstance(deck_entry, dict):
            evidence_hash = deck_entry.get("deck_sha256", deck_entry.get("sha256"))
    evidence_hash_detail = (
        f"expected={deck_sha256}, observed={evidence_hash}"
        if evidence_hash else "missing deck_sha256; regenerate evidence_audit.json with --deck for the final PPTX"
    )
    add("EVIDENCE_AUDIT_HASH", bool(deck_sha256) and evidence_hash == deck_sha256, evidence_hash_detail)
    if deck_count is not None and plan_path.is_file():
        provenance_problems = evidence_provenance_problems(evidence, plan, plan_path, deck_path, output, deck_count)
    else:
        provenance_problems = ["final deck/plan unavailable; cannot verify --plan/--deck provenance"]
    add(
        "EVIDENCE_AUDIT_PROVENANCE",
        not provenance_problems,
        "; ".join(provenance_problems) + ("; regenerate evidence_audit.json with --plan and --deck" if provenance_problems else ""),
    )

    render_hash = render.get("deck_sha256")
    render_hash_detail = (
        f"expected={deck_sha256}, observed={render_hash}"
        if render_hash else "missing deck_sha256; regenerate render_report.json with render_deck.py for the final PPTX"
    )
    add("RENDER_DECK_SHA256", bool(deck_sha256) and render_hash == deck_sha256, render_hash_detail)

    visual = load(output / "visual_qa.json", {})
    if not isinstance(visual, dict):
        visual = {}
    visual_slides = visual.get("slides", [])
    visual_ok = visual.get("status") == "passed" and isinstance(visual_slides, list) and bool(visual_slides)
    if isinstance(visual_slides, list):
        visual_ok = visual_ok and all(
            isinstance(item, dict) and item.get("inspected") is True and item.get("status") == "passed"
            for item in visual_slides
        )
        visual_numbers = [item.get("slide") if isinstance(item, dict) else None for item in visual_slides]
    else:
        visual_ok = False
        visual_numbers = []
    if deck_count is not None:
        valid_numbers = all(isinstance(number, int) and not isinstance(number, bool) for number in visual_numbers)
        visual_ok = visual_ok and valid_numbers and visual_numbers == list(range(1, deck_count + 1))
    else:
        visual_ok = False
    add("VISUAL_QA", visual_ok, f"Requires passed/inspected records numbered exactly 1..N; observed={visual_numbers}")
    visual_hash = visual.get("deck_sha256")
    visual_hash_detail = (
        f"expected={deck_sha256}, observed={visual_hash}"
        if visual_hash else "missing deck_sha256; regenerate visual_qa.json for the final PPTX"
    )
    add("VISUAL_QA_DECK_SHA256", bool(deck_sha256) and visual_hash == deck_sha256, visual_hash_detail)
    add(
        "VISUAL_QA_SOURCE_COMPARISON",
        visual.get("source_comparison_completed") is True,
        "source_comparison_completed must be true after comparison with the supplied source/template",
    )

    all_passed = all(item["status"] == "passed" for item in checks)
    add("SUCCESS_STATUS_CONSISTENT", result.get("status") != "success" or all_passed, "success cannot precede failed/missing checks")
    report = {
        "status": "passed" if all(item["status"] == "passed" for item in checks) else "failed",
        "output_dir": str(output),
        "deck": str(deck_path) if deck_path else None,
        "deck_sha256": deck_sha256,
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
