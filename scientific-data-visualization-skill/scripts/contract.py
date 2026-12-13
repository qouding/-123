#!/usr/bin/env python3
"""Output-contract helpers for research-data-visualization cases.

Reads /input/case.json (case_id + output_contract + deliverables), builds a
result.json skeleton, and verifies that a finished result.json carries the
original case_id and every output_contract field with a value, the right shape,
and no placeholder.

Standard library only. No network.

Usage:
  python contract.py extract --case /input/case.json
  python contract.py skeleton --case /input/case.json --out /app/work/result-skeleton.json
  python contract.py verify --case /input/case.json --result /app/output/result.json
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Dict, List


PLACEHOLDER_TOKENS = (
    "TODO", "TBD", "PLACEHOLDER", "<FILL>", "<PLACEHOLDER>", "待填", "待补充",
    "略", "见上文", "同上", "N/A-PLACEHOLDER",
)


def load_json(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"{path} is not a JSON object")
    return data


def contract_keys(case: Dict[str, Any]) -> Dict[str, Any]:
    oc = case.get("output_contract")
    if not isinstance(oc, dict) or not oc:
        return {}
    return oc


def _kind(type_spec: Any) -> str:
    """Classify a contract type spec into scalar/list/table/enum."""
    if isinstance(type_spec, str):
        s = type_spec.strip().lower()
        if "|" in s:
            return "enum"
        return "scalar"
    if isinstance(type_spec, list):
        return "list"
    if isinstance(type_spec, dict):
        return "table"
    return "scalar"


def _enum_values(type_spec: Any) -> List[str]:
    if isinstance(type_spec, str) and "|" in type_spec:
        return [v.strip() for v in type_spec.split("|") if v.strip()]
    return []


def _placeholder_in(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        v = value.strip()
        if v == "":
            return True
        if v.upper() in PLACEHOLDER_TOKENS or v in PLACEHOLDER_TOKENS:
            return True
    if isinstance(value, (list, dict)):
        s = json.dumps(value, ensure_ascii=False)
        return any(tok in s for tok in PLACEHOLDER_TOKENS)
    return False


def skeleton_for(case: Dict[str, Any]) -> Dict[str, Any]:
    skel: Dict[str, Any] = {"case_id": case.get("case_id")}
    for key, spec in contract_keys(case).items():
        kind = _kind(spec)
        if kind == "enum":
            skel[key] = _enum_values(spec)[0] if _enum_values(spec) else None
        elif kind == "list":
            skel[key] = []
        elif kind == "table":
            skel[key] = {}
        else:
            skel[key] = None
    return skel


def verify(case: Dict[str, Any], result: Dict[str, Any]) -> List[str]:
    """Return a list of failure strings (empty means pass)."""
    fails: List[str] = []
    case_id = case.get("case_id")
    if case_id is not None and result.get("case_id") != case_id:
        fails.append(f"case_id mismatch: expected {case_id!r}, got {result.get('case_id')!r}")
    for key, spec in contract_keys(case).items():
        if key not in result:
            fails.append(f"missing contract field: {key}")
            continue
        value = result[key]
        kind = _kind(spec)
        if _placeholder_in(value):
            fails.append(f"field {key} is a placeholder/empty")
        if kind == "enum":
            allowed = _enum_values(spec)
            if allowed and value not in allowed:
                fails.append(f"field {key} value {value!r} not in {allowed}")
        elif kind == "list":
            if not isinstance(value, list):
                fails.append(f"field {key} should be a list, got {type(value).__name__}")
        elif kind == "table":
            if not isinstance(value, dict):
                fails.append(f"field {key} should be an object, got {type(value).__name__}")
    return fails


def cmd_extract(args: argparse.Namespace) -> int:
    case = load_json(args.case)
    oc = contract_keys(case)
    print(json.dumps({
        "case_id": case.get("case_id"),
        "title": case.get("title"),
        "contract_keys": list(oc.keys()),
        "deliverables": case.get("deliverables", []),
        "checklist": len(oc.keys()),
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_skeleton(args: argparse.Namespace) -> int:
    case = load_json(args.case)
    skel = skeleton_for(case)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(skel, fh, ensure_ascii=False, indent=2)
    print(json.dumps({"keys": list(skel.keys()), "wrote": args.out}, ensure_ascii=False))
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    case = load_json(args.case)
    result = load_json(args.result)
    fails = verify(case, result)
    print(json.dumps({"failures": fails, "ok": not fails}, ensure_ascii=False, indent=2))
    return 0 if not fails else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract", help="list case_id, contract keys and deliverables")
    e.add_argument("--case", required=True)
    e.set_defaults(func=cmd_extract)
    s = sub.add_parser("skeleton", help="write a result.json skeleton")
    s.add_argument("--case", required=True)
    s.add_argument("--out", required=True)
    s.set_defaults(func=cmd_skeleton)
    v = sub.add_parser("verify", help="verify a finished result.json against the contract")
    v.add_argument("--case", required=True)
    v.add_argument("--result", required=True)
    v.set_defaults(func=cmd_verify)
    return p


def main(argv: List[str]) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
