#!/usr/bin/env python3
"""Data audit for research data visualization cases.

Loads a table (CSV / TSV / SQLite) and reports, per column:
  - inferred dtype, missing counts and the distinct missing tokens,
  - zero counts (kept separate from missing),
  - duplicate rows,
  - numeric outliers by the 1.5*IQR rule (reported, never silently dropped),
  - cardinality of categorical columns.

Writes a machine-readable JSON report. Optionally writes a cleaned CSV plus a
change-log CSV that records every value changed/removed and the rule that did it.

Dependencies: pandas + numpy (the declared `scientific-python` toolchain).
No network. The input file is never modified.

Usage:
  python data_audit.py --input data.csv --out audit.json
  python data_audit.py --input data.sqlite --table measurements --out audit.json
  python data_audit.py --input data.csv --out audit.json --cleaned clean.csv --changelog changes.csv
  # Only when the task/data dictionary explicitly defines duplicate records:
  python data_audit.py --input data.csv --out audit.json --cleaned clean.csv --deduplicate

Identical measurement rows are retained by default: they may be independent
samples. Duplicate counts are reported, never used as an automatic deletion rule.
"""
from __future__ import annotations

import argparse
import csv
import json
import sqlite3
import sys
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd


MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", "未检测", "未检出",
                  "not detected", "not reported", "missing", "无", "—", "-"}


def load_table(path: str, table: Optional[str], sheet: Optional[str] = None) -> pd.DataFrame:
    low = path.lower()
    if low.endswith((".sqlite", ".sqlite3", ".db")):
        con = sqlite3.connect(path)
        if not table:
            tables = pd.read_sql_query(
                "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name", con)
            names = tables["name"].tolist()
            if not names:
                raise ValueError("SQLite database contains no tables")
            table = names[0]
        quoted = table.replace('"', '""')
        df = pd.read_sql_query(f'SELECT * FROM "{quoted}"', con)
        con.close()
        return df
    if low.endswith(".tsv"):
        return pd.read_csv(path, sep="\t")
    if low.endswith(".csv"):
        return pd.read_csv(path)
    if low.endswith((".xlsx", ".xls")):
        return pd.read_excel(path, sheet_name=sheet)
    raise ValueError(f"unsupported input type: {path}")


def to_number(x: Any) -> bool:
    if isinstance(x, (int, float, np.integer, np.floating)):
        return True
    return False


def audit(df: pd.DataFrame) -> Dict[str, Any]:
    report: Dict[str, Any] = {
        "n_rows": int(df.shape[0]),
        "n_columns": int(df.shape[1]),
        "columns": {},
    }
    # Missing by token
    total_missing = 0
    for col in df.columns:
        series = df[col]
        info: Dict[str, Any] = {"dtype": str(series.dtype)}
        is_num = pd.api.types.is_numeric_dtype(series)
        # missing tokens (string-like cells that mean "absent")
        token_counts: Dict[str, int] = {}
        nan_count = int(series.isna().sum())
        if nan_count:
            token_counts["<NaN/empty>"] = nan_count
        if series.dtype == object:
            for v in series.dropna().astype(str):
                key = v.strip().lower()
                if key in MISSING_TOKENS or v.strip() in MISSING_TOKENS:
                    token_counts[v.strip()] = token_counts.get(v.strip(), 0) + 1
        info["missing"] = {"total": int(sum(token_counts.values())),
                           "tokens": token_counts}
        total_missing += int(sum(token_counts.values()))
        # zeros
        if is_num:
            info["zero_count"] = int((series == 0).sum())
        else:
            info["zero_count"] = None
        # cardinality
        info["unique_count"] = int(series.nunique(dropna=True))
        # outliers (numeric, IQR)
        if is_num:
            num = pd.to_numeric(series, errors="coerce").dropna()
            if len(num) >= 4:
                q1 = float(num.quantile(0.25))
                q3 = float(num.quantile(0.75))
                iqr = q3 - q1
                lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
                mask = (num < lo) | (num > hi)
                info["iqr_outliers"] = {"low": lo, "high": hi,
                                        "count": int(mask.sum()),
                                        "values": [float(v) for v in num[mask].tolist()[:20]]}
        report["columns"][str(col)] = info
    # duplicate rows
    report["duplicate_rows"] = int(df.duplicated().sum())
    report["total_missing_cells"] = total_missing
    return report


def write_changelog(df: pd.DataFrame, removed_mask: pd.Series, path: str) -> None:
    """Record removed rows, their original values, and the authorized rule."""
    rows: List[Dict[str, str]] = []
    for idx in df.index[removed_mask]:
        original = {str(k): ("" if pd.isna(v) else str(v)) for k, v in df.loc[idx].items()}
        rows.append({"row": str(idx), "column": "(all columns)",
                     "before": json.dumps(original, ensure_ascii=False), "after": "removed",
                     "rule": "drop_duplicates(keep='first')",
                     "reason": "explicit --deduplicate; authorization must be recorded in audit.json"})
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["row", "column", "before", "after", "rule", "reason"])
        w.writeheader()
        w.writerows(rows)


def main(argv: List[str]) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", required=True)
    p.add_argument("--table", default=None)
    p.add_argument("--sheet", default=None)
    p.add_argument("--out", required=True, help="JSON audit report")
    p.add_argument("--cleaned", default=None, help="optional cleaned CSV output")
    p.add_argument("--changelog", default=None, help="optional change-log CSV output")
    p.add_argument("--deduplicate", action="store_true",
                   help="remove exact duplicate rows only when explicitly authorized")
    args = p.parse_args(argv)

    df = load_table(args.input, args.table, args.sheet)
    report = audit(df)
    report["source"] = args.input
    report["table"] = args.table
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)

    if args.cleaned:
        # Identical rows are independent samples unless an explicit rule says otherwise.
        dup_mask = df.duplicated(keep="first") if args.deduplicate else pd.Series(False, index=df.index)
        cleaned = df.loc[~dup_mask]
        cleaned.to_csv(args.cleaned, index=False)
        report["duplicate_policy"] = "explicit_drop" if args.deduplicate else "retain"
        report["removed_rows"] = int(dup_mask.sum())
        report["removed_row_index"] = [str(i) for i in df.index[dup_mask].tolist()]
        if args.changelog:
            write_changelog(df, dup_mask, args.changelog)
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)

    print(json.dumps({"n_rows": report["n_rows"], "n_columns": report["n_columns"],
                      "duplicate_rows": report["duplicate_rows"],
                      "total_missing_cells": report["total_missing_cells"],
                      "wrote": args.out}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
