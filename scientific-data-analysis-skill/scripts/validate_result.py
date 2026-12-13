#!/usr/bin/env python3
"""
validate_result.py -- check that a result.json is complete against a contract.

Purpose
-------
The single most common failure in a multi-step analysis is a result.json that
is missing a field required by the case's output_contract. This script does the
mechanical part of that check so nothing is left out:

  * result.json is valid JSON;
  * `case_id` is present and non-empty;
  * `status` is one of ok | partial | failed;
  * every required field path is present and not null/empty.

Usage
-----
    python3 validate_result.py --result /app/output/result.json \
        --required /app/work/required_fields.json
    # required_fields.json is either a JSON list of dot paths, or an object
    # {"required_fields": [...]} / {"fields": [...]}.

    python3 validate_result.py --result /app/output/result.json \
        --case /input/case.json
    # tries to auto-extract required field names from the case's output_contract.

Exit code: 0 = complete, 1 = issues found (prints a report). Always prints a
JSON report to stdout.
"""

import argparse
import json
import sys


def get_path(obj, path):
    """Resolve a dotted path like 'results.anova.p' inside a nested dict/list."""
    cur = obj
    for part in path.split("."):
        if isinstance(cur, dict):
            if part not in cur:
                return None, False
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit():
            i = int(part)
            if i >= len(cur):
                return None, False
            cur = cur[i]
        else:
            return None, False
    return cur, True


def is_empty(v):
    return v is None or v == "" or v == [] or v == {}


def load_required(path):
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if isinstance(data, list):
        return [str(x) for x in data]
    if isinstance(data, dict):
        for key in ("required_fields", "fields", "required"):
            if key in data and isinstance(data[key], list):
                return [str(x) for x in data[key]]
        # fallback: treat string keys as field names
        return [str(k) for k in data.keys()]
    return []


def extract_contract_fields(case_obj):
    """Heuristic extraction of required field names from a case.json."""
    if not isinstance(case_obj, dict):
        return []
    for key in ("output_contract", "outputContract", "output_contract_fields",
                "result_schema", "expected_fields"):
        if key in case_obj:
            return _fields_from(case_obj[key])
    # If output_contract lives under a nested 'contract' or 'grader' key, try them.
    for key in ("contract", "grader", "verifier"):
        v = case_obj.get(key)
        if isinstance(v, dict):
            sub = _fields_from(v)
            if sub:
                return sub
    return []


def _fields_from(v):
    if isinstance(v, list):
        out = []
        for x in v:
            if isinstance(x, str):
                out.append(x)
            elif isinstance(x, dict) and "name" in x:
                out.append(str(x["name"]))
            elif isinstance(x, dict) and "field" in x:
                out.append(str(x["field"]))
        return out
    if isinstance(v, dict):
        # JSON-schema style: {"type": "object", "required": [...], "properties": {...}}
        if isinstance(v.get("properties"), dict) and v.get("properties"):
            return [str(k) for k in v["properties"].keys()]
        for key in ("required_fields", "fields", "required"):
            if key in v and isinstance(v[key], list):
                return [str(x if not isinstance(x, dict) else x.get("name", x.get("field", "")))
                        for x in v[key]]
        # Treat every string key as a required field name (best effort).
        return [str(k) for k in v.keys() if isinstance(v[k], (str, dict, list, int, float, bool))]
    return []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--required", default=None)
    ap.add_argument("--case", default=None)
    args = ap.parse_args()

    report = {"result_path": args.result, "checks": [], "missing": [],
              "complete": False}

    try:
        with open(args.result, encoding="utf-8") as fh:
            res = json.load(fh)
        report["checks"].append({"check": "valid_json", "ok": True})
    except Exception as exc:  # noqa: BLE001
        report["checks"].append({"check": "valid_json", "ok": False,
                                 "error": f"{type(exc).__name__}: {exc}"})
        report["complete"] = False
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1

    # case_id
    cid = res.get("case_id")
    report["checks"].append({"check": "case_id", "ok": bool(cid),
                             "value": cid})
    # status
    st = res.get("status")
    report["checks"].append({"check": "status", "ok": st in ("ok", "partial", "failed"),
                             "value": st})

    # required fields
    required = []
    if args.required:
        required = load_required(args.required)
    if args.case:
        try:
            with open(args.case, encoding="utf-8") as fh:
                case_obj = json.load(fh)
            extracted = extract_contract_fields(case_obj)
            if extracted:
                required = required or extracted
                report["auto_extracted_from_case"] = extracted
        except Exception as exc:  # noqa: BLE001
            report["checks"].append({"check": "read_case", "ok": False,
                                     "error": f"{type(exc).__name__}: {exc}"})

    report["required_fields"] = required
    for path in required:
        val, present = get_path(res, path)
        ok = present and not is_empty(val)
        report["checks"].append({"check": f"field:{path}", "ok": ok,
                                 "present": present})
        if not ok:
            report["missing"].append(path)

    basic_ok = all(c["ok"] for c in report["checks"] if c["check"] in
                   ("valid_json", "case_id", "status"))
    fields_ok = len(report["missing"]) == 0
    report["complete"] = basic_ok and fields_ok

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["complete"] else 1


if __name__ == "__main__":
    sys.exit(main())
