#!/usr/bin/env python3
"""Validate result.json against the actual case contract and existing artifacts."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SUPPORTED_TYPES = {"object", "array", "string", "number", "integer", "boolean", "null"}
SENSITIVE_PATTERNS = [
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"(?:api[_-]?key|access[_-]?token|password)\s*[:=]\s*[^\s,;]+", re.IGNORECASE),
]


def contract_fields(contract: Any) -> tuple[set[str], dict[str, Any], str]:
    standard_schema = isinstance(contract, dict) and any(key in contract for key in ("type", "properties", "required", "allOf", "anyOf", "oneOf", "$ref")) and "fields" not in contract
    if (isinstance(contract, list) or isinstance(contract, dict)) and not standard_schema:
        from prepare_run import contract_to_schema
        normalized = contract_to_schema(contract)
        required, properties, _ = contract_fields(normalized)
        return required, properties, "normalized_field_contract"
    if isinstance(contract, list):
        properties = {}
        required = set()
        for item in contract:
            if isinstance(item, str):
                properties[item] = {}
                required.add(item)
            elif isinstance(item, dict):
                name = item.get("name", item.get("field", item.get("key")))
                if name:
                    properties[str(name)] = item
                    if item.get("required", True):
                        required.add(str(name))
        return required, properties, "field_list"
    if not isinstance(contract, dict):
        return set(), {}, "unrecognized"
    if isinstance(contract.get("fields"), list):
        required, properties, _ = contract_fields(contract["fields"])
        return required, properties, "fields_list"
    if isinstance(contract.get("fields"), dict):
        properties = contract["fields"]
        required = {name for name, spec in properties.items() if not isinstance(spec, dict) or spec.get("required", True)}
        return required, properties, "fields_object"
    properties = contract.get("properties", {})
    required_value = contract.get("required", [])
    if isinstance(required_value, list):
        required = {item for item in required_value if isinstance(item, str)}
    elif isinstance(required_value, bool):
        required = set(properties) if required_value else set()
    else:
        required = set()
    if not properties and isinstance(contract.get("field_names"), list):
        properties = {str(name): {} for name in contract["field_names"]}
        required.update(properties)
    if not properties and not required:
        named = {key: value for key, value in contract.items() if isinstance(value, dict) and any(tag in value for tag in ("type", "description", "required"))}
        if named:
            properties = named
            required = {name for name, spec in named.items() if spec.get("required", True)}
    return required, properties, "schema_or_named_fields"


def type_matches(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    return True


def get_path(document: Any, path: str) -> tuple[bool, Any]:
    if isinstance(document, dict) and path in document:
        return True, document[path]
    current = document
    for segment in path.split("."):
        if not isinstance(current, dict) or segment not in current:
            return False, None
        current = current[segment]
    return True, current


def validate_schema(value: Any, schema: dict[str, Any], location: str, errors: list[str]) -> None:
    if not schema:
        return
    expected = schema.get("type")
    expected_types = expected if isinstance(expected, list) else [expected] if expected else []
    unsupported = [item for item in expected_types if item not in SUPPORTED_TYPES]
    if unsupported:
        return
    if expected_types and not any(type_matches(value, item) for item in expected_types):
        errors.append(f"{location}: expected type {expected_types}, got {type(value).__name__}")
        return
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{location}: value {value!r} not in contract enum")
    if isinstance(value, dict):
        for required in schema.get("required", []) if isinstance(schema.get("required"), list) else []:
            if isinstance(required, str):
                present, _ = get_path(value, required)
                if not present:
                    errors.append(f"{location}: missing required field {required!r}")
        for key, child_schema in schema.get("properties", {}).items():
            if key in value and isinstance(child_schema, dict):
                validate_schema(value[key], child_schema, f"{location}.{key}", errors)
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        for index, item in enumerate(value):
            validate_schema(item, schema["items"], f"{location}[{index}]", errors)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def walk_paths(value: Any, key: str = "", location: str = "$") -> list[tuple[str, str, str]]:
    found = []
    if isinstance(value, dict):
        for child_key, child_value in value.items():
            found.extend(walk_paths(child_value, str(child_key), f"{location}.{child_key}"))
    elif isinstance(value, list):
        for index, child_value in enumerate(value):
            found.extend(walk_paths(child_value, key, f"{location}[{index}]"))
    elif isinstance(value, str) and value.strip():
        found.append((key, value, location))
    return found


def path_contract_status(key: str, value: str) -> str | None:
    lower_key = key.casefold()
    if lower_key in {"source_file", "relative_path", "scope"} or any(word in lower_key for word in ("command", "query", "description", "url", "regex")):
        return None
    if "://" in value or "\n" in value:
        return None
    is_directory = lower_key in {"dir", "directory", "folder"} or any(lower_key.endswith(suffix) for suffix in ("_dir", "-dir", ".dir", "_directory", "-directory", ".directory", "_folder", "-folder", ".folder"))
    if is_directory:
        return "directory"
    if any(value.lower().endswith(suffix) for suffix in (".pptx", ".pdf", ".png", ".json", ".md", ".txt", ".csv")):
        return "file"
    return None


def parse_args() -> Any:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, required=True)
    parser.add_argument("--result", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    errors: list[str] = []
    warnings: list[str] = []
    try:
        case = json.loads(args.case.read_text(encoding="utf-8"))
    except Exception as exc:
        raise SystemExit(f"Cannot read case JSON: {exc}") from exc
    try:
        result = json.loads(args.result.read_text(encoding="utf-8"))
    except Exception as exc:
        raise SystemExit(f"Cannot read result JSON: {exc}") from exc
    if not isinstance(result, dict):
        raise SystemExit("result.json must contain a JSON object")
    case_id = case.get("case_id", case.get("id")) if isinstance(case, dict) else None
    if "case_id" not in result:
        errors.append("Missing case_id")
    elif case_id is not None and result["case_id"] != case_id:
        errors.append(f"case_id mismatch: expected {case_id!r}, got {result['case_id']!r}")

    contract = case.get("output_contract") if isinstance(case, dict) else None
    required, properties, contract_kind = contract_fields(contract)
    if contract is None:
        warnings.append("No output_contract found in case.json; only generic checks were applied")
    else:
        for field in sorted(required):
            present, _ = get_path(result, field)
            if not present:
                errors.append(f"Missing original output_contract field {field!r}")
        if isinstance(contract, dict) and contract.get("type") == "object":
            validate_schema(result, contract, "$", errors)
        else:
            for field, schema in properties.items():
                present, value = get_path(result, field)
                if present and isinstance(schema, dict):
                    validate_schema(value, schema, f"$.{field}", errors)
        if not required and not properties:
            warnings.append("Output contract was present but no common field/schema representation was recognized; manually verify it")

    for field in ("status", "sources"):
        if field not in result:
            warnings.append(f"Recommended runtime field {field!r} is absent")
    if "uncertainties" not in result and "uncertainty" not in result:
        warnings.append("No uncertainties/uncertainty field found")
    if "changes" not in result and "change_records" not in result:
        warnings.append("No changes/change_records field found")

    output_root = args.output_dir.resolve()
    checked_paths = []
    for key, value, location in walk_paths(result):
        path_kind = path_contract_status(key, value)
        if not path_kind:
            continue
        source_reference = any(segment in location for segment in (".sources[", ".inputs[", ".source_deck"))
        base_dir = args.case.resolve().parent if source_reference else output_root
        candidate = Path(value)
        path = candidate if candidate.is_absolute() else base_dir / candidate
        record = {"location": location, "path": value, "expected": path_kind}
        record["role"] = "source_reference" if source_reference else "output_artifact"
        try:
            resolved = path.resolve()
            resolved.relative_to(output_root)
        except (ValueError, OSError):
            if not source_reference:
                errors.append(f"{location}: artifact is outside declared output directory")
                record["status"] = "outside_declared_root"
                checked_paths.append(record)
                continue
            record["status"] = "external_source"
        if path.is_symlink():
            if source_reference:
                record["status"] = "external_source_symlink_not_followed"
            else:
                errors.append(f"{location}: output artifact is a symlink")
                record["status"] = "symlink"
        elif path_kind == "file" and not path.is_file():
            errors.append(f"{location}: file does not exist: {value}")
            record["status"] = "missing_file"
        elif path_kind == "directory" and not path.is_dir():
            errors.append(f"{location}: directory does not exist: {value}")
            record["status"] = "missing_directory"
        else:
            record["status"] = "exists" if not source_reference else "source_exists"
        checked_paths.append(record)

    if result.get("status") == "success":
        artifacts = result.get("artifacts") if isinstance(result.get("artifacts"), dict) else {}
        primary = artifacts.get("pptx") or artifacts.get("presentation") or artifacts.get("deck") or result.get("primary_output")
        current_pptx_hash = None
        current_pdf_hash = None
        if not isinstance(primary, str) or not primary.lower().endswith(".pptx"):
            errors.append("success requires an actual PPTX in artifacts.pptx or primary_output")
        else:
            primary_path = Path(primary) if Path(primary).is_absolute() else output_root / primary
            if not primary_path.is_file():
                errors.append(f"success PPTX does not exist: {primary}")
            else:
                current_pptx_hash = sha256_file(primary_path)
        report_expectations = [
            ("build", output_root / "build" / "build_report.json", {"success"}),
            ("audit", output_root / "build" / "audit.json", {"pass", "review"}),
            ("render", output_root / "rendered" / "render_report.json", {"rendered", "rendered_with_warnings"}),
        ]
        parsed_reports: dict[str, dict[str, Any]] = {}
        for label, report_path, allowed_statuses in report_expectations:
            if not report_path.is_file():
                errors.append(f"success requires {label} report: {report_path}")
                continue
            try:
                parsed = json.loads(report_path.read_text(encoding="utf-8"))
                if not isinstance(parsed, dict):
                    raise TypeError("Report top level must be an object")
                parsed_reports[label] = parsed
            except Exception as exc:
                errors.append(f"Cannot parse required {label} report {report_path}: {exc}")
                continue
            status = parsed.get("status")
            if status not in allowed_statuses:
                errors.append(f"result status is success but {label} report status is {status!r}; expected {sorted(allowed_statuses)}")
        if current_pptx_hash:
            hash_values = {
                "build": parsed_reports.get("build", {}).get("output_sha256"),
                "audit": parsed_reports.get("audit", {}).get("sha256"),
                "render": parsed_reports.get("render", {}).get("source", {}).get("sha256") if isinstance(parsed_reports.get("render", {}).get("source"), dict) else None,
            }
            for label, reported_hash in hash_values.items():
                if label in parsed_reports and reported_hash != current_pptx_hash:
                    errors.append(f"{label} report targets SHA-256 {reported_hash!r}, not current PPTX {current_pptx_hash}")
        render_output = parsed_reports.get("render", {}).get("output")
        if not isinstance(render_output, dict):
            if "render" in parsed_reports:
                errors.append("success render report has no output object")
        else:
            pdf_value = render_output.get("pdf")
            png_dir_value = render_output.get("png_dir")
            pdf_path = Path(pdf_value) if isinstance(pdf_value, str) and Path(pdf_value).is_absolute() else output_root / str(pdf_value or "")
            png_dir = Path(png_dir_value) if isinstance(png_dir_value, str) and Path(png_dir_value).is_absolute() else output_root / str(png_dir_value or "")
            if not pdf_path.is_file() or pdf_path.suffix.lower() != ".pdf":
                errors.append("success render report does not reference an existing PDF")
            else:
                current_pdf_hash = sha256_file(pdf_path)
            png_count = render_output.get("png_count")
            if not png_dir.is_dir() or not isinstance(png_count, int) or png_count < 1:
                errors.append("success render report does not reference existing slide PNGs")
            else:
                actual_png_count = len(list(png_dir.glob("slide-*.png")))
                if actual_png_count != png_count:
                    errors.append(f"success render report declares {png_count} PNGs but {actual_png_count} exist")

    if result.get("status") == "success":
        strict_expectations = [
            ("evidence_verification", output_root / "build" / "evidence_verification.json", "pptx_actual_sha256"),
            ("story_validation", output_root / "build" / "story_validation.json", "pptx_sha256"),
            ("visual_review", output_root / "review" / "review_validation.json", "pptx_sha256"),
        ]
        strict_reports: dict[str, dict[str, Any]] = {}
        for label, report_path, hash_field in strict_expectations:
            if not report_path.is_file():
                errors.append(f"success requires {label} report: {report_path}")
                continue
            try:
                strict_report = json.loads(report_path.read_text(encoding="utf-8"))
                if not isinstance(strict_report, dict):
                    raise TypeError("Report top level must be an object")
            except Exception as exc:
                errors.append(f"Cannot parse required {label} report: {exc}")
                continue
            if strict_report.get("status") != "pass" or strict_report.get("success_gate", {}).get("accepted") is not True:
                errors.append(f"success rejected because {label} report status is {strict_report.get('status')!r} or success_gate is not accepted")
            if current_pptx_hash and strict_report.get(hash_field) != current_pptx_hash:
                errors.append(f"{label} report does not target the current PPTX SHA-256")
            strict_reports[label] = strict_report
        story_report = strict_reports.get("story_validation", {})
        fixture_case = case.get("synthetic_only") is True and isinstance(case.get("synthetic_label"), str) and bool(case.get("synthetic_label", "").strip())
        if story_report and not fixture_case and story_report.get("research_story_checked") is not True:
            errors.append("Academic success requires an actually checked research-story and speaker-beat contract")
        evidence_map_path = output_root / "build" / "evidence_map.json"
        if story_report and (not evidence_map_path.is_file() or story_report.get("evidence_sha256") != sha256_file(evidence_map_path)):
            errors.append("Story validation does not target the current evidence map")
        fidelity_path = output_root / "rendered" / "render_fidelity.json"
        if not fidelity_path.is_file():
            errors.append("success requires actual-PDF render_fidelity.json diagnostics")
        else:
            try:
                fidelity = json.loads(fidelity_path.read_text(encoding="utf-8"))
                if not isinstance(fidelity, dict):
                    raise TypeError("Render fidelity report must be an object")
                if fidelity.get("status") not in {"pass", "review"} or fidelity.get("errors"):
                    errors.append("Render fidelity diagnostics are incomplete or failed")
                fidelity_source = fidelity.get("source", {})
                if current_pptx_hash and fidelity_source.get("pptx_sha256") != current_pptx_hash:
                    errors.append("Render fidelity diagnostics do not target the current PPTX")
                if current_pdf_hash and fidelity_source.get("pdf_sha256") != current_pdf_hash:
                    errors.append("Render fidelity diagnostics do not target the current PDF")
                if fidelity.get("text_coverage", {}).get("status") != "available":
                    errors.append("Success requires actual per-page PPTX-to-PDF text coverage, not an unavailable diagnostic")
                if parsed_reports.get("render", {}).get("render_fidelity", {}).get("sha256") != sha256_file(fidelity_path):
                    errors.append("Render report does not bind the current render-fidelity report hash")
            except Exception as exc:
                errors.append(f"Cannot parse render fidelity diagnostics: {exc}")
        audit_report = parsed_reports.get("audit", {})
        if audit_report and audit_report.get("case_requirement_checks", {}).get("performed") is not True:
            errors.append("success requires audit against independent case/run requirements")
        target_check = audit_report.get("target_template_check", {}) if audit_report else {}
        target_slide_checks = target_check.get("slide_checks") if isinstance(target_check.get("slide_checks"), list) else []
        audited_slide_count = audit_report.get("summary", {}).get("slides") if isinstance(audit_report.get("summary"), dict) else None
        if target_check.get("performed") is not True or target_check.get("accepted") is not True or len(target_slide_checks) != audited_slide_count or any(not isinstance(item, dict) or item.get("matches_target_template") is not True for item in target_slide_checks):
            errors.append("success requires a completed, accepted, all-slide independent target-template identity/layout/theme audit")
        build_report = parsed_reports.get("build", {})
        if build_report.get("migration_mode"):
            migration_path = output_root / "build" / "migration_report.json"
            if not migration_path.is_file():
                errors.append("Cross-template migration lacks migration_report.json")
            else:
                try:
                    migration = json.loads(migration_path.read_text(encoding="utf-8"))
                    if migration.get("status") != "success" or migration.get("builder", {}).get("returncode") != 0:
                        errors.append(f"Cross-template migration report is not successful: {migration.get('status')!r}")
                except Exception as exc:
                    errors.append(f"Cannot parse migration report: {exc}")
        for field in sorted(required):
            present, value = get_path(result, field)
            if present and isinstance(value, str) and not value.strip():
                errors.append(f"success contains an empty required contract string: {field}")
        if contract is not None and not required and not properties:
            errors.append("Original output_contract was not recognized; manually mapped custom validation must be implemented before success")

    serialized = json.dumps(result, ensure_ascii=False)
    for pattern in SENSITIVE_PATTERNS:
        if pattern.search(serialized):
            errors.append("Potential credential material detected in result.json")
            break

    report = {
        "schema_version": "1.0",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "status": "failed" if errors else "valid_with_warnings" if warnings else "valid",
        "case": str(args.case.resolve()),
        "result": str(args.result.resolve()),
        "case_id": result.get("case_id"),
        "contract_kind": contract_kind,
        "required_contract_fields": sorted(required),
        "recognized_contract_fields": sorted(properties),
        "errors": errors,
        "warnings": warnings,
        "artifact_paths": checked_paths,
        "limitations": ["Structural validation does not certify scientific correctness or rendered visual quality.", "Unrecognized custom contract constraints require manual validation."],
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"out": str(args.out), "status": report["status"], "errors": len(errors), "warnings": len(warnings), "paths_checked": len(checked_paths)}, ensure_ascii=False))
    return 2 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
