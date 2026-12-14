#!/usr/bin/env python3
"""Independent source-to-figure verification.

Reads the execution plan written by run_case.py, reloads the original data and
checks the actual plot_data/statistics against an independent recomputation.
Also checks SVG labels and exported PNG resolution. This is data/structure QA;
visual judgement at target physical size remains a separate required step.

Usage:
  python verify_case.py --plan /app/output/evidence/execution_plan.json \
      --output /app/output --out /app/output/evidence/figure_verification.json
"""
from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd

from render_figure import load_table
from vizlib import read_png_geometry


def _close(a: Any, b: Any, tol: float = 1e-8) -> bool:
    try:
        aa, bb = float(a), float(b)
    except (TypeError, ValueError):
        return False
    if math.isnan(aa) and math.isnan(bb):
        return True
    return abs(aa - bb) <= tol * max(1.0, abs(aa), abs(bb))


def _expected_rows(original: pd.DataFrame, spec: Dict[str, Any], numeric: List[str], group: str | None) -> pd.DataFrame:
    work = original.copy()
    if spec.get("deduplicate"):
        work = work.drop_duplicates(keep="first").reset_index(drop=True)
    if group:
        work = work[work[group].notna()]
    for col in numeric:
        work[col] = pd.to_numeric(work[col], errors="coerce")
    mask = work[numeric].notna().all(axis=1)
    for col in numeric:
        mask &= np.isfinite(work[col].to_numpy(dtype=float))
    work = work.loc[mask].copy()
    work["source_row"] = work.index.astype(int)
    return work.reset_index(drop=True)


def _compare_plot_rows(expected: pd.DataFrame, actual: pd.DataFrame,
                       columns: List[str], group: str | None) -> List[str]:
    failures: List[str] = []
    if len(expected) != len(actual):
        return [f"plot row count {len(actual)} != independently recomputed {len(expected)}"]
    if "source_row" not in actual.columns:
        return ["plot_data lacks source_row lineage"]
    if list(expected["source_row"]) != list(actual["source_row"]):
        failures.append("source_row sequence differs from independent filtering")
    for col in columns:
        if col not in actual.columns:
            failures.append(f"plot_data missing column {col}")
            continue
        for i, (left, right) in enumerate(zip(expected[col], actual[col])):
            if not _close(left, right):
                failures.append(f"plot_data {col}[{i}]={right!r} != source-derived {left!r}")
                break
    if group:
        if group not in actual.columns:
            failures.append(f"plot_data missing group column {group}")
        elif list(expected[group].astype(str)) != list(actual[group].astype(str)):
            failures.append("group labels differ from independent filtering")
    return failures


def verify_figure(spec: Dict[str, Any], output: Path) -> Dict[str, Any]:
    name = spec["name"]
    base = output / name
    failures: List[str] = []
    checks: List[str] = []
    original = load_table(spec["original_data"], spec.get("table"))
    plot_data = pd.read_csv(base.with_suffix(".plot_data.csv"))
    stats = json.loads(base.with_suffix(".stats.json").read_text(encoding="utf-8"))
    manifest = json.loads(base.with_suffix(".manifest.json").read_text(encoding="utf-8"))
    kind = spec["kind"]

    if kind == "histogram":
        column = spec.get("column") or spec.get("y") or spec.get("x")
        expected = _expected_rows(original, spec, [column], None)
        failures += _compare_plot_rows(expected, plot_data, [column], None)
        summary = stats.get("summary", {})
        if not _close(summary.get("mean"), expected[column].mean()):
            failures.append("histogram mean does not match independent recomputation")
        checks.append("histogram source rows and mean")
    elif kind == "scatter":
        expected = _expected_rows(original, spec, [spec["x"], spec["y"]], spec.get("group"))
        failures += _compare_plot_rows(expected, plot_data, [spec["x"], spec["y"]], spec.get("group"))
        expected_r = expected[[spec["x"], spec["y"]]].corr().iloc[0, 1]
        if not _close(stats.get("pearson_r"), expected_r):
            failures.append("scatter Pearson r does not match independent recomputation")
        checks.append("scatter rows, group mapping and Pearson r")
    elif kind in ("box", "violin", "bar"):
        expected = _expected_rows(original, spec, [spec["y"]], spec["x"])
        failures += _compare_plot_rows(expected, plot_data, [spec["y"]], spec["x"])
        for group_name, part in expected.groupby(spec["x"], sort=True):
            reported = stats["groups"][str(group_name)]
            if not _close(reported["n"], len(part)) or not _close(reported["mean"], part[spec["y"]].mean()):
                failures.append(f"group {group_name}: n/mean mismatch")
            if len(part) >= 2 and not _close(reported["sd"], part[spec["y"]].std(ddof=1)):
                failures.append(f"group {group_name}: SD mismatch")
        if kind == "bar":
            declared = {str(v["group_value"]): float(v["value"]) for v in manifest.get("plotted_values", [])}
            actual_means = expected.groupby(spec["x"])[spec["y"]].mean()
            if set(declared) != set(map(str, actual_means.index)):
                failures.append("bar manifest groups differ from source groups")
            else:
                for group_name, mean_value in actual_means.items():
                    if not _close(declared[str(group_name)], mean_value):
                        failures.append(f"bar mean for {group_name} differs from source")
        checks.append("grouped source rows, n, mean and SD")
    elif kind == "heatmap":
        columns = spec["columns"].split(",") if isinstance(spec.get("columns"), str) else spec.get("columns")
        source_for_corr = original.drop_duplicates(keep="first").reset_index(drop=True) if spec.get("deduplicate") else original
        numeric = source_for_corr[columns].apply(pd.to_numeric, errors="coerce")
        expected_corr = numeric.corr(method=spec.get("method", "pearson"))
        reported = pd.DataFrame(stats["correlation"])
        for col in columns:
            for row in columns:
                if not _close(reported.loc[row, col], expected_corr.loc[row, col]):
                    failures.append(f"correlation {row}/{col} differs from independent recomputation")
        checks.append("heatmap correlation matrix")

    # Check actual vector text and PNG geometry, not only the manifest.
    svg_text = base.with_suffix(".svg").read_text(encoding="utf-8", errors="replace")
    for label_key in ("x_label", "y_label"):
        label = manifest.get(label_key)
        if label and label not in ("n/a", "Variables") and str(label) not in svg_text:
            failures.append(f"actual SVG lacks declared {label_key}: {label}")
    width_cm, height_cm, dpi = read_png_geometry(str(base.with_suffix(".png")))
    if dpi is None or dpi < 300:
        failures.append(f"PNG dpi {dpi} < 300")
    checks.append("actual SVG labels and PNG resolution")
    return {"figure": name, "ok": not failures, "failures": failures,
            "checks": checks, "png_width_cm": width_cm, "png_height_cm": height_cm,
            "effective_dpi": dpi}


def verify_plan(plan: Dict[str, Any], output: str) -> Dict[str, Any]:
    figures = [verify_figure(spec, Path(output)) for spec in plan.get("figures", [])]
    failures = [f"{item['figure']}: {failure}" for item in figures for failure in item["failures"]]
    return {"ok": not failures, "figures": figures, "failures": failures,
            "scope": "source data, plot data, statistics, SVG labels and export geometry; not a substitute for visual review"}


def main(argv: List[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    with open(args.plan, "r", encoding="utf-8") as fh:
        plan = json.load(fh)
    try:
        report = verify_plan(plan, args.output)
    except Exception as exc:
        report = {"ok": False, "failures": [str(exc)], "figures": []}
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(argv=__import__("sys").argv[1:]))
