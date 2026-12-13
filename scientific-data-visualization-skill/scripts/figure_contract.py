#!/usr/bin/env python3
"""Figure contract (manifest) — fill before plotting, check after.

Every figure must declare its elements BEFORE it is drawn, so completeness is
checkable rather than asserted. `init` writes an empty manifest; `check` fails
on any missing/placeholder field and, when plotted values are declared, verifies
them against the actual source data.

Standard library only. No network.

Usage:
  python figure_contract.py init --out /app/work/figure_contract.json
  python figure_contract.py check --contract /app/work/figure_contract.json
  python figure_contract.py check --contract /app/work/figure_contract.json --data cleaned.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from typing import Any, Dict, List

REQUIRED = [
    "case_id", "chart_type", "analysis_goal",
    "x_label", "y_label", "legend", "error_bar", "significance",
    "palette", "color_scale_range", "panel_labels", "caption", "data_source",
]
PLACEHOLDERS = ("", "TODO", "TBD", "待填", "待补充", "<", "null", "None")


def _filled(v: Any) -> bool:
    if v is None:
        return False
    if isinstance(v, str):
        s = v.strip()
        if s == "" or s.upper() in ("TODO", "TBD", "NONE", "NULL"):
            return False
        if s.startswith("<") and s.endswith(">"):
            return False
        return True
    if isinstance(v, (list, dict)):
        return len(v) > 0
    return True


def init_manifest() -> Dict[str, Any]:
    return {
        "case_id": "",
        "chart_type": "",
        "analysis_goal": "distribution|comparison|trend|correlation|composition",
        "variables": [],
        "x_label": "", "y_label": "",
        "legend": "",
        "error_bar": {"kind": "SD|SEM|95% CI|none", "n": 0, "declared": False},
        "significance": {"test": "", "alpha": 0.05, "markers": "", "effect_size": ""},
        "palette": {"hexes": [], "cvd_safe": True, "greyscale_note": ""},
        "color_scale_range": "",
        "panel_labels": [],
        "caption": "",
        "data_source": "",
        "export": {"width_cm": 8.9, "dpi": 300, "formats": ["pdf", "svg", "png"]},
        "plotted_values": [],
    }


def _load(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as fh:
        d = json.load(fh)
    return d if isinstance(d, dict) else {}


def _check_fields(manifest: Dict[str, Any]) -> List[str]:
    fails: List[str] = []
    for key in REQUIRED:
        if key not in manifest:
            fails.append(f"missing field: {key}")
        elif not _filled(manifest[key]):
            fails.append(f"field empty/placeholder: {key}")
    err = manifest.get("error_bar", {})
    if isinstance(err, dict):
        if not err.get("declared"):
            fails.append("error_bar.declared must be true (state SD/SEM/CI and n)")
        if err.get("kind") not in ("SD", "SEM", "95% CI", "none"):
            fails.append("error_bar.kind must be SD/SEM/95% CI/none")
        if err.get("kind") != "none" and not err.get("n"):
            fails.append("error_bar.n missing (sample size behind the bar)")
    return fails


def _rows(path: str) -> List[Dict[str, str]]:
    rows: List[Dict[str, str]] = []
    try:
        with open(path, "r", encoding="utf-8", errors="replace", newline="") as fh:
            sample = fh.read(4096)
            fh.seek(0)
            dialect = csv.Sniffer().sniff(sample, delimiters=",\t;")
            for row in csv.DictReader(fh, dialect=dialect):
                rows.append({k: (v or "").strip() for k, v in row.items()})
    except Exception:
        pass
    return rows


def _numeric(values: List[str]) -> List[float]:
    out: List[float] = []
    for v in values:
        if v == "":
            continue
        try:
            out.append(float(v))
        except ValueError:
            continue
    return out


def _verify_values(manifest: Dict[str, Any], path: str) -> List[str]:
    fails: List[str] = []
    plotted = manifest.get("plotted_values", [])
    if not plotted:
        return fails
    rows = _rows(path)
    for item in plotted:
        if not isinstance(item, dict):
            fails.append(f"plotted_values entry not an object: {item!r}")
            continue
        label, value, src = item.get("label"), item.get("value"), item.get("source_column")
        group_col = item.get("group_column")
        group_val = item.get("group_value")
        if src is None or value is None:
            fails.append(f"plotted value {label!r} missing value/source_column")
            continue
        sel = rows
        if group_col is not None and group_val is not None:
            sel = [r for r in rows if r.get(str(group_col)) == str(group_val)]
        vals = _numeric([r.get(str(src), "") for r in sel])
        if not vals:
            where = f" where {group_col}={group_val!r}" if group_col else ""
            fails.append(f"plotted value {label!r}: source column {src!r}{where} not found/numeric")
            continue
        mean = statistics.mean(vals)
        sd = statistics.stdev(vals) if len(vals) >= 2 else 0.0
        candidates = [mean, sd, float(len(vals)), min(vals), max(vals)]
        if not any(abs(float(value) - c) <= 0.01 * max(abs(c), 1e-9) for c in candidates):
            where = f" where {group_col}={group_val!r}" if group_col else ""
            fails.append(f"plotted value {label!r}={value} does not match source {src!r}{where} "
                         f"(mean={mean:.4f}, sd={sd:.4f}, n={len(vals)})")
    return fails


def main(argv: List[str]) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("init")
    i.add_argument("--out", required=True)
    c = sub.add_parser("check")
    c.add_argument("--contract", required=True)
    c.add_argument("--data", default=None)
    args = p.parse_args(argv)

    if args.cmd == "init":
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(init_manifest(), fh, ensure_ascii=False, indent=2)
        print(json.dumps({"wrote": args.out, "required_fields": len(REQUIRED)}, ensure_ascii=False))
        return 0

    manifest = _load(args.contract)
    fails = _check_fields(manifest)
    if args.data:
        fails += _verify_values(manifest, args.data)
    report = {"ok": not fails, "failures": fails}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
