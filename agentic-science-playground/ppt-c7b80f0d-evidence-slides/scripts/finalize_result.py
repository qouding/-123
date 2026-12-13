#!/usr/bin/env python3
"""Preserve the actual case output contract and finalize an honest result.json."""
from __future__ import annotations

import argparse
import copy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from deck_tools import dump_json, load_json, sha256_file


def case_identifier(case: dict[str, Any]) -> str:
    for key in ("case_id", "id", "instance_id"):
        if case.get(key) is not None:
            return str(case[key])
    return "unknown_case"


def artifact_record(root: Path, relative: str) -> dict[str, Any]:
    path = root / relative
    record = {"path": relative, "exists": path.is_file()}
    if path.is_file():
        record.update({"bytes": path.stat().st_size, "sha256": sha256_file(path)})
    return record


def standard_values(case_id: str, status: str, artifacts: dict[str, Any], sources: list[Any], uncertainties: list[str], changes: list[Any], verification: dict[str, Any]) -> dict[str, Any]:
    pptx = artifacts["presentation"]["path"]
    pdf = artifacts["pdf"]["path"]
    previews = artifacts["rendered_previews"]["paths"]
    return {
        "case_id": case_id,
        "status": status,
        "state": status,
        "main_result": pptx,
        "presentation": pptx,
        "presentation_file": pptx,
        "editable_presentation": pptx,
        "pptx": pptx,
        "deck": pptx,
        "source_file": pptx,
        "pdf": pdf,
        "exported_pdf": pdf,
        "previews": previews,
        "rendered_previews": previews,
        "png_previews": previews,
        "evidence": "evidence_map.json",
        "evidence_map": "evidence_map.json",
        "evidence_audit": "evidence_audit.json",
        "page_evidence": "evidence_map.json",
        "render_report": "render_report.json",
        "verification": verification,
        "verification_record": "render_report.json",
        "run_record": "run_record.json",
        "sources": sources,
        "source_documents": sources,
        "uncertainties": uncertainties,
        "uncertainty": uncertainties,
        "limitations": uncertainties,
        "changes": changes,
        "change_records": changes,
        "modification_records": changes,
        "artifacts": artifacts,
    }


def fill_plain(value: Any, values: dict[str, Any], key: str = "") -> Any:
    if isinstance(value, dict):
        return {child_key: fill_plain(child_value, values, child_key) for child_key, child_value in value.items()}
    if isinstance(value, list):
        if key in values and isinstance(values[key], list):
            return copy.deepcopy(values[key])
        return [fill_plain(item, values, key) for item in value]
    if key in values:
        return copy.deepcopy(values[key])
    return value


def schema_default(schema: dict[str, Any], key: str, values: dict[str, Any]) -> Any:
    if "default" in schema:
        return copy.deepcopy(schema["default"])
    if key in values:
        return copy.deepcopy(values[key])
    if "const" in schema:
        return copy.deepcopy(schema["const"])
    if "enum" in schema and schema["enum"]:
        if key == "status" and values["status"] in schema["enum"]:
            return values["status"]
        return copy.deepcopy(schema["enum"][0])
    kind = schema.get("type")
    if kind == "object" or "properties" in schema:
        nested = {**values, **values[key]} if key in values and isinstance(values[key], dict) else values
        return fill_schema(schema, nested)
    if kind == "array":
        return []
    if kind == "boolean":
        return False
    if kind == "number":
        return 0.0
    if kind == "integer":
        return 0
    return ""


def fill_schema(schema: dict[str, Any], values: dict[str, Any]) -> dict[str, Any]:
    properties = schema.get("properties", {})
    result = {key: schema_default(child, key, values) if not (isinstance(child, dict) and (child.get("type") == "object" or "properties" in child)) else fill_schema(child, {**values, **values[key]} if key in values and isinstance(values[key], dict) else values) for key, child in properties.items()}
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", default="/input/case.json")
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--status", choices=("complete", "partial", "failed"), required=True)
    parser.add_argument("--pptx", default="presentation.pptx")
    parser.add_argument("--pdf", default="presentation.pdf")
    parser.add_argument("--uncertainty", action="append", default=[])
    args = parser.parse_args()
    root = Path(args.output_dir).resolve()
    case = load_json(args.case) if Path(args.case).is_file() else {}
    case_id = case_identifier(case)
    evidence = load_json(root / "evidence_map.json") if (root / "evidence_map.json").is_file() else {}
    run_record = load_json(root / "run_record.json") if (root / "run_record.json").is_file() else {}
    render = load_json(root / "render_report.json") if (root / "render_report.json").is_file() else {}
    png_dir = root / "rendered"
    previews = sorted(str(path.relative_to(root)) for path in png_dir.glob("slide-*.png")) if png_dir.is_dir() else []
    artifacts = {
        "presentation": artifact_record(root, args.pptx),
        "pdf": artifact_record(root, args.pdf),
        "evidence_map": artifact_record(root, "evidence_map.json"),
        "evidence_audit": artifact_record(root, "evidence_audit.json"),
        "deck_spec": artifact_record(root, "deck_spec.json"),
        "render_report": artifact_record(root, "render_report.json"),
        "run_record": artifact_record(root, "run_record.json"),
        "rendered_previews": {"directory": "rendered", "paths": previews, "count": len(previews)},
    }
    uncertainties = list(run_record.get("uncertainties", [])) + list(args.uncertainty)
    auto_reasons = []
    if args.status == "complete":
        for key in ("presentation", "pdf", "evidence_map", "deck_spec", "render_report", "run_record"):
            if not artifacts[key]["exists"]:
                auto_reasons.append(f"Required artifact missing: {artifacts[key]['path']}")
        if not previews:
            auto_reasons.append("No rendered slide PNG previews found")
        if render.get("technical_status") != "passed":
            auto_reasons.append("Technical render checks have not passed")
        if render.get("visual_inspection", {}).get("status") != "passed":
            auto_reasons.append("Visual inspection is not recorded as passed")
        if run_record.get("scientific_audit", {}).get("status") != "passed":
            auto_reasons.append("Scientific claim-to-source audit is not recorded as passed")
        if artifacts["evidence_audit"]["exists"]:
            evidence_audit = load_json(root / "evidence_audit.json")
            if evidence_audit.get("status") != "passed":
                auto_reasons.append("Mechanical quote/numeric evidence audit has not passed")
        if auto_reasons:
            status = "partial"
            uncertainties.extend(auto_reasons)
        else:
            status = "complete"
    else:
        status = args.status
    uncertainties = list(dict.fromkeys(str(item) for item in uncertainties if str(item).strip()))
    verification = {
        "technical_status": render.get("technical_status", "not_run"),
        "visual_inspection": render.get("visual_inspection", {"status": "not_performed"}),
        "scientific_audit": run_record.get("scientific_audit", {"status": "not_recorded"}),
        "evidence_audit": load_json(root / "evidence_audit.json").get("status") if artifacts["evidence_audit"]["exists"] else "not_run",
        "pptx_reopened": artifacts["presentation"]["exists"],
        "pdf_pages": render.get("pdf_page_count"),
        "rendered_png_count": len(previews),
    }
    sources = evidence.get("source_documents", run_record.get("input_files", []))
    changes = run_record.get("change_records", [])
    values = standard_values(case_id, status, artifacts, sources, uncertainties, changes, verification)
    contract = case.get("output_contract", {}) if isinstance(case, dict) else {}
    if isinstance(contract, dict) and "properties" in contract:
        result = fill_schema(contract, values)
    elif isinstance(contract, dict):
        result = fill_plain(contract, values)
    elif isinstance(contract, list):
        result = {str(key): copy.deepcopy(values.get(str(key), "")) for key in contract}
    else:
        result = {}
    # Add standard fields without deleting or renaming any original contract field.
    for key, value in values.items():
        if key not in result and key in {"case_id", "status", "main_result", "artifacts", "sources", "uncertainties", "change_records", "verification"}:
            result[key] = copy.deepcopy(value)
    result["case_id"] = case_id
    result["status"] = status
    result["finalized_at_utc"] = datetime.now(timezone.utc).isoformat()
    dump_json(root / "result.json", result)
    print(f"Wrote {root / 'result.json'}; status={status}; uncertainties={len(uncertainties)}")
    for reason in auto_reasons:
        print("DOWNGRADE:", reason)
    return 0 if status in {"complete", "partial"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
