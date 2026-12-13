#!/usr/bin/env python3
"""Strict completeness checks for a case result.json.

The checker fails closed: without a readable explicit field list or a readable
output contract it cannot certify completeness and exits 1. When --case is
provided, result.case_id must exactly equal case.json.case_id and the
"<FILL_FROM_CASE>" placeholder is rejected.

Supported contracts:
  * required_fields.json: a list of dot paths, or {required_fields: [...]};
  * case.json output_contract/result_schema: the same field-list form, or a
    JSON Schema object with required/properties. Nested required fields and the
    basic JSON types object/array/string/number/integer/boolean/null are checked.
  * Present empty objects/arrays are valid values; null, "" and the draft
    placeholder are not. This allows truthful `"missing": {}` results.

Usage:
  python3 validate_result.py --result /app/output/result.json \
      --required /app/work/required_fields.json
  python3 validate_result.py --result /app/output/result.json --case /input/case.json

Exit code 0 means all checks passed; 1 means the result is incomplete or the
contract cannot be established. A JSON report is always printed to stdout.
"""

import argparse
import json
import sys


def get_path(obj, path):
    cur = obj
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return None, False
    return cur, True


def _field_names(items):
    out = []
    for x in items:
        if isinstance(x, str):
            out.append(x)
        elif isinstance(x, dict) and x.get("required", True):
            name = x.get("path", x.get("name", x.get("field")))
            if name:
                out.append(str(name))
    return [x for x in out if x]


def _walk_schema(schema, prefix="", required_paths=None, type_schemas=None):
    """Collect actually required paths and their schemas from a JSON Schema."""
    required_paths = [] if required_paths is None else required_paths
    type_schemas = {} if type_schemas is None else type_schemas
    if not isinstance(schema, dict):
        return required_paths, type_schemas
    props = schema.get("properties", {})
    for name in schema.get("required", []):
        if name not in props:
            continue
        path = f"{prefix}.{name}" if prefix else str(name)
        required_paths.append(path)
        type_schemas[path] = props[name]
        _walk_schema(props[name], path, required_paths, type_schemas)
    return required_paths, type_schemas


def parse_contract(contract):
    """Return (required_paths, type_schemas), or ([], {}) if unrecognised."""
    if isinstance(contract, str):
        try:
            contract = json.loads(contract)
        except json.JSONDecodeError:
            return ([x.strip() for x in contract.split(",") if x.strip()], {})
    if isinstance(contract, list):
        return _field_names(contract), {}
    if not isinstance(contract, dict):
        return [], {}
    if "properties" in contract or "required" in contract:
        if isinstance(contract.get("properties"), dict):
            return _walk_schema(contract)
    for key in ("required_fields", "fields", "required"):
        if isinstance(contract.get(key), list):
            return _field_names(contract[key]), {}
    if "name" in contract or "field" in contract or "path" in contract:
        return _field_names([contract]), {}
    # A plain field->description mapping is treated as all fields required.
    ignored = {"description", "title", "version", "type", "$schema"}
    names = [str(k) for k in contract if k not in ignored]
    return names, {}


def extract_contract(case_obj):
    if not isinstance(case_obj, dict):
        return None
    for key in ("output_contract", "outputContract", "output_contract_fields",
                "result_schema", "expected_fields"):
        if key in case_obj:
            return case_obj[key]
    for key in ("contract", "grader", "verifier"):
        value = case_obj.get(key)
        if isinstance(value, dict):
            for subkey in ("output_contract", "result_schema", "required_fields"):
                if subkey in value:
                    return value[subkey]
    return None


def load_required(path):
    with open(path, encoding="utf-8") as fh:
        return parse_contract(json.load(fh))


def _matches_type(value, expected):
    checks = {
        "object": lambda x: isinstance(x, dict),
        "array": lambda x: isinstance(x, list),
        "string": lambda x: isinstance(x, str),
        "number": lambda x: isinstance(x, (int, float)) and not isinstance(x, bool),
        "integer": lambda x: isinstance(x, int) and not isinstance(x, bool),
        "boolean": lambda x: isinstance(x, bool),
        "null": lambda x: x is None,
    }
    if isinstance(expected, list):
        return any(_matches_type(value, t) for t in expected)
    return checks.get(expected, lambda x: True)(value)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--required", default=None)
    ap.add_argument("--case", default=None)
    args = ap.parse_args()
    report = {"result_path": args.result, "checks": [], "missing": [],
              "type_errors": [], "complete": False}

    def check(name, ok, **extra):
        report["checks"].append({"check": name, "ok": bool(ok), **extra})
        return bool(ok)

    try:
        with open(args.result, encoding="utf-8") as fh:
            result = json.load(fh)
        check("valid_json", True)
    except Exception as exc:  # noqa: BLE001
        check("valid_json", False, error=f"{type(exc).__name__}: {exc}")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1

    cid = result.get("case_id") if isinstance(result, dict) else None
    cid_ok = isinstance(cid, str) and bool(cid.strip()) and cid != "<FILL_FROM_CASE>"
    check("case_id", cid_ok, value=cid)
    status = result.get("status") if isinstance(result, dict) else None
    check("status", status in ("ok", "partial", "failed"), value=status)

    required, type_schemas = [], {}
    contract_established = False
    if args.required:
        try:
            required, type_schemas = load_required(args.required)
            contract_established = bool(required)
            check("read_required", True)
        except Exception as exc:  # noqa: BLE001
            check("read_required", False, error=f"{type(exc).__name__}: {exc}")
    case_obj = None
    if args.case:
        try:
            with open(args.case, encoding="utf-8") as fh:
                case_obj = json.load(fh)
            check("read_case", True)
            actual = case_obj.get("case_id") if isinstance(case_obj, dict) else None
            check("case_id_matches_case", isinstance(actual, str) and cid == actual,
                  expected=actual, actual=cid)
            contract = extract_contract(case_obj)
            if not required and contract is not None:
                required, type_schemas = parse_contract(contract)
                contract_established = bool(required)
                report["contract_source"] = "case.json"
        except Exception as exc:  # noqa: BLE001
            check("read_case", False, error=f"{type(exc).__name__}: {exc}")

    report["required_fields"] = required
    check("contract_established", contract_established,
          note="supply --required or a parseable output contract in --case")
    for path in required:
        value, present = get_path(result, path)
        nonempty = present and value is not None and value != "" and value != "<FILL_FROM_CASE>"
        check(f"field:{path}", nonempty, present=present)
        if not nonempty:
            report["missing"].append(path)
            continue
        expected = type_schemas.get(path, {}).get("type")
        if expected and not _matches_type(value, expected):
            report["type_errors"].append({"field": path, "expected": expected,
                                          "actual": type(value).__name__})
            check(f"type:{path}", False, expected=expected)
        elif expected:
            check(f"type:{path}", True, expected=expected)

    report["complete"] = bool(report["checks"]) and all(c["ok"] for c in report["checks"])
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["complete"] else 1


if __name__ == "__main__":
    sys.exit(main())
