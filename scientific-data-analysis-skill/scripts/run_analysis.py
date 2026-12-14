#!/usr/bin/env python3
"""
run_analysis.py -- reproducible multi-step scientific data analysis pipeline.

Purpose
-------
Turn a raw tabular input (CSV or a SQLite table) into a verifiable analysis:
provenance -> field alignment -> cleaning/anomaly report -> descriptive
statistics -> assumption-checked inferential statistics -> figures -> a
Markdown report whose numbers are written from the computed results, plus a
machine-readable summary JSON.

Design constraints
------------------
* Only depends on numpy, pandas, scipy, matplotlib, seaborn (no sklearn).
* Deterministic: fixed random seed, stable column ordering.
* Honest: cleaning never silently mutates data. Every transformation is
  recorded in the change log with the rule used and its row/column impact.
  Default policies are REPORT-ONLY (do not drop rows or impute values).
* Graceful: each stage is wrapped; failures are recorded in the change log
  and reported in the summary instead of aborting the whole run.

Usage
-----
    python3 run_analysis.py --config config.json

config.json (all keys optional except input.path):
{
  "input": {
    "path": "/path/to/data.csv",       # or *.db / *.sqlite
    "type": "auto",                    # "auto" | "csv" | "sqlite"
    "table": null,                     # SQLite table name; null = auto-pick
    "sep": null,                       # CSV separator; null = auto-detect
    "encoding": "utf-8",
    "header": 0
  },
  "task": {
    "type": "auto",                    # "auto" | "regression" | "classification" | "describe"
    "target": null,                    # target column name; null = auto-detect
    "id_columns": [],                  # columns to exclude from analysis (e.g. sample id)
    "queries": [                       # optional, SQLite only; executed read-only
      {"name": "named_query", "purpose": "case requirement",
       "sql": "SELECT ..."}
    ]
  },
  "cleaning": {
    "drop_duplicates": false,          # only exact duplicate rows; false = report only
    "missing_policy": "report",        # "report" (keep rows) | "drop_rows"
    "outlier_method": "iqr",           # "iqr" (1.5*IQR) | "zscore" (|z|>3)
    "outlier_threshold": 1.5,
    "outlier_policy": "report"         # "report" (keep values) | "drop_rows" | "winsorize"
  },
  "output_dir": "/path/to/outputs"
}
"""

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import sys
import traceback
from pathlib import Path
from urllib.parse import quote

import numpy as np
import pandas as pd
from scipy import stats

# ----------------------------------------------------------------------------
# Small helpers
# ----------------------------------------------------------------------------

def _num(x):
    """Format a float for JSON/report without exploding precision."""
    if x is None:
        return None
    if isinstance(x, (int, np.integer)):
        return int(x)
    if isinstance(x, (float, np.floating)):
        if math.isnan(x) or math.isinf(x):
            return None
        return float(x)
    return x


def _fmt(x, nd=4):
    """Human-readable number formatting."""
    if x is None:
        return "n/a"
    if isinstance(x, (int, np.integer)):
        return str(int(x))
    if isinstance(x, (float, np.floating)):
        if abs(x) >= 1e5 or (abs(x) < 1e-4 and x != 0):
            return f"{x:.3e}"
        return f"{x:.{nd}f}"
    return str(x)


def _safe(fn, ctx, log):
    """Run fn(); on exception record into log and return None."""
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001 - record and continue by design
        log.append({
            "stage": ctx,
            "status": "failed",
            "error": f"{type(exc).__name__}: {exc}",
            "trace": traceback.format_exc(limit=4),
        })
        return None


# ----------------------------------------------------------------------------
# Input loading
# ----------------------------------------------------------------------------

def detect_type(path):
    low = (path or "").lower()
    if low.endswith((".db", ".sqlite", ".sqlite3")):
        return "sqlite"
    return "csv"


def _open_sqlite_ro(path):
    """Open an existing database read-only; never create or mutate it."""
    import sqlite3
    uri = "file:" + quote(str(Path(path).resolve()), safe="/") + "?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    con.execute("PRAGMA query_only = ON")
    return con


def _quote_identifier(name):
    return '"' + str(name).replace('"', '""') + '"'


def _looks_like_dictionary(name):
    """Heuristic: does this SQLite table name suggest a data dictionary?"""
    low = str(name).lower().replace("_", "").replace("-", "").replace(" ", "")
    return any(k in low for k in ("dict", "schema", "meta", "field", "codebook",
                                  "variable", "columndesc", "description"))


def _parse_field_dictionary(ddf):
    """Best-effort parse of a data dictionary table into {field: {...}}."""
    cols = [str(c).strip() for c in ddf.columns]
    field_col = next((c for c in cols if c.lower() in
                      ("field", "column", "variable", "name", "fieldname",
                       "column_name", "colname")), None)
    if field_col is None:
        # Assume first column holds the field name.
        field_col = cols[0]
    desc_col = next((c for c in cols if c.lower() in
                     ("description", "desc", "meaning", "definition", "label")), None)
    unit_col = next((c for c in cols if c.lower() in ("unit", "units", "unit_")), None)
    type_col = next((c for c in cols if c.lower() in ("type", "dtype", "data_type")), None)
    out = {}
    for _, row in ddf.iterrows():
        fname = str(row[field_col]).strip()
        if not fname or fname.lower() in ("field", "column", "variable", "name"):
            continue
        entry = {}
        if desc_col and pd.notna(row[desc_col]):
            entry["description"] = str(row[desc_col]).strip()
        if unit_col and pd.notna(row[unit_col]):
            entry["unit"] = str(row[unit_col]).strip()
        if type_col and pd.notna(row[type_col]):
            entry["type"] = str(row[type_col]).strip()
        out[fname] = entry
    return out or None


def read_table(cfg, log):
    """Load a CSV or SQLite table into a DataFrame plus a provenance record.

    Returns (df, src, field_dict) where field_dict is an optional data
    dictionary parsed from a companion table (SQLite only), else None.
    """
    path = cfg["input"]["path"]
    itype = cfg["input"].get("type") or "auto"
    if itype == "auto":
        itype = detect_type(path)

    sha = None
    try:
        with open(path, "rb") as fh:
            sha = hashlib.sha256(fh.read()).hexdigest()
    except Exception:  # noqa: BLE001
        sha = None

    field_dict = None
    if itype == "sqlite":
        con = _open_sqlite_ro(path)
        cur = con.cursor()
        tables = [r[0] for r in cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()]
        if not tables:
            raise ValueError("SQLite file contains no user tables")
        counts = {}
        for t in tables:
            try:
                counts[t] = int(cur.execute(
                    f"SELECT COUNT(*) FROM {_quote_identifier(t)}").fetchone()[0])
            except Exception:  # noqa: BLE001
                counts[t] = None
        table = cfg["input"].get("table")
        if table is not None and table not in tables:
            matches = [t for t in tables if t.lower() == str(table).lower()]
            if matches:
                table = matches[0]
            else:
                raise ValueError(f"configured table not found: {table}; tables={tables}")
        dict_like = [t for t in tables if _looks_like_dictionary(t)]
        if table is None:
            candidates = [t for t in tables if t not in dict_like] or tables
            table = max(candidates, key=lambda t: counts.get(t) or 0)
        if table is None:
            raise ValueError("SQLite file contains no usable table")
        dict_table = next((t for t in tables
                           if t != table and _looks_like_dictionary(t)), None)
        df = pd.read_sql_query(f"SELECT * FROM {_quote_identifier(table)}", con)
        if dict_table:
            try:
                ddf = pd.read_sql_query(
                    f"SELECT * FROM {_quote_identifier(dict_table)}", con)
                field_dict = _parse_field_dictionary(ddf)
            except Exception as exc:  # noqa: BLE001
                log.append({"stage": "import", "status": "noted",
                            "message": f"dictionary table '{dict_table}' unreadable: {exc}"})
        con.close()
        src = {"type": "sqlite", "path": path, "table": table,
               "available_tables": tables, "table_row_counts": counts,
               "dictionary_table": dict_table, "sha256": sha}
    else:
        sep = cfg["input"].get("sep")
        header = cfg["input"].get("header", 0)
        configured = cfg["input"].get("encoding", "utf-8")
        encodings = list(dict.fromkeys([configured, "utf-8-sig", "utf-8",
                                        "gb18030", "latin-1"]))
        last_error = None
        for encoding in encodings:
            try:
                if sep is None:
                    # pandas' Python engine sniffs comma/tab/semicolon/pipe.
                    df = pd.read_csv(path, sep=None, engine="python",
                                     header=header, encoding=encoding)
                else:
                    df = pd.read_csv(path, sep=sep, header=header,
                                     encoding=encoding)
                src = {"type": "csv", "path": path, "sha256": sha,
                       "encoding": encoding, "separator": sep or "auto-detected"}
                break
            except UnicodeDecodeError as exc:
                last_error = exc
        else:
            raise ValueError(f"could not decode input with {encodings}: {last_error}")

    src["original_shape"] = {"rows": int(len(df)), "columns": int(df.shape[1])}
    import_changes = []
    # Record, rather than silently hide, empty columns.
    empty_cols = [c for c in df.columns if df[c].isna().all()]
    if empty_cols:
        import_changes.append({"step": "empty_columns", "rule":
                               "retain all-null columns and report them",
                               "impact": {"columns_retained": empty_cols}})

    # Strip column-name whitespace only where this cannot create collisions.
    original_cols = [str(c) for c in df.columns]
    stripped_cols = [c.strip() for c in original_cols]
    if len(set(stripped_cols)) == len(stripped_cols):
        renamed = {o: s for o, s in zip(original_cols, stripped_cols) if o != s}
        if renamed:
            df = df.rename(columns=renamed)
            import_changes.append({"step": "field_names", "rule":
                                   "strip leading/trailing whitespace",
                                   "impact": renamed})
    else:
        import_changes.append({"step": "field_names", "rule":
                               "preserve original names to avoid collisions",
                               "impact": {"original_columns": original_cols}})

    # Align numeric strings to numeric dtype without silently losing cells.
    for c in list(df.columns):
        s = df[c]
        if pd.api.types.is_numeric_dtype(s) or s.dropna().empty:
            continue
        converted = pd.to_numeric(s, errors="coerce")
        n_nonnull = int(s.notna().sum())
        n_converted = int(converted.notna().sum())
        if n_nonnull >= 3 and n_converted >= 3 and n_converted / n_nonnull >= 0.9:
            n_lost = int((s.notna() & converted.isna()).sum())
            df[c] = converted
            import_changes.append({"step": "type_alignment", "rule":
                                   f"convert '{c}' to numeric (>=90% parseable)",
                                   "impact": {"nonnull_before": n_nonnull,
                                              "nonnull_after": n_converted,
                                              "unparseable_cells": n_lost}})
    src["import_changes"] = import_changes
    return df, src, field_dict


def run_sql_queries(cfg, out_dir, log):
    """Execute explicit task queries read-only and retain SQL, rows and failures."""
    queries = cfg.get("task", {}).get("queries", [])
    if not queries:
        return []
    query_dir = os.path.join(out_dir, "queries")
    os.makedirs(query_dir, exist_ok=True)
    records = []
    used_names = set()
    try:
        con = _open_sqlite_ro(cfg["input"]["path"])
    except Exception as exc:  # noqa: BLE001 - every requested query depends on it
        log.append({"stage": "sql_connection", "status": "failed",
                    "error": f"{type(exc).__name__}: {exc}"})
        return [{"name": str(q.get("name", f"query_{i}")), "status": "failed",
                 "sql": q.get("sql"), "error": str(exc)}
                for i, q in enumerate(queries, 1)]
    try:
        for i, query in enumerate(queries, 1):
            raw_name = str(query.get("name") or f"query_{i}")
            stem = "".join(c if c.isalnum() or c in "_-" else "_" for c in raw_name)[:64]
            stem = stem.strip("_") or f"query_{i}"
            base, suffix = stem, 2
            while stem in used_names:
                stem, suffix = f"{base}_{suffix}", suffix + 1
            used_names.add(stem)
            sql = query.get("sql")
            sql_rel = f"queries/{stem}.sql"
            sql_abs = os.path.join(out_dir, sql_rel)
            record = {"name": raw_name, "purpose": query.get("purpose"),
                      "sql": sql, "sql_file": sql_rel}
            with open(sql_abs, "w", encoding="utf-8") as fh:
                fh.write(str(sql or "") + "\n")
            try:
                if not isinstance(sql, str) or not sql.strip():
                    raise ValueError("query.sql must be a non-empty string")
                # Query-only SQLite also blocks writes hidden inside a WITH clause.
                if not re.match(r"^\s*(?:--[^\n]*\n\s*|/\*.*?\*/\s*)*"
                                r"(?:SELECT|WITH|EXPLAIN)\b", sql, re.I | re.S):
                    raise ValueError("only SELECT/WITH/EXPLAIN queries are allowed")
                frame = pd.read_sql_query(sql, con)
                result_rel = f"queries/{stem}.csv"
                frame.to_csv(os.path.join(out_dir, result_rel), index=False)
                record.update({"status": "ok", "rows": int(len(frame)),
                               "columns": [str(c) for c in frame.columns],
                               "result": result_rel,
                               "sql_sha256": hashlib.sha256(sql.encode("utf-8")).hexdigest()})
            except Exception as exc:  # noqa: BLE001 - one query must not hide others
                record.update({"status": "failed", "error": str(exc)})
                log.append({"stage": f"sql:{raw_name}", "status": "failed",
                            "error": str(exc)})
            records.append(record)
    finally:
        con.close()
    return records


def infer_dtypes(df):
    """Classify columns into numeric / categorical / other."""
    numeric, categorical, other = [], [], []
    for c in df.columns:
        s = df[c]
        if pd.api.types.is_numeric_dtype(s):
            numeric.append(c)
        elif pd.api.types.is_datetime64_any_dtype(s):
            other.append(c)
        else:
            nunique = s.nunique(dropna=True)
            # Few distinct values -> categorical; high-cardinality text -> other
            # (kept for the field report but not analysed as a grouping/feature).
            if nunique <= max(2, int(0.2 * len(s))):
                categorical.append(c)
            else:
                other.append(c)
    return numeric, categorical, other


# ----------------------------------------------------------------------------
# Cleaning / anomaly reporting
# ----------------------------------------------------------------------------

def cleaning_report(df, cfg, log, exclude_cols=None):
    """Report missing values, duplicates and outliers; apply configured policy.

    `exclude_cols`: columns to skip in the OUTLIER check (id columns, and the
    target when it is a categorical/numeric code rather than a measured value).
    """
    rules = cfg.get("cleaning", {})
    exclude_cols = set(exclude_cols or [])
    n0 = len(df)
    change_log = []

    # Missing values -------------------------------------------------------
    missing = df.isna().sum()
    missing = missing[missing > 0]
    missing_report = {c: int(v) for c, v in missing.items()}
    if missing_report:
        change_log.append({"step": "missing", "rule": "count NA/null per column",
                           "impact": missing_report})
    if rules.get("missing_policy") == "drop_rows":
        before = len(df)
        df = df.dropna().reset_index(drop=True)
        change_log.append({"step": "missing", "rule": "drop_rows (dropna)",
                           "rows_before": before, "rows_after": len(df),
                           "rows_removed": before - len(df)})

    # Duplicates -----------------------------------------------------------
    dup_mask = df.duplicated(keep=False)
    n_dup_rows = int(dup_mask.sum())
    n_dup_groups = int(df[dup_mask].drop_duplicates().shape[0])
    n_excess = int(df.duplicated(keep="first").sum())
    dup_report = {"duplicate_rows": n_dup_rows,
                  "duplicate_groups": n_dup_groups,
                  "excess_duplicate_rows": n_excess}
    change_log.append({"step": "duplicates", "rule":
                       "exact duplicate rows; groups=distinct duplicated patterns",
                       "impact": dup_report})
    if rules.get("drop_duplicates"):
        before = len(df)
        df = df.drop_duplicates().reset_index(drop=True)
        change_log.append({"step": "duplicates", "rule": "drop_duplicates",
                           "rows_before": before, "rows_after": len(df),
                           "rows_removed": before - len(df)})

    # Outliers: reporting and any requested transformation share one mask.
    outlier_report, outlier_masks, outlier_bounds = {}, {}, {}
    method = rules.get("outlier_method", "iqr")
    thresh = float(rules.get("outlier_threshold", 1.5))
    policy = rules.get("outlier_policy", "report")
    if method not in ("iqr", "zscore"):
        raise ValueError(f"unsupported outlier_method: {method}")
    if policy not in ("report", "drop_rows", "winsorize"):
        raise ValueError(f"unsupported outlier_policy: {policy}")
    numeric_cols = [c for c in infer_dtypes(df)[0] if c not in exclude_cols]
    for c in numeric_cols:
        s = df[c].dropna()
        if len(s) == 0:
            continue
        if method == "zscore":
            sd = float(s.std(ddof=0))
            if sd <= 0:
                continue
            z = np.abs((s - s.mean()) / sd)
            mask = z > thresh
            lo, hi = float(s.mean() - thresh * sd), float(s.mean() + thresh * sd)
            rule = f"|z| > {thresh}"
        else:
            q1, q3 = s.quantile(0.25), s.quantile(0.75)
            iqr = q3 - q1
            lo, hi = q1 - thresh * iqr, q3 + thresh * iqr
            mask = (s < lo) | (s > hi)
            rule = f"outside [{_fmt(lo)}, {_fmt(hi)}] ({thresh}*IQR)"
        mask = mask.reindex(df.index, fill_value=False)
        outlier_masks[c] = mask
        outlier_bounds[c] = (float(lo), float(hi))
        n_out = int(mask.sum())
        if n_out > 0:
            outlier_report[c] = {
                "count": n_out, "rule": rule,
                "min_outlier": _num(df.loc[mask, c].min()),
                "max_outlier": _num(df.loc[mask, c].max()),
            }
    if outlier_report:
        change_log.append({"step": "outliers", "rule":
                           f"{method} threshold {thresh}", "impact": outlier_report})

    if policy == "drop_rows":
        drop = pd.Series(False, index=df.index)
        for mask in outlier_masks.values():
            drop |= mask
        before = len(df)
        df = df[~drop].reset_index(drop=True)
        change_log.append({"step": "outliers", "rule": f"drop_rows using {method}",
                           "rows_before": before, "rows_after": len(df),
                           "rows_removed": before - len(df)})
    elif policy == "winsorize":
        before = len(df)
        changed = 0
        for c, (lo, hi) in outlier_bounds.items():
            changed += int(outlier_masks[c].sum())
            df[c] = df[c].clip(lower=lo, upper=hi)
        change_log.append({"step": "outliers", "rule":
                           f"winsorize to {method} bounds", "rows_before": before,
                           "rows_after": len(df), "cells_changed": changed})

    change_log.append({"step": "cleaning_summary",
                       "rows_before": n0, "rows_after": len(df),
                       "rows_removed": n0 - len(df)})
    return df, {"missing": missing_report, "duplicates": dup_report,
                "outliers": outlier_report}, change_log


# ----------------------------------------------------------------------------
# Descriptive statistics
# ----------------------------------------------------------------------------

def describe_numeric(df, cols):
    out = []
    for c in cols:
        s = df[c].dropna()
        if len(s) == 0:
            continue
        out.append({
            "column": c,
            "count": int(len(s)),
            "missing": int(df[c].isna().sum()),
            "mean": _num(s.mean()),
            "std": _num(s.std(ddof=1)),
            "min": _num(s.min()),
            "q1": _num(s.quantile(0.25)),
            "median": _num(s.median()),
            "q3": _num(s.quantile(0.75)),
            "max": _num(s.max()),
            "skewness": _num(float(stats.skew(s))),
            "kurtosis": _num(float(stats.kurtosis(s))),
        })
    return out


def describe_categorical(df, cols):
    out = []
    for c in cols:
        vc = df[c].value_counts(dropna=False)
        out.append({
            "column": c,
            "count": int(len(df[c])),
            "missing": int(df[c].isna().sum()),
            "unique": int(df[c].nunique(dropna=True)),
            "frequencies": {str(k): int(v) for k, v in vc.items()},
        })
    return out


# ----------------------------------------------------------------------------
# Statistical analysis
# ----------------------------------------------------------------------------

def group_comparison(df, target, numeric_cols, log):
    """Assumption-checked group tests with aligned group names and data."""
    groups = sorted(df[target].dropna().unique().tolist())
    results = {"target": target, "groups": [str(g) for g in groups],
               "per_feature": []}
    for c in numeric_cols:
        pairs = [(g, df.loc[df[target] == g, c].dropna()) for g in groups]
        pairs = [(g, gd) for g, gd in pairs if len(gd) > 0]
        group_labels = [g for g, _ in pairs]
        gdata = [gd for _, gd in pairs]
        if len(gdata) < 2:
            continue
        rec = {"feature": c}
        if len(group_labels) != len(groups):
            rec["skipped_empty_groups"] = [str(g) for g in groups
                                           if g not in group_labels]

        norm = {}
        for g, gd in pairs:
            if len(gd) >= 3 and gd.nunique() > 1:
                W, p = stats.shapiro(gd)
                norm[str(g)] = {"W": _num(W), "p": _num(p),
                                "normal(p>0.05)": bool(p > 0.05)}
            elif len(gd) >= 3:
                norm[str(g)] = {"note": "constant group, normality not testable"}
            else:
                norm[str(g)] = {"note": "n<3, normality not tested"}
        rec["normality_shapiro"] = norm
        if all(len(gd) > 1 and gd.nunique() > 1 for gd in gdata):
            lev = stats.levene(*gdata)
            rec["levene"] = {"W": _num(lev.statistic), "p": _num(lev.pvalue),
                             "equal_var(p>0.05)": bool(lev.pvalue > 0.05)}
        elif all(len(gd) > 1 for gd in gdata):
            rec["levene"] = {"note": "zero within-group variance; Levene not testable"}
        all_normal = all(norm.get(str(g), {}).get("normal(p>0.05)", False)
                         for g in group_labels)
        equal_var = rec.get("levene", {}).get("equal_var(p>0.05)", False)
        if len(gdata) == 2:
            if all_normal:
                tt = stats.ttest_ind(gdata[0], gdata[1], equal_var=equal_var)
                rec["test"] = {"name": "Student t-test" if equal_var else "Welch t-test",
                               "statistic": _num(tt.statistic),
                               "p": _num(tt.pvalue), "dof": _num(tt.df)}
            else:
                mw = stats.mannwhitneyu(gdata[0], gdata[1], alternative="two-sided")
                rec["test"] = {"name": "Mann-Whitney U", "statistic": _num(mw.statistic),
                               "p": _num(mw.pvalue), "dof": None}
        elif all_normal and equal_var:
            f = stats.f_oneway(*gdata)
            rec["test"] = {"name": "one-way ANOVA", "statistic": _num(f.statistic),
                           "p": _num(f.pvalue), "dof": [len(gdata) - 1,
                                                           int(sum(len(g) for g in gdata)) - len(gdata)]}
        else:
            kw = stats.kruskal(*gdata)
            rec["test"] = {"name": "Kruskal-Wallis H", "statistic": _num(kw.statistic),
                           "p": _num(kw.pvalue), "dof": len(gdata) - 1}

        n_total = int(sum(len(gd) for gd in gdata))
        if len(gdata) == 2:
            m0, m1 = float(gdata[0].mean()), float(gdata[1].mean())
            n0, n1 = len(gdata[0]), len(gdata[1])
            s0 = float(gdata[0].std(ddof=1)) if n0 > 1 else float("nan")
            s1 = float(gdata[1].std(ddof=1)) if n1 > 1 else float("nan")
            sp = math.sqrt(((n0 - 1) * s0 ** 2 + (n1 - 1) * s1 ** 2) / (n0 + n1 - 2))
            rec["effect_size"] = {"name": "Cohen's d (pooled SD)",
                                  "value": _num((m0 - m1) / sp) if sp > 0 else None,
                                  "note": "direction is mean(group0)-mean(group1)"}
        elif rec["test"]["name"] == "one-way ANOVA":
            gm = float(np.mean([v for gd in gdata for v in gd]))
            ss_between = sum(len(gd) * (float(gd.mean()) - gm) ** 2 for gd in gdata)
            ss_total = sum(float((v - gm) ** 2) for gd in gdata for v in gd)
            rec["effect_size"] = {"name": "eta-squared (ANOVA)",
                                  "value": _num(ss_between / ss_total) if ss_total > 0 else None}
        elif rec["test"]["name"] == "Kruskal-Wallis H":
            rec["effect_size"] = {"name": "rank epsilon-squared",
                                  "value": _num(rec["test"]["statistic"] / (n_total - 1))}

        rec["posthoc"] = None
        if len(gdata) >= 3 and rec["test"].get("p") is not None and rec["test"]["p"] < 0.05:
            k = len(gdata)
            n_comp = k * (k - 1) // 2
            alpha_adj = 0.05 / n_comp
            parametric = rec["test"]["name"] == "one-way ANOVA"
            posthoc_pairs = []
            for i in range(k):
                for j in range(i + 1, k):
                    a, b = gdata[i], gdata[j]
                    if parametric:
                        test = stats.ttest_ind(a, b, equal_var=False)
                        method_name = "Welch t-test"
                    else:
                        test = stats.mannwhitneyu(a, b, alternative="two-sided")
                        method_name = "Mann-Whitney U"
                    p_raw = float(test.pvalue)
                    p_adj = min(1.0, n_comp * p_raw)
                    posthoc_pairs.append({
                        "method": method_name, "statistic": _num(test.statistic),
                        "p": _num(p_raw), "p_bonferroni": _num(p_adj),
                        "groups": [str(group_labels[i]), str(group_labels[j])],
                        "alpha_bonferroni": _num(alpha_adj),
                        "significant_after_bonferroni": bool(p_adj < 0.05),
                    })
            rec["posthoc"] = {"correction": "Bonferroni", "n_comparisons": n_comp,
                              "alpha_adjusted": _num(alpha_adj), "pairs": posthoc_pairs}

        group_means, group_ci = {}, {}
        for g, gd in pairs:
            n_g = len(gd)
            m = float(gd.mean())
            group_means[str(g)] = _num(m)
            if n_g > 1:
                tcrit = stats.t.ppf(0.975, n_g - 1)
                hw = tcrit * float(gd.std(ddof=1)) / math.sqrt(n_g)
                group_ci[str(g)] = {"low": _num(m - hw), "high": _num(m + hw),
                                    "ci_level": 0.95}
            else:
                group_ci[str(g)] = {"note": "n=1, CI not estimated"}
        rec["group_means"] = group_means
        rec["group_mean_95ci"] = group_ci
        rec["group_counts"] = {str(g): int(len(gd)) for g, gd in pairs}
        results["per_feature"].append(rec)
    return results


def regression(df, target, features, log):
    """OLS multiple regression on the original scale with full inference."""
    X = df[features].apply(pd.to_numeric, errors="coerce")
    y = pd.to_numeric(df[target], errors="coerce")
    mask = X.notna().all(axis=1) & y.notna()
    Xm = X[mask].values.astype(float)
    ym = y[mask].values.astype(float)
    n, k = Xm.shape
    out = {"target": target, "n": int(n), "features": features}
    if n <= k + 1:
        out["status"] = "insufficient data for OLS"
        return out

    D = np.column_stack([np.ones(n), Xm])          # design matrix [1, X]
    beta, _, rank, _ = np.linalg.lstsq(D, ym, rcond=None)
    if rank < D.shape[1]:
        raise ValueError(f"rank-deficient regression design: rank {rank} < {D.shape[1]}")
    yhat = D @ beta
    resid = ym - yhat
    ss_res = float(resid @ resid)
    ss_tot = float(((ym - ym.mean()) ** 2).sum())
    r2 = 1 - ss_res / ss_tot if ss_tot > 0 else float("nan")
    dof = n - k - 1
    r2_adj = 1 - (1 - r2) * (n - 1) / dof if dof > 0 else float("nan")
    sigma2 = ss_res / dof if dof > 0 else float("nan")
    # Covariance of coefficients under the classical OLS assumptions.
    cov = np.linalg.pinv(D.T @ D) * sigma2
    se = np.sqrt(np.diag(cov))
    se[se <= 0] = np.nan
    t_stat = beta / se
    p_vals = 2 * stats.t.sf(np.abs(t_stat), dof)
    # Condition number of the (centered) feature matrix for collinearity.
    Xc = Xm - Xm.mean(axis=0)
    cond = float(np.linalg.cond(Xc)) if k > 1 else None

    tcrit = stats.t.ppf(0.975, dof) if dof > 0 else float("nan")
    coefs = [{
        "term": "intercept", "coef": _num(beta[0]), "se": _num(se[0]),
        "t": _num(t_stat[0]), "p": _num(p_vals[0]),
        "ci95": {"low": _num(beta[0] - tcrit * se[0]),
                 "high": _num(beta[0] + tcrit * se[0])} if not math.isnan(se[0]) else None,
    }]
    for i, f in enumerate(features):
        coefs.append({
            "term": f, "coef": _num(beta[i + 1]), "se": _num(se[i + 1]),
            "t": _num(t_stat[i + 1]), "p": _num(p_vals[i + 1]),
            "ci95": {"low": _num(beta[i + 1] - tcrit * se[i + 1]),
                     "high": _num(beta[i + 1] + tcrit * se[i + 1])},
        })
    # Residual diagnostics (assumption checks for the linear model).
    resid_diag = {}
    if 3 <= len(resid) <= 5000:
        sw = stats.shapiro(resid)
        resid_diag["shapiro_residuals"] = {"W": _num(sw.statistic),
                                           "p": _num(sw.pvalue),
                                           "normal(p>0.05)": bool(sw.pvalue > 0.05)}
    hs = stats.spearmanr(np.abs(resid), yhat)
    resid_diag["heteroscedasticity_spearman"] = {
        "rho": _num(hs.statistic), "p": _num(hs.pvalue),
        "constant_variance(p>0.05)": bool(hs.pvalue > 0.05)}

    out.update({
        "r2": _num(r2), "r2_adj": _num(r2_adj),
        "residual_std": _num(math.sqrt(sigma2) if sigma2 >= 0 else None),
        "condition_number": _num(cond),
        "rank": int(rank),
        "coefficients": coefs,
        "n_used": int(n),
        "residual_diagnostics": resid_diag,
    })

    # Correlations with target, using pairwise complete observations.
    corr = {}
    for f in features:
        pair_mask = X[f].notna() & y.notna()
        n_pair = int(pair_mask.sum())
        if n_pair >= 3:
            xf, yf = X.loc[pair_mask, f], y[pair_mask]
            pr = stats.pearsonr(xf, yf)
            sr = stats.spearmanr(xf, yf)
            corr[f] = {"n": n_pair,
                       "pearson_r": _num(pr.statistic), "pearson_p": _num(pr.pvalue),
                       "spearman_rho": _num(sr.statistic), "spearman_p": _num(sr.pvalue)}
        else:
            corr[f] = {"n": n_pair, "note": "insufficient pairwise complete observations"}
    out["correlation_with_target"] = corr
    return out


# ----------------------------------------------------------------------------
# Visualizations
# ----------------------------------------------------------------------------

def make_figures(df, task_type, target, numeric_cols, out_dir, log):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import seaborn as sns
    fig_dir = os.path.join(out_dir, "figures")
    os.makedirs(fig_dir, exist_ok=True)
    sns.set_theme(style="whitegrid", context="notebook")
    figs = []

    # Histograms for numeric columns (grid).
    nc = numeric_cols
    if nc:
        ncol = min(3, len(nc))
        nrow = math.ceil(len(nc) / ncol)
        fig, axes = plt.subplots(nrow, ncol, figsize=(4 * ncol, 3 * nrow))
        axes = np.atleast_1d(axes).ravel()
        for i, c in enumerate(nc):
            ax = axes[i]
            ax.hist(df[c].dropna(), bins="auto", edgecolor="white")
            ax.set_title(c, fontsize=9)
        for j in range(len(nc), len(axes)):
            axes[j].axis("off")
        fig.tight_layout()
        p = os.path.join(fig_dir, "histograms.png")
        fig.savefig(p, dpi=110)
        plt.close(fig)
        figs.append({"file": "figures/histograms.png",
                     "description": "Histograms of numeric variables"})

    if task_type == "classification" and target in df.columns and nc:
        # Boxplots by group for up to 8 features.
        for c in nc[:8]:
            fig, ax = plt.subplots(figsize=(6, 4))
            sns.boxplot(data=df, x=target, y=c, ax=ax)
            sns.stripplot(data=df, x=target, y=c, ax=ax, size=2, alpha=0.35,
                          color="0.25")
            ax.set_title(f"{c} by {target}")
            fig.tight_layout()
            safe_name = "".join(ch if ch.isalnum() else "_" for ch in c)
            p = os.path.join(fig_dir, f"box_{safe_name}.png")
            fig.savefig(p, dpi=110)
            plt.close(fig)
            figs.append({"file": f"figures/box_{safe_name}.png",
                         "description": f"Box plot of {c} by {target}"})

    if task_type == "regression" and target in df.columns and nc:
        # Scatter of target vs each feature (up to 8).
        for c in nc[:8]:
            fig, ax = plt.subplots(figsize=(5, 4))
            x = pd.to_numeric(df[c], errors="coerce")
            y = pd.to_numeric(df[target], errors="coerce")
            ax.scatter(x, y, s=14, alpha=0.6)
            ax.set_xlabel(c)
            ax.set_ylabel(target)
            ax.set_title(f"{target} vs {c}")
            # OLS line
            m = x.notna() & y.notna()
            if m.sum() > 1:
                a, b = np.polyfit(x[m], y[m], 1)
                xs = np.linspace(x[m].min(), x[m].max(), 100)
                ax.plot(xs, a * xs + b, color="crimson", lw=1.5)
            fig.tight_layout()
            safe_name = "".join(ch if ch.isalnum() else "_" for ch in c)
            p = os.path.join(fig_dir, f"scatter_{safe_name}.png")
            fig.savefig(p, dpi=110)
            plt.close(fig)
            figs.append({"file": f"figures/scatter_{safe_name}.png",
                         "description": f"Scatter of {target} vs {c}"})

    # Correlation heatmap for numeric columns (max 12).
    if len(nc) >= 2:
        corr_df = df[nc].apply(pd.to_numeric, errors="coerce").corr()
        show = corr_df.iloc[:12, :12]
        fig, ax = plt.subplots(figsize=(max(6, min(12, len(show) * 0.9)),
                                        max(5, min(10, len(show) * 0.7))))
        sns.heatmap(show, annot=len(show) <= 10, fmt=".2f", cmap="RdBu_r",
                    center=0, square=True, ax=ax, cbar_kws={"shrink": 0.8})
        ax.set_title("Correlation matrix (numeric variables)")
        fig.tight_layout()
        p = os.path.join(fig_dir, "correlation_heatmap.png")
        fig.savefig(p, dpi=110)
        plt.close(fig)
        figs.append({"file": "figures/correlation_heatmap.png",
                     "description": "Correlation heatmap of numeric variables"})

    return figs


# ----------------------------------------------------------------------------
# Report rendering (numbers written from computed results)
# ----------------------------------------------------------------------------

def render_report(ctx, log, out_dir):
    lines = []
    A = lines.append
    A("# Data Analysis Report")
    A("")
    A("## 1. Provenance and inputs")
    src = ctx["source"]
    A(f"- Source: `{src.get('path')}` ({src.get('type')})")
    if src.get("table"):
        A(f"- Table: `{src['table']}` (available: {', '.join(src.get('available_tables', []))})")
    if src.get("sha256"):
        A(f"- Input SHA-256: `{src['sha256']}`")
    shape = ctx.get("shape", {})
    A(f"- Shape: {shape.get('rows', 'n/a')} rows x {shape.get('columns', 'n/a')} columns")
    A("")
    A("## 2. Field alignment")
    fd = ctx.get("field_dictionary", {})
    for c, dt in ctx["dtypes"].items():
        extra = fd.get(c, {})
        unit = extra.get("unit", "")
        desc = extra.get("description", "")
        parts = [f"`{c}`: {dt}"]
        if unit:
            parts.append(f"unit={unit}")
        if desc:
            parts.append(desc)
        A("- " + "; ".join(parts))
    A("")
    A("## 3. Cleaning and anomalies")
    cl = ctx["cleaning"]
    A(f"- Missing values: {json.dumps(cl['missing'], ensure_ascii=False)}")
    A(f"- Duplicate rows: {json.dumps(cl['duplicates'], ensure_ascii=False)}")
    A(f"- Outliers: {json.dumps(cl['outliers'], ensure_ascii=False)}")
    A("")
    A("### Change log (every transformation and its impact)")
    for entry in ctx["change_log"]:
        A(f"- {json.dumps(entry, ensure_ascii=False, default=str)}")
    A("")
    A("## 4. Descriptive statistics")
    A("")
    A("### Numeric variables")
    if ctx.get("describe", {}).get("numeric"):
        A("| variable | n | mean | std | min | median | max | skew |")
        A("|---|---|---|---|---|---|---|---|")
        for r in ctx["describe"]["numeric"]:
            A(f"| {r['column']} | {r['count']} | {_fmt(r['mean'])} | {_fmt(r['std'])} "
              f"| {_fmt(r['min'])} | {_fmt(r['median'])} | {_fmt(r['max'])} | {_fmt(r['skewness'])} |")
    else:
        A("_No numeric variables._")
    A("")
    A("### Categorical variables")
    if ctx.get("describe", {}).get("categorical"):
        for r in ctx["describe"]["categorical"]:
            A(f"- `{r['column']}`: {r['unique']} unique values; frequencies={r['frequencies']}")
    else:
        A("_No categorical variables._")
    A("")
    A("## 5. Inferential statistics")
    stat = ctx.get("statistics") or {}
    A(f"- Task type: **{ctx.get('task_type', 'failed')}**")
    if ctx["task_type"] == "classification":
        A(f"- Target: `{stat.get('target')}`; groups: {stat.get('groups')}")
        A("")
        for rec in stat.get("per_feature", []):
            t = rec.get("test", {})
            A(f"### {rec['feature']}")
            A(f"- Test: {t.get('name', 'n/a')} (statistic={_fmt(t.get('statistic'))}, "
              f"df={_fmt(t.get('dof'))}, p={_fmt(t.get('p'))})")
            if rec.get("effect_size"):
                es = rec["effect_size"]
                A(f"- Effect size: {es.get('name')} = {_fmt(es.get('value'))}")
            if rec.get("posthoc"):
                ph = rec["posthoc"]
                A(f"- Post-hoc ({ph['correction']}, adjusted α={_fmt(ph['alpha_adjusted'])}):")
                for p in ph.get("pairs", []):
                    A(f"  - {p['groups'][0]} vs {p['groups'][1]}: {p['method']} "
                      f"raw p={_fmt(p['p'])}, Bonferroni p={_fmt(p.get('p_bonferroni'))}"
                      f"{' *' if p.get('significant_after_bonferroni') else ''}")
            A(f"- Group means: {rec.get('group_means')}")
            A(f"- Group 95% CI: {rec.get('group_mean_95ci')}")
            A(f"- Normality (Shapiro): {rec.get('normality_shapiro')}")
            if "levene" in rec:
                A(f"- Levene: {rec['levene']}")
            A("")
    elif ctx["task_type"] == "regression":
        A(f"- Target: `{stat.get('target')}`; n={stat.get('n')}")
        A(f"- R²={_fmt(stat.get('r2'))}, adjusted R²={_fmt(stat.get('r2_adj'))}, "
          f"residual std={_fmt(stat.get('residual_std'))}, "
          f"condition number={_fmt(stat.get('condition_number'))}")
        if stat.get("residual_diagnostics"):
            A(f"- Residual diagnostics: {stat['residual_diagnostics']}")
        A("")
        A("### Coefficients")
        A("| term | coef | 95% CI | t | p |")
        A("|---|---|---|---|---|")
        for c in stat.get("coefficients", []):
            ci = c.get("ci95")
            ci_s = f"[{_fmt(ci['low'])}, {_fmt(ci['high'])}]" if ci else "n/a"
            A(f"| {c['term']} | {_fmt(c['coef'])} | {ci_s} | {_fmt(c['t'])} | {_fmt(c['p'])} |")
        A("")
        A("### Correlation with target")
        A("| feature | n | Pearson r | Pearson p | Spearman rho | Spearman p |")
        A("|---|---|---|---|---|---|")
        for f, v in stat.get("correlation_with_target", {}).items():
            A(f"| {f} | {v.get('n', 'n/a')} | {_fmt(v.get('pearson_r'))} | {_fmt(v.get('pearson_p'))} "
              f"| {_fmt(v.get('spearman_rho'))} | {_fmt(v.get('spearman_p'))} |")
        A("")
    A("## 6. Task-specific queries")
    if ctx.get("queries"):
        for query in ctx["queries"]:
            A(f"### {query.get('name')}")
            A(f"- Status: **{query.get('status')}**; SQL: `{query.get('sql_file')}`")
            if query.get("status") == "ok":
                A(f"- Rows: {query.get('rows')}; result: `{query.get('result')}`")
            else:
                A(f"- Failure: {query.get('error', 'unknown error')}")
            A(f"- Purpose: {query.get('purpose') or 'not stated'}")
            A("")
    else:
        A("_No task-specific queries configured._")
        A("")
    A("## 7. Figures")
    for f in ctx["figures"]:
        A(f"- ![{f['description']}]({f['file']})")
    A("")
    A("## 8. Failures and caveats")
    failures = [e for e in log if e.get("status") == "failed"]
    if failures:
        for e in failures:
            A(f"- **{e['stage']}**: {e['error']}")
    else:
        A("_No stage failures._")
    A("")
    A("_This report was generated by run_analysis.py; all numbers are written "
      "from the computed results in the same run. See analysis_summary.json for "
      "the machine-readable version._")

    os.makedirs(out_dir, exist_ok=True)
    report_path = os.path.join(out_dir, "report.md")
    with open(report_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return report_path


# ----------------------------------------------------------------------------
# Main
# ----------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    args = ap.parse_args()

    with open(args.config, encoding="utf-8") as fh:
        cfg = json.load(fh)

    out_dir = cfg.get("output_dir") or "./outputs"
    os.makedirs(out_dir, exist_ok=True)
    log = []
    result = {"status": "ok", "shape": {"rows": 0, "columns": 0}, "dtypes": {},
              "source": {}, "field_dictionary": {},
              "cleaning": {"missing": {}, "duplicates": {}, "outliers": {}},
              "change_log": [], "describe": {}, "statistics": {},
              "queries": [], "figures": [], "task_type": "unknown", "target": None}

    loaded = _safe(lambda: read_table(cfg, log), "import", log)
    if loaded is None:
        result["status"] = "failed"
        result["error"] = log[-1]["error"] if log else "import failed"
        result.setdefault("describe", {})
        result.setdefault("statistics", {})
        result.setdefault("figures", [])
        return finalize_result(out_dir, result, log)
    df, src, field_dict = loaded

    result["source"] = src
    result["queries"] = _safe(lambda: run_sql_queries(cfg, out_dir, log), "sql_queries", log) or []
    result["shape"] = {"rows": int(len(df)), "columns": int(df.shape[1])}
    numeric, categorical, other = infer_dtypes(df)
    result["dtypes"] = {c: str(df[c].dtype) for c in df.columns}
    # Field dictionary: use the parsed companion table if present, else infer
    # a minimal one from dtypes so every field has a documented entry.
    if field_dict:
        result["field_dictionary"] = field_dict
    else:
        result["field_dictionary"] = {c: {"type": str(df[c].dtype)}
                                      for c in df.columns}

    # Task type and target: use explicit case semantics; never silently rename
    # a configured target or substitute another variable.
    task = cfg.get("task", {})
    id_cols = [str(c).strip() for c in task.get("id_columns", [])]
    target = task.get("target")
    if target is not None:
        target = str(target).strip()
    if target is not None and target not in df.columns:
        colmap = {c.strip(): c for c in df.columns}
        if target in colmap:
            target = colmap[target]
        else:
            matches = [c for c in df.columns if c.lower() == target.lower()]
            if len(matches) == 1:
                target = matches[0]
            else:
                requested = task.get("target")
                result["status"] = "failed"
                result["target_resolution"] = {"note": "configured target not found",
                                                "requested": requested}
                log.append({"stage": "task_resolution", "status": "failed",
                            "error": f"configured target not found: {requested}"})
                result.setdefault("describe", {})
                result.setdefault("statistics", {})
                result.setdefault("figures", [])
                return finalize_result(out_dir, result, log)
    task_type = task.get("type") or "auto"
    if target is None:
        if len(categorical) == 1 and len(numeric) >= 2:
            target = categorical[0]
            task_type = "classification" if task_type == "auto" else task_type
            result["target_heuristic"] = {
                "note": "only categorical column selected; confirm against task",
                "target": target}
        else:
            task_type = "describe" if task_type == "auto" else task_type
            result["target_heuristic"] = {
                "note": "no target guessed from numeric columns; descriptive analysis only",
                "target": None}
    if task_type == "auto" and target is not None:
        if target in categorical:
            task_type = "classification"
        else:
            target_values = df[target].dropna()
            low_card_code = (pd.api.types.is_integer_dtype(target_values) and
                             target_values.nunique() <= 10 and
                             len(target_values) >= 5 * target_values.nunique())
            task_type = "classification" if low_card_code else "regression"
    if task_type not in ("auto", "describe", "classification", "regression"):
        raise ValueError(f"unsupported task.type: {task_type}")
    result["task_type"] = task_type
    result["target"] = target

    numeric_feats = [c for c in numeric if c != target and c not in id_cols]
    outlier_exclude = set(id_cols)
    if task_type == "classification" and target is not None:
        outlier_exclude.add(target)
    cleaned = _safe(lambda: cleaning_report(df, cfg, log, outlier_exclude),
                    "cleaning", log)
    if cleaned is None:
        result["status"] = "failed"
        result.setdefault("describe", {})
        result.setdefault("statistics", {})
        result.setdefault("figures", [])
        return finalize_result(out_dir, result, log)
    df, result["cleaning"], result["change_log"] = cleaned
    result["rows_after_cleaning"] = int(len(df))

    def save_cleaned():
        df.to_csv(os.path.join(out_dir, "cleaned_data.csv"), index=False)
        return "cleaned_data.csv"
    result["cleaned_data"] = _safe(save_cleaned, "save_cleaned", log)

    result["describe"] = _safe(lambda: {
        "numeric": describe_numeric(df, [c for c in numeric if c not in id_cols]),
        "categorical": describe_categorical(df, [c for c in categorical
                                                  if c not in id_cols]),
    }, "descriptive_statistics", log) or {}

    if task_type == "classification" and target in df.columns:
        result["statistics"] = _safe(
            lambda: group_comparison(df, target, numeric_feats, log), "statistics", log)
    elif task_type == "regression" and target in df.columns and numeric_feats:
        result["statistics"] = _safe(
            lambda: regression(df, target, numeric_feats, log), "statistics", log)
    else:
        result["statistics"] = {"note": "no inferential test configured/applicable"}
        if task_type in ("classification", "regression"):
            log.append({"stage": "statistics", "status": "failed",
                        "error": f"cannot run {task_type} without a usable target/features"})
    result["statistics"] = result["statistics"] or {"status": "failed"}
    if result["statistics"].get("status") == "insufficient data for OLS":
        log.append({"stage": "statistics", "status": "failed",
                    "error": "insufficient complete observations for OLS"})

    result["figures"] = _safe(
        lambda: make_figures(df, task_type, target, numeric_feats, out_dir, log),
        "figures", log) or []
    result["report"] = _safe(lambda: os.path.relpath(
        render_report(result, log, out_dir), out_dir), "report", log)
    return finalize_result(out_dir, result, log)


def _copy_analysis_script(out_dir):
    """Keep the exact executed code beside the evidence it produced."""
    script_dir = os.path.join(out_dir, "scripts")
    os.makedirs(script_dir, exist_ok=True)
    dest = os.path.join(script_dir, "run_analysis.py")
    if os.path.abspath(__file__) != os.path.abspath(dest):
        shutil.copy2(__file__, dest)
    return "scripts/run_analysis.py"


def finalize_result(out_dir, result, log):
    """Single exit path: consistent status, draft, summary and evidence paths."""
    result["script"] = _safe(lambda: _copy_analysis_script(out_dir), "copy_script", log)
    if not result.get("report"):
        result["report"] = _safe(lambda: os.path.relpath(
            render_report(result, log, out_dir), out_dir), "report", log)
    failures = [e for e in log if e.get("status") == "failed"]
    if result.get("status") != "failed":
        result["status"] = "partial" if failures else "ok"
    result["result_draft"] = _safe(
        lambda: write_result_draft(out_dir, result, log), "result_draft", log)
    # A failed draft writer must also downgrade the summary status.
    if any(e.get("status") == "failed" for e in log) and result.get("status") == "ok":
        result["status"] = "partial"
    result["log"] = log
    _write_summary(out_dir, result, log)
    summary = {"status": result.get("status"),
               "summary": os.path.join(out_dir, "analysis_summary.json"),
               "report": result.get("report"),
               "result_draft": result.get("result_draft")}
    print(json.dumps(summary, ensure_ascii=False))
    return 1 if result.get("status") == "failed" else 0


def _write_summary(out_dir, result, log):
    result["log"] = log
    with open(os.path.join(out_dir, "analysis_summary.json"), "w",
              encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2, default=str)


def write_result_draft(out_dir, result, log):
    """Write a result.json draft with the full verifiable envelope pre-filled.

    The agent copies this draft to /app/output/result.json, replaces the
    `case_id` placeholder with the real value, merges in every field required
    by the case's `output_contract`, and confirms `status`.
    """
    failures = [e for e in log if e.get("status") == "failed"]
    anomalies = []
    cl = result.get("cleaning", {})
    if cl.get("missing"):
        anomalies.append({"kind": "missing", "detail": cl["missing"]})
    if cl.get("duplicates", {}).get("duplicate_rows"):
        anomalies.append({"kind": "duplicates", "detail": cl["duplicates"]})
    if cl.get("outliers"):
        anomalies.append({"kind": "outliers", "detail": cl["outliers"]})
    for e in failures:
        anomalies.append({"kind": "failed_stage",
                          "detail": f"{e.get('stage')}: {e.get('error')}"})

    uncertainty = []
    if result.get("target_heuristic"):
        uncertainty.append({"kind": "assumption", "detail": result["target_heuristic"]})
    if result.get("target_resolution"):
        uncertainty.append({"kind": "assumption", "detail": result["target_resolution"]})

    status = "failed" if result.get("status") == "failed" else \
        ("partial" if failures else "ok")
    src = result.get("source", {})
    shape = result.get("shape") or src.get("original_shape") or {}
    shape_value = ([shape.get("rows"), shape.get("columns")]
                   if isinstance(shape, dict) else shape)
    change_records = list(src.get("import_changes", [])) + list(result.get("change_log", []))

    draft = {
        "case_id": "<FILL_FROM_CASE>",
        "status": status,
        "inputs": {
            "source": src.get("path"),
            "sha256": src.get("sha256"),
            "format": src.get("type"),
            "table": src.get("table"),
            "shape": shape_value,
        },
        "task": {"type": result.get("task_type"), "target": result.get("target")},
        "field_dictionary": result.get("field_dictionary", {}),
        "cleaning": cl,
        "results": {
            "describe": result.get("describe", {}),
            "statistics": result.get("statistics", {}),
            "queries": result.get("queries", []),
        },
        "evidence": {
            "script": result.get("script"),
            "analysis_summary": "analysis_summary.json",
            "report": result.get("report"),
            "cleaned_data": result.get("cleaned_data"),
            "figures": [f.get("file") for f in result.get("figures", [])],
            "queries": [q.get("result") for q in result.get("queries", [])
                        if q.get("status") == "ok"],
            "query_sql": [q.get("sql_file") for q in result.get("queries", [])],
        },
        "change_records": change_records,
        "uncertainty": uncertainty,
        "anomalies": anomalies,
    }
    path = os.path.join(out_dir, "result_draft.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(draft, fh, ensure_ascii=False, indent=2, default=str)
    return "result_draft.json"


if __name__ == "__main__":
    sys.exit(main())
