#!/usr/bin/env python3
"""Create an honest partial result and a resumable run-state checkpoint.

The initializer preserves the case's original output contract shape, inventories
real input hashes and PDF page counts, and never fills in scientific findings.
It writes result.json before inventory work so an interrupted run remains partial.
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import os
import platform
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


INITIAL_UNCERTAINTY = "Initialization only: scientific analysis, slide construction, evidence verification, and final validation are not complete."


def utc_now() -> str:
    """Return an ISO-8601 UTC timestamp."""
    return datetime.now(timezone.utc).isoformat()


def epoch_to_utc(value: float) -> str:
    """Format a finite epoch value as UTC."""
    return datetime.fromtimestamp(value, tz=timezone.utc).isoformat()


def safe_resolve(path: Path) -> Path:
    """Resolve a path for recording without requiring it to exist."""
    try:
        return path.expanduser().resolve()
    except (OSError, RuntimeError):
        return path.expanduser().absolute()


def sha256_file(path: Path) -> str:
    """Compute a streaming SHA-256 for an actual file."""
    import hashlib

    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json_atomic(path: Path, value: Any) -> None:
    """Write UTF-8 JSON through a sibling temporary file and atomic replacement."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.prepare-run-tmp")
    try:
        temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def normalize_named_field_paths(schema: dict[str, Any]) -> dict[str, Any]:
    """Normalize dotted field-list descriptors to nested JSON Schema objects.

    Literal dot-named properties in a supplied standard JSON Schema remain
    untouched; this conversion applies only to named/flat contract variants.
    """
    normalized = copy.deepcopy(schema)
    properties = normalized.setdefault("properties", {})
    required = set(normalized.get("required", []))
    for name, specification in list(properties.items()):
        if "." not in name:
            continue
        was_required = name in required
        del properties[name]
        required.discard(name)
        current = normalized
        segments = name.split(".")
        if was_required:
            required.add(segments[0])
        for segment in segments[:-1]:
            current_properties = current.setdefault("properties", {})
            branch = current_properties.get(segment)
            if not isinstance(branch, dict):
                branch = {"type": "object", "properties": {}, "required": []}
                current_properties[segment] = branch
            branch.setdefault("type", "object")
            branch.setdefault("properties", {})
            branch.setdefault("required", [])
            current = branch
        # Require the actual nested structure along the whole path.
        cursor = normalized
        for segment in segments[:-1]:
            cursor_required = cursor.setdefault("required", [])
            if was_required and segment not in cursor_required:
                cursor_required.append(segment)
            cursor = cursor["properties"][segment]
        leaf = segments[-1]
        cursor.setdefault("properties", {})[leaf] = specification
        cursor_required = cursor.setdefault("required", [])
        if was_required and leaf not in cursor_required:
            cursor_required.append(leaf)
        cursor_required.sort()
        current["required"] = cursor_required
    normalized["required"] = sorted(required)
    return normalized


def contract_to_schema(contract: Any) -> dict[str, Any]:
    """Normalize common field-list contracts to an object JSON Schema.

    Standard JSON Schema objects are copied unchanged. The list and named-field
    forms accepted by the Skill's result checker are also supported.
    """
    if isinstance(contract, dict) and any(
        key in contract for key in ("type", "properties", "required", "allOf", "anyOf", "oneOf", "$ref")
    ) and "fields" not in contract:
        return copy.deepcopy(contract)
    properties: dict[str, Any] = {}
    required: list[str] = []
    if isinstance(contract, list):
        fields: Any = contract
    elif isinstance(contract, dict) and "fields" in contract:
        fields = contract["fields"]
        if isinstance(contract.get("required"), list):
            required.extend(item for item in contract["required"] if isinstance(item, str))
    elif isinstance(contract, dict):
        fields = None
        for name, value in contract.items():
            if isinstance(value, dict) and any(key in value for key in ("type", "description", "required", "properties")):
                properties[name] = copy.deepcopy(value)
                if value.get("required", True):
                    required.append(name)
        return normalize_named_field_paths({"type": "object", "properties": properties, "required": sorted(set(required))})
    else:
        fields = None
    if isinstance(fields, list):
        for item in fields:
            if isinstance(item, str):
                properties[item] = {}
                required.append(item)
            elif isinstance(item, dict):
                name = item.get("name", item.get("field", item.get("key")))
                if isinstance(name, str) and name:
                    specification = {key: copy.deepcopy(value) for key, value in item.items() if key not in {"name", "field", "key"}}
                    properties[name] = specification
                    if item.get("required", True):
                        required.append(name)
    elif isinstance(fields, dict):
        for name, value in fields.items():
            specification = copy.deepcopy(value) if isinstance(value, dict) else {}
            properties[str(name)] = specification
            if not isinstance(value, dict) or value.get("required", True):
                required.append(str(name))
    return normalize_named_field_paths({"type": "object", "properties": properties, "required": sorted(set(required))})


class PlaceholderFactory:
    """Generate schema-typed, non-scientific placeholders for required fields."""

    def __init__(self, root_schema: dict[str, Any]):
        self.root_schema = root_schema

    def resolve_reference(self, schema: dict[str, Any]) -> dict[str, Any]:
        """Resolve local JSON-pointer references used by ordinary case contracts."""
        reference = schema.get("$ref")
        if not isinstance(reference, str) or not reference.startswith("#/"):
            return schema
        current: Any = self.root_schema
        for raw_segment in reference[2:].split("/"):
            segment = raw_segment.replace("~1", "/").replace("~0", "~")
            if not isinstance(current, dict) or segment not in current:
                return schema
            current = current[segment]
        return current if isinstance(current, dict) else schema

    def make(self, schema: Any, path: str = "$", seen: frozenset[str] = frozenset()) -> Any:
        """Return empty strings/arrays, required objects, or zero/false/null.

        Nullable unions use null to represent unavailable science. Otherwise a
        numeric zero is only a typed placeholder, never a measured result.
        """
        if not isinstance(schema, dict):
            return None
        reference = schema.get("$ref")
        if isinstance(reference, str):
            if reference in seen:
                return {}
            seen = seen | {reference}
        schema = self.resolve_reference(schema)
        if "const" in schema:
            return copy.deepcopy(schema["const"])
        enum = schema.get("enum")
        if isinstance(enum, list) and enum:
            if path.endswith(".status") and "partial" in enum:
                return "partial"
            if None in enum:
                return None
            if "" in enum:
                return ""
            numeric_zero = next((item for item in enum if item == 0 and not isinstance(item, bool)), None)
            if numeric_zero is not None:
                return 0
            return copy.deepcopy(enum[0])
        for composition in ("anyOf", "oneOf"):
            choices = schema.get(composition)
            if isinstance(choices, list) and choices:
                nullable = next((choice for choice in choices if isinstance(choice, dict) and choice.get("type") == "null"), None)
                return self.make(nullable if nullable is not None else choices[0], path, seen)
        if isinstance(schema.get("allOf"), list):
            merged: dict[str, Any] = {}
            object_value: dict[str, Any] = {}
            for choice in schema["allOf"]:
                if not isinstance(choice, dict):
                    continue
                value = self.make(choice, path, seen)
                if isinstance(value, dict):
                    object_value.update(value)
                for key, item in choice.items():
                    if key == "required" and isinstance(item, list):
                        merged[key] = sorted(set(merged.get(key, [])) | {entry for entry in item if isinstance(entry, str)})
                    elif key == "properties" and isinstance(item, dict):
                        merged.setdefault(key, {}).update(item)
                    elif key not in merged:
                        merged[key] = item
            if object_value:
                return object_value
            schema = merged or schema
        expected = schema.get("type")
        types = expected if isinstance(expected, list) else [expected] if isinstance(expected, str) else []
        if not types:
            if isinstance(schema.get("properties"), dict) or isinstance(schema.get("required"), list):
                types = ["object"]
            elif "items" in schema:
                types = ["array"]
            else:
                return None
        if "null" in types:
            return None
        selected = types[0]
        if selected == "object":
            value: dict[str, Any] = {}
            properties = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
            required = schema.get("required") if isinstance(schema.get("required"), list) else []
            for name in required:
                if not isinstance(name, str):
                    continue
                child_schema = properties.get(name, {}) if isinstance(properties, dict) else {}
                if "." in name and name not in properties:
                    self._set_dotted(value, name.split("."), self.make(child_schema, f"{path}.{name}", seen))
                else:
                    value[name] = self.make(child_schema, f"{path}.{name}", seen)
            return value
        if selected == "array":
            return []
        if selected == "string":
            return ""
        if selected in {"number", "integer"}:
            return 0
        if selected == "boolean":
            return False
        return None

    @staticmethod
    def _set_dotted(target: dict[str, Any], segments: list[str], value: Any) -> None:
        current = target
        for segment in segments[:-1]:
            child = current.get(segment)
            if not isinstance(child, dict):
                child = {}
                current[segment] = child
            current = child
        current[segments[-1]] = value


def property_schema(schema: dict[str, Any], name: str) -> dict[str, Any]:
    """Get a top-level property schema when one is declared."""
    properties = schema.get("properties")
    if isinstance(properties, dict) and isinstance(properties.get(name), dict):
        return properties[name]
    return {}


def complete_required_fields(
    value: Any,
    schema: Any,
    factory: PlaceholderFactory,
    path: str = "$",
    seen: frozenset[str] = frozenset(),
) -> Any:
    """Fill required fields omitted by generic runtime additions, recursively."""
    if not isinstance(schema, dict):
        return value
    reference = schema.get("$ref")
    if isinstance(reference, str):
        if reference in seen:
            return value
        seen = seen | {reference}
    schema = factory.resolve_reference(schema)
    expected = schema.get("type")
    if expected == "object" or isinstance(schema.get("properties"), dict) or isinstance(schema.get("required"), list):
        if not isinstance(value, dict):
            return factory.make(schema, path)
        properties = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
        required = schema.get("required") if isinstance(schema.get("required"), list) else []
        for name in required:
            if not isinstance(name, str):
                continue
            child_schema = properties.get(name, {})
            if "." in name and name not in properties:
                current = value
                segments = name.split(".")
                for segment in segments[:-1]:
                    if not isinstance(current.get(segment), dict):
                        current[segment] = {}
                    current = current[segment]
                if segments[-1] not in current:
                    current[segments[-1]] = factory.make(child_schema, f"{path}.{name}")
            elif name not in value:
                value[name] = factory.make(child_schema, f"{path}.{name}")
            elif name in value:
                value[name] = complete_required_fields(value[name], child_schema, factory, f"{path}.{name}", seen)
        return value
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        return [complete_required_fields(item, schema["items"], factory, f"{path}[{index}]", seen) for index, item in enumerate(value)]
    return value


def message_placeholder(message: str, schema: dict[str, Any], key: str, factory: PlaceholderFactory) -> Any:
    """Represent an uncertainty/change while respecting a declared array item type."""
    items = schema.get("items") if isinstance(schema.get("items"), dict) else {}
    items = factory.resolve_reference(items)
    item_type = items.get("type")
    if not item_type and (isinstance(items.get("properties"), dict) or isinstance(items.get("required"), list)):
        item_type = "object"
    if item_type == "string" or not item_type:
        return message
    if item_type in {"number", "integer"}:
        return 0
    if item_type == "boolean":
        return False
    if item_type == "null":
        return None
    if item_type == "array":
        return [message]
    value = factory.make(items, f"$.{key}[]")
    if not isinstance(value, dict):
        return {"message": message}
    properties = items.get("properties") if isinstance(items.get("properties"), dict) else {}
    candidate_names = [key.rstrip("s"), "message", "description", "text", "reason", "summary"]
    for name in candidate_names:
        child = properties.get(name)
        if isinstance(child, dict) and child.get("type") == "string":
            value[name] = message
            return value
    if items.get("additionalProperties", True) is not False:
        value["message"] = message
    return complete_required_fields(value, items, factory, f"$.{key}[]")


def add_runtime_message(
    result: dict[str, Any], key: str, message: str, schema: dict[str, Any], factory: PlaceholderFactory
) -> None:
    """Append an honest runtime message in the contract's declared item type."""
    messages = result.get(key)
    if not isinstance(messages, list):
        messages = []
        result[key] = messages
    messages.append(message_placeholder(message, property_schema(schema, key), key, factory))


def source_for_contract(record: dict[str, Any], schema: dict[str, Any], factory: PlaceholderFactory) -> Any:
    """Retain actual source identity while respecting a declared array item type."""
    items = schema.get("items") if isinstance(schema.get("items"), dict) else {}
    items = factory.resolve_reference(items)
    if items.get("type") == "string":
        pdf_detail = f", pdf_pages={record.get('page_count')}" if record.get("type") == "pdf" else ""
        return f"{record['relative_path']}: sha256={record['sha256']}{pdf_detail}"
    return complete_required_fields(record, items, factory, "$.sources[]")


def tool_record(name: str) -> dict[str, Any]:
    """Record actual tool availability without claiming a version."""
    executable = shutil.which(name)
    return {"available": executable is not None, "executable": executable, "version": None}


def runtime_record() -> dict[str, Any]:
    """Capture the runtime and PDF/rendering tools needed for reproduction."""
    return {
        "python": sys.version,
        "python_executable": sys.executable,
        "platform": platform.platform(),
        "cwd": os.getcwd(),
        "tools": {name: tool_record(name) for name in ("pdfinfo", "pdftotext", "soffice", "libreoffice")},
    }


def pdf_page_count(path: Path, deadline_epoch: float | None = None) -> dict[str, Any]:
    """Read a PDF page count with pdfinfo and preserve all failure details."""
    executable = shutil.which("pdfinfo")
    if not executable:
        return {"page_count": None, "page_count_status": "unavailable", "page_count_error": "pdfinfo not available"}
    remaining = deadline_epoch - time.time() if deadline_epoch is not None else 60
    if remaining <= 0:
        return {"page_count": None, "page_count_status": "deadline_exceeded", "page_count_error": "Absolute deadline reached before PDF inspection"}
    try:
        completed = subprocess.run(
            [executable, str(path)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=min(60, remaining), check=False
        )
        stdout = completed.stdout.decode("utf-8", errors="replace")
        stderr = completed.stderr.decode("utf-8", errors="replace")[-4000:]
        if completed.returncode != 0:
            return {
                "page_count": None,
                "page_count_status": "failed",
                "page_count_error": stderr or f"pdfinfo exited {completed.returncode}",
            }
        pages = None
        for line in stdout.splitlines():
            if line.startswith("Pages:"):
                try:
                    pages = int(line.split(":", 1)[1].strip())
                except ValueError:
                    pages = None
                break
        if pages is None:
            return {"page_count": None, "page_count_status": "failed", "page_count_error": "pdfinfo returned no Pages field"}
        return {"page_count": pages, "page_count_status": "ok", "page_count_error": None, "pages": [{"page": number} for number in range(1, pages + 1)]}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"page_count": None, "page_count_status": "failed", "page_count_error": f"{type(exc).__name__}: {exc}"}


def inventory_inputs(input_dir: Path, deadline_epoch: float | None = None) -> tuple[list[dict[str, Any]], list[str], dict[str, str], list[dict[str, Any]]]:
    """Hash every regular input file and inspect each PDF independently within the deadline."""
    sources: list[dict[str, Any]] = []
    warnings: list[str] = []
    hashes: dict[str, str] = {}
    skipped: list[dict[str, Any]] = []
    if not input_dir.is_dir():
        return [], [f"Input directory does not exist: {input_dir}"], hashes, skipped
    try:
        candidates = sorted(input_dir.rglob("*"))
    except OSError as exc:
        return [], [f"Cannot enumerate input directory: {exc}"], hashes, skipped
    for path in candidates:
        try:
            relative = path.relative_to(input_dir).as_posix()
            if deadline_epoch is not None and time.time() >= deadline_epoch:
                skipped.append({"relative_path": relative, "reason": "Absolute deadline reached before this input was inventoried"})
                continue
            if path.is_symlink():
                skipped.append({"relative_path": relative, "reason": "Symlink not followed"})
                continue
            if not path.is_file():
                continue
            digest = sha256_file(path)
            hashes[relative] = digest
            record: dict[str, Any] = {
                "source_file": relative,
                "relative_path": relative,
                "path": str(path),
                "sha256": digest,
                "bytes": path.stat().st_size,
                "type": "pdf" if path.suffix.lower() == ".pdf" else path.suffix.lower().lstrip(".") or "file",
            }
            if path.suffix.lower() == ".pdf":
                record.update(pdf_page_count(path, deadline_epoch))
                if record["page_count_status"] != "ok":
                    warnings.append(f"PDF page count unavailable for {relative}: {record['page_count_error']}")
            sources.append(record)
        except OSError as exc:
            warnings.append(f"Could not inventory {path}: {type(exc).__name__}: {exc}")
    if any(item.get("reason") == "Absolute deadline reached before this input was inventoried" for item in skipped):
        warnings.append("Inventory stopped at the absolute deadline; skipped inputs are explicitly recorded and their sources remain unverified")
    return sources, warnings, hashes, skipped


def existing_result_allows_write(path: Path, overwrite: bool) -> tuple[bool, str | None]:
    """Protect any existing result and make success results immutable here."""
    if not path.exists():
        return True, None
    try:
        existing = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        if not overwrite:
            return False, f"result.json already exists and is unreadable; --overwrite-partial is required: {exc}"
        existing = {}
    if isinstance(existing, dict) and existing.get("status") == "success":
        return False, "Refusing to overwrite an existing success result.json"
    if not overwrite:
        return False, "result.json already exists; pass --overwrite-partial to replace a non-success result"
    return True, None


def base_result(case_id: Any, schema: dict[str, Any], factory: PlaceholderFactory, runtime: dict[str, Any]) -> dict[str, Any]:
    """Build the immediate partial document with all required contract fields."""
    generated = factory.make(schema)
    result = generated if isinstance(generated, dict) else {}
    result["case_id"] = case_id if isinstance(case_id, (str, int, float)) and not isinstance(case_id, bool) else ""
    result["status"] = "partial"
    result["sources"] = []
    initial_uncertainty = INITIAL_UNCERTAINTY
    initial_change = "Created an early honest partial result before inventory and processing."
    result["uncertainties"] = [
        message_placeholder(initial_uncertainty, property_schema(schema, "uncertainties"), "uncertainties", factory)
    ]
    result["changes"] = [message_placeholder(initial_change, property_schema(schema, "changes"), "changes", factory)]
    result["runtime"] = runtime
    result["reproduction"] = {
        "runtime": runtime,
        "initializer": str(Path(__file__).resolve()),
        "command": [sys.executable, str(Path(__file__).resolve()), *sys.argv[1:]],
        "status": "initialized_only",
        "notes": [
            "No scientific result values were inferred from placeholders.",
            "Populate build, audit, render, and final commands only when those stages actually run.",
        ],
    }
    return complete_required_fields(result, schema, factory)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse initializer options using caller-provided portable paths."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, required=True, help="Actual case.json path")
    parser.add_argument("--input-dir", type=Path, required=True, help="Directory containing original source files")
    parser.add_argument("--output-dir", type=Path, required=True, help="Directory for result.json and final artifacts")
    parser.add_argument("--work-dir", type=Path, required=True, help="Directory for run_state.json and intermediate work")
    parser.add_argument("--requirements", type=Path, help="Optional run requirements JSON; defaults to WORK/run_requirements.json when present")
    parser.add_argument("--deadline-epoch", type=float, help="Optional absolute Unix deadline")
    parser.add_argument("--overwrite-partial", action="store_true", help="Explicitly replace an existing non-success result.json")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Initialize outputs, print a JSON summary, and never invent case answers."""
    args = parse_args(argv)
    output_dir = safe_resolve(args.output_dir)
    work_dir = safe_resolve(args.work_dir)
    result_path = output_dir / "result.json"
    state_path = work_dir / "run_state.json"
    allowed, refusal = existing_result_allows_write(result_path, args.overwrite_partial)
    if not allowed:
        print(json.dumps({"status": "refused", "result": str(result_path), "error": refusal}, ensure_ascii=False))
        return 2
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        work_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        print(json.dumps({"status": "failed", "error": f"Cannot create output/work directory: {exc}"}, ensure_ascii=False))
        return 2

    runtime = runtime_record()
    case_path = safe_resolve(args.case)
    input_dir = safe_resolve(args.input_dir)
    case: dict[str, Any] = {}
    case_id: Any = ""
    errors: list[str] = []
    try:
        parsed_case = json.loads(case_path.read_text(encoding="utf-8"))
        if not isinstance(parsed_case, dict):
            raise TypeError("case.json top level must be an object")
        case = parsed_case
        case_id = case.get("case_id", case.get("id", ""))
        if not isinstance(case_id, (str, int, float)) or isinstance(case_id, bool):
            errors.append("case_id/id must be a string or number; an empty case_id placeholder was used")
            case_id = ""
    except Exception as exc:
        errors.append(f"Cannot read case JSON: {type(exc).__name__}: {exc}")
    schema = contract_to_schema(case.get("output_contract", {}))
    factory = PlaceholderFactory(schema)
    result = base_result(case_id, schema, factory, runtime)
    # This is intentionally the first substantive write, before PDF inspection.
    try:
        write_json_atomic(result_path, result)
        early_state = {
            "schema_version": "1.0",
            "case_id": case_id,
            "status": "partial",
            "current_stage": "early_result_written_inventory_pending",
            "paths": {"case": str(case_path), "input_dir": str(input_dir), "output_dir": str(output_dir), "work_dir": str(work_dir), "result": str(result_path), "requirements": str(safe_resolve(args.requirements) if args.requirements else work_dir / "run_requirements.json")},
            "deadline_epoch": args.deadline_epoch if args.deadline_epoch is not None and math.isfinite(args.deadline_epoch) else None,
            "stages": {"partial_result": {"status": "completed", "completed": True}, "input_inventory": {"status": "pending", "completed": False}},
            "output_contract": schema,
            "runtime": runtime,
            "resume_instruction": "Minimal checkpoint written before PDF inspection; do not mark pending scientific or visual work complete.",
            "operational_uncertainties": [INITIAL_UNCERTAINTY]
        }
        write_json_atomic(state_path, early_state)
    except OSError as exc:
        print(json.dumps({"status": "failed", "result": str(result_path), "error": f"Cannot write early partial result/state: {exc}"}, ensure_ascii=False))
        return 2

    requirements_path = safe_resolve(args.requirements) if args.requirements else work_dir / "run_requirements.json"
    requirements: Any = None
    requirements_status = "not_provided"
    if requirements_path.is_file():
        try:
            requirements = json.loads(requirements_path.read_text(encoding="utf-8"))
            requirements_status = "loaded"
        except Exception as exc:
            requirements_status = "failed"
            errors.append(f"Cannot read requirements JSON {requirements_path}: {type(exc).__name__}: {exc}")
    elif args.requirements:
        requirements_status = "missing"
        errors.append(f"Explicit requirements file does not exist: {requirements_path}")

    inventory_deadline = args.deadline_epoch if args.deadline_epoch is not None and math.isfinite(args.deadline_epoch) else None
    sources, inventory_warnings, input_hashes, skipped = inventory_inputs(input_dir, inventory_deadline)
    errors.extend(inventory_warnings)
    result["sources"] = [source_for_contract(item, property_schema(schema, "sources"), factory) for item in sources]
    for message in dict.fromkeys(errors):
        add_runtime_message(result, "uncertainties", message, schema, factory)
    add_runtime_message(
        result,
        "changes",
        f"Inventoried {len(sources)} actual input files with SHA-256; no scientific conclusions were generated.",
        schema,
        factory,
    )
    result["reproduction"]["source_inventory"] = {
        "source_root": str(input_dir),
        "file_count": len(sources),
        "pdf_count": sum(item.get("type") == "pdf" for item in sources),
        "symlinks_not_followed": skipped,
    }
    result = complete_required_fields(result, schema, factory)

    now_epoch = datetime.now(timezone.utc).timestamp()
    if args.deadline_epoch is not None and not math.isfinite(args.deadline_epoch):
        errors.append("--deadline-epoch must be finite; no deadline was set")
        add_runtime_message(result, "uncertainties", errors[-1], schema, factory)
        deadline = None
    else:
        deadline = args.deadline_epoch
    deadline_record = {
        "epoch": deadline,
        "utc": epoch_to_utc(deadline) if deadline is not None else None,
        "remaining_seconds_at_checkpoint": deadline - now_epoch if deadline is not None else None,
        "expired_at_checkpoint": deadline <= now_epoch if deadline is not None else False,
    }
    if deadline_record["expired_at_checkpoint"]:
        add_runtime_message(
            result,
            "uncertainties",
            "The supplied deadline had already expired when initialization checkpointed; later stages remain pending.",
            schema,
            factory,
        )
    result["reproduction"]["deadline"] = deadline_record
    try:
        write_json_atomic(result_path, result)
        case_hash = sha256_file(case_path) if case_path.is_file() else None
    except OSError as exc:
        errors.append(f"Cannot finalize partial result or case hash: {type(exc).__name__}: {exc}")
        case_hash = None
    result_hash = sha256_file(result_path) if result_path.is_file() else None
    requirements_hash = sha256_file(requirements_path) if requirements_path.is_file() else None
    state = {
        "schema_version": "1.0",
        "case_id": case_id,
        "status": "partial",
        "checkpoint": {
            "name": "prepare_run.completed",
            "created_utc": utc_now(),
            "completed": True,
            "description": "Early result and source inventory written; scientific and presentation stages are pending.",
        },
        "current_stage": "prepared",
        "paths": {
            "case": str(case_path),
            "input_dir": str(input_dir),
            "output_dir": str(output_dir),
            "work_dir": str(work_dir),
            "result": str(result_path),
            "requirements": str(requirements_path),
        },
        "hashes": {
            "algorithm": "sha256",
            "case": case_hash,
            "requirements": requirements_hash,
            "result": result_hash,
            "inputs": input_hashes,
        },
        "deadline_epoch": deadline,
        "deadline": deadline_record,
        "stages": {
            "partial_result": {"status": "completed", "completed": True},
            "input_inventory": {"status": "completed_with_warnings" if inventory_warnings else "completed", "completed": not bool(inventory_warnings)},
            "requirements": {"status": requirements_status, "completed": requirements_status in {"loaded", "not_provided"}},
            "requirements_freeze": {"status": "pending", "completed": False},
            "evidence_ledger": {"status": "pending", "completed": False},
            "build": {"status": "pending", "completed": False},
            "mechanical_audit": {"status": "pending", "completed": False},
            "agent_semantic_review": {"status": "pending", "completed": False},
            "render_and_visual_review": {"status": "pending", "completed": False},
            "final_validation": {"status": "pending", "completed": False},
        },
        "output_contract": copy.deepcopy(case.get("output_contract")),
        "requirements": requirements,
        "errors": errors,
        "operational_uncertainties": list(dict.fromkeys([
            INITIAL_UNCERTAINTY,
            *errors,
            *( ["The supplied deadline had already expired when initialization checkpointed; later stages remain pending."] if deadline_record["expired_at_checkpoint"] else [] ),
        ])),
        "skipped_inputs": skipped,
        "runtime": runtime,
        "resume_instruction": "Update this checkpoint after each real stage; do not mark a pending or unverified stage complete.",
    }
    try:
        write_json_atomic(state_path, state)
    except OSError as exc:
        errors.append(f"Cannot write run_state.json: {type(exc).__name__}: {exc}")
    summary = {
        "result": str(result_path),
        "run_state": str(state_path),
        "status": "partial",
        "case_id": case_id,
        "sources": len(sources),
        "pdfs": sum(item.get("type") == "pdf" for item in sources),
        "deadline_epoch": deadline,
        "errors": len(errors),
        "scientific_results": "not_generated",
    }
    print(json.dumps(summary, ensure_ascii=False))
    return 2 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
