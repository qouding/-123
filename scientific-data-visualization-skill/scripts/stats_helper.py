#!/usr/bin/env python3
"""Statistical summaries and explicitly requested tests for visualization cases.

Computes n, mean, SD, SEM, 95% CI, normality and variance diagnostics from real
CSV/TSV/SQLite data. Excluded rows are counted. No significance test is run by
default; a test must be explicitly requested with --test.

Usage:
  python stats_helper.py summarize --data data.csv --column value --out stats.json
  python stats_helper.py summarize --data data.csv --column value --group label --out stats.json
  python stats_helper.py summarize --data data.csv --column value --group label \
      --test welch --out stats.json
  python stats_helper.py summarize --data data.sqlite --table measurements \
      --column value --group label --test kruskal --out stats.json
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd
from scipy import stats as sps


def describe(values: List[float]) -> Dict[str, Any]:
    arr = np.asarray(values, dtype=float)
    arr = arr[np.isfinite(arr)]
    n = int(arr.size)
    if n == 0:
        return {"n": 0}
    mean = float(np.mean(arr))
    sd = float(np.std(arr, ddof=1)) if n >= 2 else None
    sem = float(sd / np.sqrt(n)) if sd is not None else None
    ci95 = list(sps.t.interval(0.95, n - 1, loc=mean, scale=sem)) if sem is not None else None
    out: Dict[str, Any] = {"n": n, "mean": mean, "sd": sd, "sem": sem,
                           "ci95": ci95, "min": float(arr.min()), "max": float(arr.max())}
    if n >= 3:
        try:
            w, p = sps.shapiro(arr)
            out["shapiro"] = {"W": float(w), "p": float(p), "normal": bool(p > 0.05)}
        except Exception as exc:
            out["shapiro"] = {"status": "not_computed", "reason": str(exc)}
    return out


def compare(a: List[float], b: List[float], names=("A", "B"), test: str = "welch") -> Dict[str, Any]:
    arr_a, arr_b = np.asarray(a, float), np.asarray(b, float)
    out: Dict[str, Any] = {"groups": {names[0]: describe(a), names[1]: describe(b)},
                           "test": test}
    if len(arr_a) < 2 or len(arr_b) < 2:
        out["status"] = "not_computed"
        out["reason"] = "each group needs at least two observations"
        return out
    lev = sps.levene(arr_a, arr_b)
    out["levene"] = {"statistic": float(lev.statistic), "p": float(lev.pvalue),
                     "equal_var": bool(lev.pvalue > 0.05)}
    mean_diff = float(np.mean(arr_a) - np.mean(arr_b))
    na, nb = len(arr_a), len(arr_b)
    if test in ("welch", "student"):
        equal = test == "student"
        result = sps.ttest_ind(arr_a, arr_b, equal_var=equal)
        if equal:
            pooled = ((na - 1) * np.var(arr_a, ddof=1) + (nb - 1) * np.var(arr_b, ddof=1)) / (na + nb - 2)
            se = np.sqrt(pooled * (1 / na + 1 / nb))
            dof = na + nb - 2
        else:
            va, vb = np.var(arr_a, ddof=1), np.var(arr_b, ddof=1)
            se = np.sqrt(va / na + vb / nb)
            dof = (va / na + vb / nb) ** 2 / ((va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1))
        margin = sps.t.ppf(0.975, dof) * se
        out["t_test"] = {"statistic": float(result.statistic), "p": float(result.pvalue),
                         "welch": not equal}
        out["mean_difference"] = {"estimate": mean_diff,
                                  "ci95": [float(mean_diff - margin), float(mean_diff + margin)]}
        s_pool = np.sqrt(((na - 1) * np.var(arr_a, ddof=1) + (nb - 1) * np.var(arr_b, ddof=1)) / (na + nb - 2))
        if s_pool > 0:
            out["cohens_d"] = float(mean_diff / s_pool)
    elif test == "mannwhitney":
        result = sps.mannwhitneyu(arr_a, arr_b, alternative="two-sided")
        out["mann_whitney"] = {"statistic": float(result.statistic), "p": float(result.pvalue)}
        out["rank_biserial"] = float(2 * result.statistic / (na * nb) - 1)
    else:
        raise ValueError(f"unsupported two-group test: {test}")
    out["status"] = "computed"
    return out


def load_table(path: str, table: Optional[str]) -> pd.DataFrame:
    low = path.lower()
    if low.endswith((".sqlite", ".sqlite3", ".db")):
        with sqlite3.connect(path) as con:
            names = pd.read_sql_query(
                "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name", con)["name"].tolist()
            chosen = table or (names[0] if names else None)
            if not chosen or chosen not in names:
                raise ValueError(f"SQLite table not found; available: {names}")
            quoted = chosen.replace('"', '""')
            return pd.read_sql_query(f'SELECT * FROM "{quoted}"', con)
    if low.endswith(".csv"):
        return pd.read_csv(path)
    if low.endswith(".tsv"):
        return pd.read_csv(path, sep="\t")
    raise ValueError("stats_helper supports CSV, TSV and SQLite")


def error_bar_recommendation(n: int) -> str:
    if n < 2:
        return "none (n<2)"
    if n < 10:
        return "SD or individual points"
    return "SEM or 95% CI (declare the choice explicitly)"


def main(argv: List[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("summarize")
    parser.add_argument("--data", required=True)
    parser.add_argument("--table", default=None)
    parser.add_argument("--column", required=True)
    parser.add_argument("--group", default=None)
    parser.add_argument("--test", choices=["none", "welch", "student", "mannwhitney", "kruskal"],
                        default="none")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)

    try:
        df = load_table(args.data, args.table)
        if args.column not in df.columns:
            raise ValueError(f"column {args.column!r} not found; available: {list(df.columns)}")
        if args.group and args.group not in df.columns:
            raise ValueError(f"group column {args.group!r} not found")
        work = df.copy()
        input_n = len(work)
        missing_group = int(work[args.group].isna().sum()) if args.group else 0
        if args.group:
            work = work[work[args.group].notna()]
        numeric = pd.to_numeric(work[args.column], errors="coerce")
        missing_value = int(work[args.column].isna().sum())
        before_numeric = len(work)
        work = work[numeric.notna() & np.isfinite(numeric)]
        excluded_numeric = before_numeric - len(work)
        work[args.column] = pd.to_numeric(work[args.column])
        base = {"column": args.column, "group_by": args.group, "input_n": int(input_n),
                "used_n": int(len(work)),
                "excluded": {"missing_group": missing_group,
                             "missing_value": missing_value,
                             "non_numeric_or_non_finite": int(excluded_numeric)},
                "test_requested": args.test}
        if args.group:
            grouped = {str(name): part[args.column].astype(float).tolist()
                       for name, part in work.groupby(args.group, sort=True)}
            base["groups"] = {name: describe(vals) for name, vals in grouped.items()}
            base["error_bar_recommendation"] = {name: error_bar_recommendation(len(vals))
                                                for name, vals in grouped.items()}
            if args.test == "none":
                base["comparison"] = {"status": "not_tested", "markers": "not_tested"}
            elif args.test == "kruskal":
                if len(grouped) < 2 or any(len(v) < 2 for v in grouped.values()):
                    raise ValueError("Kruskal-Wallis needs >=2 groups with >=2 observations each")
                result = sps.kruskal(*grouped.values())
                n_total = sum(len(v) for v in grouped.values())
                epsilon2 = max(0.0, (float(result.statistic) - len(grouped) + 1) /
                               (n_total - len(grouped)))
                base["comparison"] = {"status": "computed", "test": "kruskal",
                                      "statistic": float(result.statistic), "p": float(result.pvalue),
                                      "epsilon_squared": epsilon2,
                                      "note": "omnibus test only; no pairwise markers without a correction method"}
            elif len(grouped) == 2:
                names = list(grouped)
                base["comparison"] = compare(grouped[names[0]], grouped[names[1]], names, args.test)
            else:
                raise ValueError("two-group tests require exactly two groups; use --test kruskal or no test")
        else:
            values = work[args.column].astype(float).tolist()
            base["summary"] = describe(values)
            base["error_bar_recommendation"] = error_bar_recommendation(len(values))
            if args.test != "none":
                raise ValueError("a comparison test requires --group")
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(base, fh, ensure_ascii=False, indent=2)
        print(json.dumps(base, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
