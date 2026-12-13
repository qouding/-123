#!/usr/bin/env python3
"""Output-contract and deliverable verification for visualization cases.

Reads case.json (case_id + output_contract + deliverables), initializes an honest
partial result, builds a skeleton, and strictly verifies the finished result.
The verifier checks nested contract fields, array element types, enums, scalar
types, and the existence/non-emptiness/format of every declared deliverable.

Standard library only. No network.

Usage:
  python contract.py extract --case /input/case.json
  python contract.py init --case /input/case.json --out /app/output/result.json
  python contract.py skeleton --case /input/case.json --out /app/work/result-skeleton.json
  python contract.py verify --case /input/case.json --result /app/output/result.json
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from typing import Any, Dict, List, Optional

PLACEHOLDER_TOKENS = (
    "TODO", "TBD", "PLACEHOLDER", "<FILL>", "<PLACEHOLDER>", "待填", "待补充",
    "略", "见上文", "同上", "N/A-PLACEHOLDER",
)
OPTIONAL_EMPTY_FIELDS = {"limitations", "uncertainty", "change_records", "notes", "warnings"}
STATUS_VALUES = {"ok", "partial", "failed"}


def load_json(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"{path} is not a JSON object")
    return data


def contract_keys(case: Dict[str, Any]) -> Dict[str, Any]:
    oc = case.get("output_contract")
    return oc if isinstance(oc, dict) and oc else {}


def _kind(spec: Any) -> str:
    if isinstance(spec, str):
        return "enum" if "|" in spec else "scalar"
    if isinstance(spec, list):
        return "list"
    if isinstance(spec, dict):
        return "object"
    return "scalar"


def _enum_values(spec: Any) -> List[str]:
    return [v.strip() for v in spec.split("|") if v.strip()] if isinstance(spec, str) and "|" in spec else []


def _placeholder_in(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        v = value.strip()
        return v == "" or v.upper() in PLACEHOLDER_TOKENS or v in PLACEHOLDER_TOKENS
    if isinstance(value, (list, dict)):
        s = json.dumps(value, ensure_ascii=False)
        return any(tok in s for tok in PLACEHOLDER_TOKENS)
    return False


def skeleton_for(case: Dict[str, Any]) -> Dict[str, Any]:
    """Build an unfilled skeleton; enum defaults are never prefilled as answers."""
    skel: Dict[str, Any] = {"case_id": case.get("case_id")}
    for key, spec in contract_keys(case).items():
        kind = _kind(spec)
        if kind == "list":
            skel[key] = []
        elif kind == "object":
            skel[key] = {}
        else:
            skel[key] = None
    return skel


def initial_result(case: Dict[str, Any]) -> Dict[str, Any]:
    result = skeleton_for(case)
    result.update({
        "status": "partial",
        "sources": [],
        "uncertainty": ["Run initialized; analysis and deliverables are not yet complete."],
        "change_records": [],
    })
    return result


def _validate_spec(path: str, value: Any, spec: Any, failures: List[str]) -> None:
    key = path.rsplit(".", 1)[-1]
    if _placeholder_in(value):
        failures.append(f"{path}: missing/placeholder value")
        return
    kind = _kind(spec)
    if kind == "enum":
        allowed = _enum_values(spec)
        if not isinstance(value, str) or value not in allowed:
            failures.append(f"{path}: expected one of {allowed}, got {value!r}")
        return
    if kind == "list":
        if not isinstance(value, list):
            failures.append(f"{path}: expected list, got {type(value).__name__}")
            return
        if not value and key not in OPTIONAL_EMPTY_FIELDS:
            failures.append(f"{path}: empty list is not a completed result")
        if spec:
            for i, item in enumerate(value):
                _validate_spec(f"{path}[{i}]", item, spec[0], failures)
        return
    if kind == "object":
        if not isinstance(value, dict):
            failures.append(f"{path}: expected object, got {type(value).__name__}")
            return
        if not value and spec:
            failures.append(f"{path}: empty object is not a completed result")
            return
        for child_key, child_spec in spec.items():
            if child_key not in value:
                failures.append(f"{path}.{child_key}: missing field")
            else:
                _validate_spec(f"{path}.{child_key}", value[child_key], child_spec, failures)
        return

    type_name = str(spec).strip().lower() if isinstance(spec, str) else "string"
    if type_name in ("number", "float"):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            failures.append(f"{path}: expected number")
    elif type_name in ("integer", "int"):
        if isinstance(value, bool) or not isinstance(value, int):
            failures.append(f"{path}: expected integer")
    elif type_name in ("boolean", "bool"):
        if not isinstance(value, bool):
            failures.append(f"{path}: expected boolean")
    elif type_name in ("object", "dict"):
        if not isinstance(value, dict):
            failures.append(f"{path}: expected object")
    elif type_name in ("any", "json"):
        return
    else:
        if not isinstance(value, str) or not value.strip():
            failures.append(f"{path}: expected non-empty string")


def _safe_deliverable_path(output_dir: str, relative: str) -> Optional[str]:
    if os.path.isabs(relative):
        return None
    root = os.path.realpath(output_dir)
    target = os.path.realpath(os.path.join(root, relative))
    return target if target == root or target.startswith(root + os.sep) else None


def _check_file_format(path: str) -> Optional[str]:
    low = path.lower()
    try:
        with open(path, "rb") as fh:
            prefix = fh.read(256)
        if low.endswith(".json"):
            with open(path, "r", encoding="utf-8") as fh:
                json.load(fh)
        elif low.endswith(".csv"):
            with open(path, "r", encoding="utf-8", newline="") as fh:
                rows = list(csv.reader(fh))
            if len(rows) < 1 or not any(any(cell.strip() for cell in row) for row in rows):
                return "CSV has no content"
        elif low.endswith(".png") and prefix[:8] != b"\x89PNG\r\n\x1a\n":
            return "invalid PNG signature"
        elif low.endswith(".pdf") and not prefix.startswith(b"%PDF"):
            return "invalid PDF signature"
        elif low.endswith(".svg") and b"<svg" not in prefix and b"<svg" not in open(path, "rb").read():
            return "invalid SVG content"
    except Exception as exc:
        return f"unreadable/invalid content: {exc}"
    return None


def verify(case: Dict[str, Any], result: Dict[str, Any], output_dir: Optional[str] = None) -> List[str]:
    failures: List[str] = []
    case_id = case.get("case_id")
    if case_id is not None and result.get("case_id") != case_id:
        failures.append(f"case_id mismatch: expected {case_id!r}, got {result.get('case_id')!r}")
    for key, spec in contract_keys(case).items():
        if key not in result:
            failures.append(f"missing contract field: {key}")
        else:
            _validate_spec(key, result[key], spec, failures)

    status = result.get("status")
    if status not in STATUS_VALUES:
        failures.append(f"status must be one of {sorted(STATUS_VALUES)}")
    if status == "ok" and not result.get("sources"):
        failures.append("status=ok requires a non-empty sources list")
    for key in ("uncertainty", "change_records"):
        if key not in result or not isinstance(result[key], list):
            failures.append(f"{key} must be present as a list")

    if output_dir is not None:
        for item in case.get("deliverables", []) or []:
            if not isinstance(item, str) or not item.strip():
                failures.append(f"invalid deliverable declaration: {item!r}")
                continue
            target = _safe_deliverable_path(output_dir, item)
            if target is None:
                failures.append(f"deliverable escapes output directory: {item}")
            elif not os.path.isfile(target):
                failures.append(f"missing deliverable: {item}")
            elif os.path.getsize(target) == 0:
                failures.append(f"empty deliverable: {item}")
            else:
                problem = _check_file_format(target)
                if problem:
                    failures.append(f"deliverable {item}: {problem}")
    return failures


def cmd_extract(args: argparse.Namespace) -> int:
    case = load_json(args.case)
    oc = contract_keys(case)
    print(json.dumps({"case_id": case.get("case_id"), "title": case.get("title"),
                      "contract_keys": list(oc.keys()),
                      "deliverables": case.get("deliverables", []),
                      "checklist": len(oc)}, ensure_ascii=False, indent=2))
    return 0


def _write_json(path: str, value: Dict[str, Any]) -> None:
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(value, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, path)


def cmd_skeleton(args: argparse.Namespace) -> int:
    case = load_json(args.case)
    skel = skeleton_for(case)
    _write_json(args.out, skel)
    print(json.dumps({"keys": list(skel), "wrote": args.out}, ensure_ascii=False))
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    case = load_json(args.case)
    result = initial_result(case)
    _write_json(args.out, result)
    print(json.dumps({"case_id": result.get("case_id"), "status": "partial", "wrote": args.out}, ensure_ascii=False))
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    case = load_json(args.case)
    result = load_json(args.result)
    output_dir = args.output_dir or os.path.dirname(os.path.abspath(args.result))
    failures = verify(case, result, output_dir)
    print(json.dumps({"failures": failures, "ok": not failures,
                      "output_dir": output_dir}, ensure_ascii=False, indent=2))
    return 0 if not failures else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    extract = sub.add_parser("extract")
    extract.add_argument("--case", required=True)
    extract.set_defaults(func=cmd_extract)
    skeleton = sub.add_parser("skeleton")
    skeleton.add_argument("--case", required=True)
    skeleton.add_argument("--out", required=True)
    skeleton.set_defaults(func=cmd_skeleton)
    init = sub.add_parser("init", help="write an honest partial result before analysis")
    init.add_argument("--case", required=True)
    init.add_argument("--out", required=True)
    init.set_defaults(func=cmd_init)
    check = sub.add_parser("verify")
    check.add_argument("--case", required=True)
    check.add_argument("--result", required=True)
    check.add_argument("--output-dir", default=None)
    check.set_defaults(func=cmd_verify)
    return parser


def main(argv: List[str]) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
