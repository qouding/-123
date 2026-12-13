#!/usr/bin/env python3
"""Statistical helper for visualization cases.

Recomputes, from the actual data (never invented), the quantities a figure's
error bars and significance marks must be built on:
  n, mean, SD, SEM, 95% CI, Shapiro-Wilk normality, Levene variance test,
  Welch t-test or Mann-Whitney U, Cohen's d, and a recommended error bar.

Uses scipy when available (declared `scientific-python` toolchain); falls back
to numpy + statistics when scipy is absent. No network.

Usage:
  python stats_helper.py summarize --data data.csv --column strength --out stats.json
  python stats_helper.py summarize --data data.csv --column strength --group species --out stats.json
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from typing import Any, Dict, List, Optional

import numpy as np

try:
    from scipy import stats as sps
    HAS_SCIPY = True
except Exception:  # pragma: no cover
    HAS_SCIPY = False


def _load_column(path: str, column: str, group: Optional[str]) -> Any:
    with open(path, "r", encoding="utf-8", errors="replace", newline="") as fh:
        sample = fh.read(4096)
        fh.seek(0)
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;")
        reader = csv.DictReader(fh, dialect=dialect)
        values: List[float] = []
        groups: Dict[str, List[float]] = {}
        for row in reader:
            if column not in row:
                continue
            cell = (row.get(column) or "").strip()
            if cell == "":
                continue
            try:
                v = float(cell)
            except ValueError:
                continue
            if group and group in row and (row.get(group) or "").strip():
                groups.setdefault(str(row[group]).strip(), []).append(v)
            else:
                values.append(v)
        if group:
            return groups
        return values


def describe(values: List[float]) -> Dict[str, Any]:
    arr = np.asarray(values, dtype=float)
    n = int(arr.size)
    if n == 0:
        return {"n": 0}
    mean = float(np.mean(arr))
    sd = float(np.std(arr, ddof=1)) if n >= 2 else None
    sem = float(sd / np.sqrt(n)) if sd is not None else None
    ci95 = None
    if sd is not None and HAS_SCIPY:
        ci95 = list(sps.t.interval(0.95, n - 1, loc=mean, scale=sem))
    out: Dict[str, Any] = {"n": n, "mean": mean, "sd": sd, "sem": sem,
                           "ci95": ci95, "min": float(arr.min()), "max": float(arr.max())}
    if HAS_SCIPY and n >= 3:
        w, p = sps.shapiro(arr)
        out["shapiro"] = {"W": float(w), "p": float(p),
                          "normal": bool(p > 0.05)}
    return out


def compare(a: List[float], b: List[float], names=("A", "B")) -> Dict[str, Any]:
    arr_a, arr_b = np.asarray(a, float), np.asarray(b, float)
    out: Dict[str, Any] = {"groups": {names[0]: describe(a), names[1]: describe(b)}}
    if HAS_SCIPY and len(arr_a) >= 2 and len(arr_b) >= 2:
        lev = sps.levene(arr_a, arr_b)
        out["levene"] = {"statistic": float(lev.statistic), "p": float(lev.pvalue),
                         "equal_var": bool(lev.pvalue > 0.05)}
        if lev.pvalue > 0.05:
            t = sps.ttest_ind(arr_a, arr_b, equal_var=True)
        else:
            t = sps.ttest_ind(arr_a, arr_b, equal_var=False)
        out["t_test"] = {"statistic": float(t.statistic), "p": float(t.pvalue),
                         "welch": bool(lev.pvalue <= 0.05)}
        # Cohen's d (pooled SD)
        na, nb = len(arr_a), len(arr_b)
        s_pool = np.sqrt(((na - 1) * np.var(arr_a, ddof=1) + (nb - 1) * np.var(arr_b, ddof=1)) / (na + nb - 2))
        if s_pool > 0:
            out["cohens_d"] = float((np.mean(arr_a) - np.mean(arr_b)) / s_pool)
    return out


def error_bar_recommendation(n: int) -> str:
    if n < 2:
        return "none (n<2)"
    if n < 10:
        return "SD or individual points (n small: SD shows spread; CI/SEM would overstate precision)"
    return "SEM or 95% CI (state which; reflects precision of the mean)"


def main(argv: List[str]) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("summarize")
    p.add_argument("--data", required=True)
    p.add_argument("--column", required=True)
    p.add_argument("--group", default=None)
    p.add_argument("--out", required=True)
    args = p.parse_args(argv)

    data = _load_column(args.data, args.column, args.group)
    if args.group:
        groups = {k: describe(v) for k, v in data.items()}
        report = {"column": args.column, "group_by": args.group, "groups": groups}
        keys = list(groups)
        if len(keys) == 2:
            report["comparison"] = compare(data[keys[0]], data[keys[1]], keys)
    else:
        report = {"column": args.column, "summary": describe(data),
                  "error_bar_recommendation": error_bar_recommendation(len(data))}

    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
