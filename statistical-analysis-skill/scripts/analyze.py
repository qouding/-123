#!/usr/bin/env python3
"""End-to-end statistical analysis driver (reference implementation).

Reads a case config (JSON) and the data it points to (CSV/TSV or SQLite), runs
the full pipeline (cleaning -> descriptive -> assumptions -> inference ->
effect sizes/CI -> figures -> interpretation), and writes result.json plus
artifacts under the output directory.

Usage:
    python analyze.py --config case.json --out /app/output
    python analyze.py --config case.json --out /app/output --seed 0

The config schema (fields the harness can provide from /input/case.json):

    {
      "case_id": "...",
      "data": "path.csv" | {"file": "...", "sep": ","} |
              {"db": "path.db", "table": "name"} | {"db": "path.db", "query": "SELECT ..."},
      "outcome": ["col1", "col2"],       # numeric columns to analyse
      "group": "species",                 # optional grouping column
      "design": "independent" | "paired", # default independent
      "task": "compare_groups" | "correlate" | "describe"
    }

If `outcome`/`group` are omitted, the driver stays descriptive unless the task
explicitly requests group comparison and a grouping column can be identified
unambiguously. Numeric-coded classes are not silently treated as continuous
outcomes, and exact duplicate rows are flagged but retained by default. This
script is a reference the agent should adapt to the actual case, not a fixed answer.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import shutil
import sqlite3
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import scipy
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

import stats_lib as SL


def load_data(cfg: dict) -> pd.DataFrame:
    data = cfg.get("data")
    if isinstance(data, str):
        p = Path(data)
        if p.suffix.lower() in (".db", ".sqlite", ".sqlite3"):
            return load_data({"data": {"db": str(p)}})
        sep = "\t" if p.suffix.lower() in (".tsv", ".tab") else ","
        return pd.read_csv(p, sep=sep)
    if isinstance(data, dict):
        if "database" in data and "db" not in data:
            data = dict(data, db=data["database"])
        if "path" in data and "file" not in data and "db" not in data:
            return load_data({"data": data["path"]})
        if "db" in data:
            con = sqlite3.connect(data["db"])
            if "query" in data:
                df = pd.read_sql_query(data["query"], con)
            else:
                table = data.get("table")
                if not table:
                    tables = [r[0] for r in con.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()]
                    if not tables:
                        con.close()
                        raise ValueError(f"no data table found in {data['db']}")
                    table = tables[0]
                df = pd.read_sql_query(f'SELECT * FROM "{table}"', con)
            con.close()
            return df
        if "file" in data:
            sep = data.get("sep", "\t" if Path(data["file"]).suffix.lower() in (".tsv", ".tab") else ",")
            return pd.read_csv(data["file"], sep=sep)
    raise ValueError(f"unsupported data spec: {data!r}")


def infer_numeric_categorical(df: pd.DataFrame):
    numeric, categorical = [], []
    for col in df.columns:
        # coerce object columns that look numeric
        if df[col].dtype == object:
            coerced = pd.to_numeric(df[col], errors="coerce")
            if coerced.notna().mean() > 0.9:
                df[col] = coerced
                numeric.append(col)
                continue
        if pd.api.types.is_numeric_dtype(df[col]):
            numeric.append(col)
        else:
            categorical.append(col)
    return numeric, categorical


def build_data_dictionary(df: pd.DataFrame, cfg: dict, raw_dtypes=None, conversion_failures=None) -> list:
    raw_dtypes = raw_dtypes or {}
    conversion_failures = conversion_failures or {}
    rows = []
    for col in df.columns:
        failures = int(conversion_failures.get(col, 0))
        rows.append({
            "name": col,
            "dtype_raw": raw_dtypes.get(col, str(df[col].dtype)),
            "dtype_final": str(df[col].dtype),
            "unit": cfg.get("units", {}).get(col, "unknown"),
            "role": cfg.get("roles", {}).get(col, "unknown"),
            "missing": int(df[col].isna().sum()),
            "unique_count": int(df[col].nunique(dropna=True)),
            "notes": f"numeric coercion failures: {failures}" if failures else "",
        })
    return rows


def make_figures(df, outcome_cols, group_col, out_dir):
    figs = []
    for col in outcome_cols:
        series = pd.to_numeric(df[col], errors="coerce")
        fig, ax = plt.subplots(1, 2, figsize=(9, 3.5))
        series.dropna().plot.hist(bins=30, ax=ax[0], alpha=0.7, color="#4C72B0")
        ax[0].set_title(f"{col}: distribution")
        ax[0].set_xlabel(col)
        from scipy import stats as _st
        _st.probplot(series.dropna(), dist="norm", plot=ax[1])
        ax[1].set_title("Q-Q plot")
        fig.tight_layout()
        fname = f"fig_{_safe(col)}_dist.png"
        fig.savefig(out_dir / fname, dpi=150)
        plt.close(fig)
        figs.append(fname)

        if group_col:
            fig, ax = plt.subplots(figsize=(6, 4))
            cats = [g for g, _ in sorted(df.groupby(group_col, dropna=True))]
            data = [pd.to_numeric(df[df[group_col] == g][col], errors="coerce").dropna() for g in cats]
            ax.boxplot(data)
            ax.set_xticklabels([str(g) for g in cats])
            ax.set_title(f"{col} by {group_col}")
            ax.set_ylabel(col)
            fname = f"fig_{_safe(col)}_by_{_safe(group_col)}.png"
            fig.savefig(out_dir / fname, dpi=150)
            plt.close(fig)
            figs.append(fname)
    return figs


def _safe(s: str) -> str:
    return "".join(c if c.isalnum() or c in "._-" else "_" for c in str(s))


def run_pairwise(groups, arrs, test_name):
    """Post-hoc pairwise tests with Holm correction and matched effect sizes."""
    comparisons = []
    p_values = []
    for i in range(len(groups)):
        for j in range(i + 1, len(groups)):
            g1, g2 = arrs[i], arrs[j]
            if test_name in ("student_t", "one_way_anova"):
                inf = SL.ttest_two(g1, g2, equal_var=True)
                eff = SL.cohens_d(g1, g2)
            elif test_name in ("welch_t", "welch_anova"):
                inf = SL.ttest_two(g1, g2, equal_var=False)
                eff = SL.cohens_d(g1, g2)
            else:
                inf = SL.mannwhitney(g1, g2)
                eff = SL.rank_biserial(g1, g2)
            p_values.append(inf.get("p_value"))
            comparisons.append({
                "groups": [str(groups[i]), str(groups[j])],
                "test": inf.get("test"), "statistic": inf.get("statistic"),
                "df": inf.get("df"), "p_value": inf.get("p_value"),
                "effect_size": eff,
            })
    if comparisons:
        if any(p is None or not np.isfinite(p) for p in p_values):
            adjusted = [None] * len(p_values)
        else:
            adjusted = SL.holm_bonferroni(p_values)
        for comp, p_adj in zip(comparisons, adjusted):
            comp["p_adjusted"] = p_adj
            comp["multiple_comparison_correction"] = "holm"
    return comparisons


def run_compare(df, outcome_cols, group_col, design):
    results = []
    groups = sorted(df[group_col].dropna().unique())
    for col in outcome_cols:
        if design in ("paired", "repeated", "repeated_measures"):
            results.append({"outcome": col, "skipped": True,
                            "note": "paired analysis requires an explicit subject/pair identifier and is not auto-run"})
            continue
        pairs = [(g, pd.to_numeric(df[df[group_col] == g][col], errors="coerce").dropna().to_numpy())
                 for g in groups]
        skipped_groups = [str(g) for g, a in pairs if len(a) < 3]
        usable = [(g, a) for g, a in pairs if len(a) >= 3]
        groups_use = [g for g, _ in usable]
        arrs = [a for _, a in usable]
        if len(arrs) < 2:
            results.append({"outcome": col, "note": "fewer than two groups with n>=3",
                            "skipped": True, "skipped_groups": skipped_groups})
            continue
        normality = {"groups": [SL.check_normality(a) for a in arrs]}
        homo = SL.check_homoscedasticity(arrs) if len(arrs) >= 2 else {}
        zero_variance_groups = [str(g) for g, a in zip(groups_use, arrs) if np.var(a, ddof=1) == 0]
        test_name = SL.select_test(arrs, design == "paired", normality, homo)
        if zero_variance_groups:
            test_name = "mann_whitney_u" if len(arrs) == 2 else "kruskal_wallis"
        if test_name == "student_t":
            res = SL.ttest_two(arrs[0], arrs[1], paired=False, equal_var=True)
        elif test_name == "welch_t":
            res = SL.ttest_two(arrs[0], arrs[1], paired=False, equal_var=False)
        elif test_name == "mann_whitney_u":
            res = SL.mannwhitney(arrs[0], arrs[1])
        elif test_name == "one_way_anova":
            res = SL.anova(arrs, welch=False)
        elif test_name == "welch_anova":
            res = SL.anova(arrs, welch=True)
        elif test_name == "kruskal_wallis":
            res = SL.kruskal(arrs)
        else:
            res = {"test": test_name, "note": "not auto-implemented in this reference driver"}
        effect = {}
        if test_name in ("student_t", "welch_t", "mann_whitney_u") and len(arrs) == 2:
            effect = SL.cohens_d(arrs[0], arrs[1])
            if test_name == "mann_whitney_u":
                effect = SL.rank_biserial(arrs[0], arrs[1])
        elif test_name in ("one_way_anova", "welch_anova"):
            effect = SL.eta_squared_anova(arrs)
        elif test_name == "kruskal_wallis":
            effect = SL.epsilon_squared_kruskal(arrs)
        comparisons = run_pairwise(groups_use, arrs, test_name) if len(arrs) >= 3 else []
        for comp in comparisons:
            comp["outcome"] = col
        results.append({"outcome": col, "groups": [str(g) for g in groups_use],
                        "skipped_groups": skipped_groups, "zero_variance_groups": zero_variance_groups,
                        "assumptions": {"normality": normality, "homoscedasticity": homo},
                        "inference": res, "effect_size": effect,
                        "comparisons": comparisons,
                        "descriptive": {str(g): SL.describe_numeric(a) for g, a in zip(groups_use, arrs)}})
    return results


def run_correlate(df, outcome_cols):
    sub = df[outcome_cols].apply(pd.to_numeric, errors="coerce")
    corr = sub.corr(method="pearson")
    pairs = []
    for i in range(len(outcome_cols)):
        for j in range(i + 1, len(outcome_cols)):
            a, b = outcome_cols[i], outcome_cols[j]
            clean = sub[[a, b]].dropna()
            n = int(len(clean))
            if n < 4 or clean[a].std() == 0 or clean[b].std() == 0:
                r = {"test": "correlation_not_run", "statistic": None, "n": n, "p_value": None,
                     "note": "undefined for n<4 or a constant variable"}
                ci = {"ci_low": None, "ci_high": None, "method": None}
                effect = {"name": "correlation", "value": None}
            else:
                normality = {"x": SL.check_normality(clean[a]), "y": SL.check_normality(clean[b])}
                method = "pearson" if all(v["conclusion"] == "normal" for v in normality.values()) else "spearman"
                r = SL.correlation(clean[a], clean[b], method=method)
                r["assumptions"] = {"normality": normality, "selection": method}
                ci = SL.pearson_r_ci(r["statistic"], n)
                ci["method"] = "fisher_z" if method == "pearson" else "fisher_z_approximation_for_spearman"
                effect = {"name": f"{method}_r", "value": r["statistic"]}
            pairs.append({"pair": [a, b], "inference": r, "ci": ci, "effect_size": effect})
    return {"correlation_matrix": corr.round(4).to_dict(), "pairs": pairs}


def run_regression(df, outcome_cols, predictors):
    """OLS regression of each outcome on the given predictor columns."""
    results = []
    for target in outcome_cols:
        if target in predictors:
            continue
        X = df[predictors].apply(pd.to_numeric, errors="coerce").to_numpy()
        y = pd.to_numeric(df[target], errors="coerce").to_numpy()
        fit = SL.linear_regression(X, y, feature_names=predictors)
        results.append({"outcome": target, "predictors": predictors, "model": fit})
    return results


def build_report(result, analysis):
    """Render a compact, human-readable report.md from the result dict."""
    lines = [f"# 统计分析报告：{result.get('case_id')}", ""]
    lines.append(f"- 状态：`{result.get('status')}`；原始行数 {result['input'].get('n_rows_raw')}，"
                 f"清洗后行数 {result['cleaning'].get('n_rows_final')}")
    dup = result["cleaning"]["duplicates"]
    mis = result["cleaning"]["missing"]
    lines.append(f"- 缺失：{json.dumps(mis.get('per_column'), ensure_ascii=False)}；"
                 f"去重：{dup.get('removed')} 行；方法：{mis.get('method')}")
    lines.append("")
    lines.append("## 描述统计（节选）")
    continuous_desc = (result.get("descriptive") or {}).get("continuous", {})
    for col, d in continuous_desc.items():
        if isinstance(d, dict) and d.get("n") is not None:
            lines.append(f"- **{col}**：n={d['n']}，mean={d['mean']}，sd={d['sd']}，"
                         f"median={d['median']}，IQR={d['iqr']}")
    lines.append("")
    if isinstance(analysis, list):
        lines.append("## 推断与效应量")
        for a in analysis:
            if not isinstance(a, dict):
                continue
            if "model" in a:  # regression
                m = a["model"]
                lines.append(f"- 结局 `{a.get('outcome')}`（OLS，预测变量 {a.get('predictors')}）："
                             f"R²={m.get('r_squared')}，调整 R²={m.get('adjusted_r_squared')}，"
                             f"F={m.get('f_statistic')}，p={m.get('f_p_value')}")
                for c in m.get("coefficients", []):
                    lines.append(f"  · {c['name']}：b={c['estimate']}，p={c['p_value']}，"
                                 f"95% CI [{c['ci_low']}, {c['ci_high']}]")
                continue
            inf = a.get("inference") or {}
            eff = a.get("effect_size") or {}
            lines.append(f"- 结局 `{a.get('outcome')}`（组 {a.get('groups')}）："
                         f"检验 {inf.get('test')}，p={inf.get('p_value')}")
            if eff:
                lines.append(f"  效应量 {eff.get('name')}={eff.get('value')}，"
                             f"95% CI [{eff.get('ci_low')}, {eff.get('ci_high')}]")
            for comp in a.get("comparisons", []):
                ce = comp.get("effect_size") or {}
                lines.append(f"  · 两两 {comp.get('groups')}：p={comp.get('p_value')}，"
                             f"Holm p={comp.get('p_adjusted')}，"
                             f"效应量={ce.get('value')}")
    elif isinstance(analysis, dict) and "pairs" in analysis:
        lines.append("## 相关分析")
        for p in analysis["pairs"]:
            inf = p.get("inference") or {}
            ci = p.get("ci") or {}
            lines.append(f"- {p.get('pair')}：r={inf.get('statistic')}，p={inf.get('p_value')}，"
                         f"95% CI [{ci.get('ci_low')}, {ci.get('ci_high')}]")
    if result.get("interpretation"):
        lines.append("")
        lines.append("## 结果解释")
        lines.append(str(result["interpretation"]))
    lines.append("")
    lines.append("## 不确定性与异常")
    lines.append(f"- uncertainty: {json.dumps(result.get('uncertainty'), ensure_ascii=False)}")
    lines.append(f"- anomalies: {json.dumps(result.get('anomalies'), ensure_ascii=False)}")
    lines.append("")
    lines.append("## 产物")
    lines.append("- `result.json`（结构化结果）、`cleaned_data.csv`（清洗后数据）、图表见 `figures` 字段。")
    return "\n".join(lines) + "\n"


def build_interpretation(analysis):
    """Generate a conservative, evidence-graded interpretation string."""
    parts = []
    if isinstance(analysis, list):
        for a in analysis:
            if not isinstance(a, dict):
                continue
            if "model" in a:  # regression
                m = a["model"]
                if m.get("r_squared") is None:
                    continue
                parts.append(
                    f"回归模型（{a.get('outcome')} ~ {', '.join(a.get('predictors') or [])}）"
                    f"整体 R²={m['r_squared']:.3f}、调整 R²={m['adjusted_r_squared']:.3f}"
                    f"（F={m['f_statistic']:.2f}, p={m['f_p_value']:.3g}）。")
                sig = [c for c in m.get("coefficients", [])
                       if c.get("name") != "intercept" and c.get("p_value", 1) < 0.05]
                if sig:
                    parts.append("显著预测变量：" + "、".join(
                        f"{c['name']}(b={c['estimate']:.3f}, 95%CI[{c['ci_low']:.3f},{c['ci_high']:.3f}])"
                        for c in sig) + "。")
                continue
            inf = a.get("inference") or {}
            eff = a.get("effect_size") or {}
            if inf.get("p_value") is None:
                continue
            p = inf["p_value"]
            if not np.isfinite(p):
                parts.append(f"{a.get('outcome')}：检验未能产生有效 p 值，证据不足，需人工核查。")
                continue
            verdict = "支持存在差异" if p < 0.05 else "未观察到有统计意义的差异"
            part = f"{a.get('outcome')}：{verdict}（{inf.get('test')} p={p:.3g}）"
            if eff.get("value") is not None:
                part += f"，效应量 {eff.get('name')}={eff['value']:.3f}"
                if eff.get("ci_low") is not None:
                    part += f"（95% CI [{eff['ci_low']:.3f}, {eff['ci_high']:.3f}]）"
            part += "。"
            parts.append(part)
    elif isinstance(analysis, dict) and "pairs" in analysis:
        sig = []
        for p in analysis["pairs"]:
            p_value = (p.get("inference") or {}).get("p_value")
            if p_value is not None and np.isfinite(p_value) and p_value < 0.05:
                sig.append(p)
        parts.append(f"相关分析：{len(sig)}/{len(analysis['pairs'])} 对变量相关显著（α=0.05）。")
    return " ".join(parts) if parts else None


def build_confidence_intervals(analysis):
    """Collect per-outcome effect-size/coefficient CIs into the top-level field."""
    out = {}
    if isinstance(analysis, list):
        for a in analysis:
            if not isinstance(a, dict):
                continue
            key = a.get("outcome")
            if "model" in a:
                out[key] = {c["name"]: [c["ci_low"], c["ci_high"]]
                            for c in a["model"].get("coefficients", [])}
                out[key]["r_squared"] = [a["model"].get("r_squared_ci_low"),
                                         a["model"].get("r_squared_ci_high")]
            else:
                eff = a.get("effect_size") or {}
                if eff.get("ci_low") is not None:
                    out[key] = [eff["ci_low"], eff["ci_high"]]
    elif isinstance(analysis, dict) and "pairs" in analysis:
        for p in analysis["pairs"]:
            ci = p.get("ci") or {}
            out["-".join(p.get("pair", []))] = [ci.get("ci_low"), ci.get("ci_high")]
    return out


def contract_skeleton(contract):
    """Recursively mirror a contract structure with None leaves."""
    if isinstance(contract, dict):
        return {k: contract_skeleton(v) for k, v in contract.items()}
    if isinstance(contract, list):
        return [contract_skeleton(v) if isinstance(v, (dict, list)) else None for v in contract]
    return None


def deep_merge(dst, src):
    """Merge src into dst recursively; src values (computed) win over None leaves."""
    for k, v in src.items():
        if k in dst and isinstance(dst[k], dict) and isinstance(v, dict):
            deep_merge(dst[k], v)
        else:
            dst[k] = v
    return dst


def empty_result(case_id=None):
    return {
        "case_id": case_id, "status": "partial",
        "input": {"source": None, "table": None, "database": None,
                  "n_rows_raw": None, "n_cols": None, "files": []},
        "data_dictionary": [],
        "cleaning": {
            "missing": {"n_rows": None, "n_cols": None, "per_column": {}, "per_column_pct": {},
                        "method": None, "rows_removed": None, "justification": None},
            "outliers": {"method": "iqr+mad", "detected": {}, "action": "flag_keep", "justification": None},
            "duplicates": {"exact": None, "near": None, "removed": 0,
                           "action": "drop_exact_duplicates", "justification": None},
            "n_rows_final": None,
        },
        "descriptive": {"continuous": {}, "categorical": {}},
        "assumptions": {"normality": {"per_outcome": {}}, "homoscedasticity": {"per_outcome": {}},
                        "independence": None, "design": None},
        "inference": {"test": None, "statistic": None, "df": None, "p_value": None,
                      "p_adjusted": None, "multiple_comparison_correction": None,
                      "comparisons": [], "per_outcome": {}},
        "effect_size": {"name": None, "value": None, "ci_low": None, "ci_high": None,
                        "direction": None, "interpretation": None, "per_outcome": {}},
        "confidence_intervals": {}, "interpretation": None, "figures": [],
        "code": {"scripts": [], "seed": 0, "environment": {}},
        "uncertainty": [], "anomalies": [],
    }


def json_safe(value):
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def write_json(path, value):
    Path(path).write_text(json.dumps(json_safe(value), indent=2, ensure_ascii=False,
                                     allow_nan=False, default=str), encoding="utf-8")


def file_manifest(cfg):
    data = cfg.get("data")
    candidates = []
    if isinstance(data, str):
        candidates = [data]
    elif isinstance(data, dict):
        candidates = [data.get(k) for k in ("file", "path", "db", "database") if data.get(k)]
    rows = []
    for raw in candidates:
        p = Path(raw)
        row = {"path": str(p)}
        if p.is_file():
            row["bytes"] = p.stat().st_size
            row["sha256"] = hashlib.sha256(p.read_bytes()).hexdigest()
        else:
            row["error"] = "file_not_found"
        rows.append(row)
    return rows


def database_metadata(cfg):
    data = cfg.get("data")
    path = table = None
    if isinstance(data, str) and Path(data).suffix.lower() in (".db", ".sqlite", ".sqlite3"):
        path = data
    elif isinstance(data, dict):
        path = data.get("db") or data.get("database")
        table = data.get("table")
    if not path or not Path(path).is_file():
        return {}
    con = sqlite3.connect(path)
    try:
        tables = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()]
        table = table or (tables[0] if tables else None)
        schema = []
        if table:
            schema = [{"name": r[1], "type": r[2], "not_null": bool(r[3]),
                       "default": r[4], "primary_key": bool(r[5])}
                      for r in con.execute(f'PRAGMA table_info("{table}")').fetchall()]
        return {"table": table, "tables": tables, "schema": schema}
    finally:
        con.close()


def describe_categorical(df, columns):
    out = {}
    for col in columns:
        counts = df[col].value_counts(dropna=False)
        n = int(len(df))
        levels = {("NaN" if pd.isna(k) else str(k)): int(v) for k, v in counts.items()}
        out[col] = {"n": n, "missing": int(df[col].isna().sum()), "counts": levels,
                    "percent": {k: round(v / n * 100, 4) for k, v in levels.items()} if n else {}}
    return out


def assemble_analysis(analysis, design):
    assumptions = {"normality": {"per_outcome": {}}, "homoscedasticity": {"per_outcome": {}},
                   "independence": "as stated by the case design; not inferred from data values",
                   "design": design}
    inference = {"test": None, "statistic": None, "df": None, "p_value": None,
                 "p_adjusted": None, "multiple_comparison_correction": None,
                 "comparisons": [], "per_outcome": {}}
    effect = {"name": None, "value": None, "ci_low": None, "ci_high": None,
              "direction": None, "interpretation": None, "per_outcome": {}}
    if isinstance(analysis, list):
        for item in analysis:
            key = item.get("outcome")
            if "model" in item:
                model = item["model"]
                inf = {"test": "ols_regression", "statistic": model.get("f_statistic"),
                       "df": [model.get("k", 1) - 1, model.get("dof")],
                       "p_value": model.get("f_p_value"),
                       "coefficients": model.get("coefficients", []),
                       "r_squared": model.get("r_squared"),
                       "adjusted_r_squared": model.get("adjusted_r_squared"),
                       "diagnostics": model.get("diagnostics", {})}
                eff = {"name": "r_squared", "value": model.get("r_squared"),
                       "ci_low": model.get("r_squared_ci_low"), "ci_high": model.get("r_squared_ci_high"),
                       "adjusted_r_squared": model.get("adjusted_r_squared")}
                diagnostics = model.get("diagnostics") or {}
                assumptions["normality"]["per_outcome"][key] = diagnostics.get("residual_normality")
                assumptions["homoscedasticity"]["per_outcome"][key] = diagnostics.get("heteroscedasticity")
            else:
                inf = dict(item.get("inference") or {})
                inf["comparisons"] = item.get("comparisons", [])
                eff = item.get("effect_size") or {}
                assumptions["normality"]["per_outcome"][key] = (item.get("assumptions") or {}).get("normality")
                assumptions["homoscedasticity"]["per_outcome"][key] = (item.get("assumptions") or {}).get("homoscedasticity")
            inference["per_outcome"][key] = inf
            effect["per_outcome"][key] = eff
            inference["comparisons"].extend(item.get("comparisons", []))
        if len(analysis) == 1:
            for key in ("test", "statistic", "df", "p_value", "p_adjusted"):
                inference[key] = next(iter(inference["per_outcome"].values())).get(key)
            for key in ("name", "value", "ci_low", "ci_high", "direction", "interpretation"):
                effect[key] = next(iter(effect["per_outcome"].values())).get(key)
        elif analysis:
            inference["test"] = "multiple_outcomes"
            effect["name"] = "multiple_outcomes"
        if inference["comparisons"]:
            inference["multiple_comparison_correction"] = "holm"
    elif isinstance(analysis, dict) and "pairs" in analysis:
        inference["test"] = "correlation"
        inference["comparisons"] = analysis["pairs"]
        inference["correlation_matrix"] = analysis.get("correlation_matrix", {})
        method_names = {(p.get("effect_size") or {}).get("name") for p in analysis["pairs"]}
        method_names.discard(None)
        effect["name"] = method_names.pop() if len(method_names) == 1 else "mixed_correlation"
        effect["per_outcome"] = {"-".join(p["pair"]): p.get("effect_size") for p in analysis["pairs"]}
    return assumptions, inference, effect


def contract_null_paths(value, prefix=""):
    missing = []
    if isinstance(value, dict):
        for key, item in value.items():
            missing.extend(contract_null_paths(item, f"{prefix}.{key}" if prefix else key))
    elif isinstance(value, list):
        for i, item in enumerate(value):
            missing.extend(contract_null_paths(item, f"{prefix}[{i}]"))
    elif value is None and prefix:
        missing.append(prefix)
    return missing


def declared_contract(cfg):
    for key in ("output_contract", "outputs", "required_fields", "result_schema", "expected_outputs"):
        if cfg.get(key) is not None:
            return cfg[key]
    return None


def merge_contract(result, contract):
    """Return result with all declared fields and the still-null required paths."""
    if isinstance(contract, str):
        try:
            contract = json.loads(contract)
        except json.JSONDecodeError:
            contract = [contract]
    required = []
    if isinstance(contract, dict):
        result = deep_merge(contract_skeleton(contract), result)
        required = contract_null_paths(contract_skeleton(contract))
    elif isinstance(contract, list):
        for item in contract:
            if isinstance(item, str):
                result.setdefault(item, None)
                required.append(item)
            elif isinstance(item, dict):
                key = item.get("name") or item.get("field") or item.get("key") or item.get("path")
                if isinstance(key, str):
                    result.setdefault(key, None)
                    required.append(key)
                else:
                    result = deep_merge(contract_skeleton(item), result)
                    required.extend(contract_null_paths(contract_skeleton(item)))
    null_paths = set(contract_null_paths(result))
    return result, [path for path in required if path in null_paths]


def nonfinite_paths(value, prefix=""):
    paths = []
    if isinstance(value, dict):
        for key, item in value.items():
            paths.extend(nonfinite_paths(item, f"{prefix}.{key}" if prefix else str(key)))
    elif isinstance(value, (list, tuple)):
        for i, item in enumerate(value):
            paths.extend(nonfinite_paths(item, f"{prefix}[{i}]"))
    elif isinstance(value, (float, np.floating)) and not np.isfinite(value):
        paths.append(prefix)
    return paths


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args(argv)
    np.random.seed(args.seed)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    result = empty_result(Path(args.config).stem)
    result["code"]["seed"] = args.seed
    result["code"]["environment"] = {
        "python": sys.version.split()[0], "numpy": np.__version__, "scipy": scipy.__version__,
        "pandas": pd.__version__, "matplotlib": matplotlib.__version__}
    write_json(out_dir / "result.json", result)  # honest early artifact
    events = [f"started_utc={datetime.now(timezone.utc).isoformat()}"]
    cfg = {}
    try:
        cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
        case_id = cfg.get("case_id") or Path(args.config).stem
        result["case_id"] = case_id
        df = load_data(cfg)
        if df.empty:
            raise ValueError("input data contain zero rows")
        raw_dtypes = {col: str(df[col].dtype) for col in df.columns}
        conversion_failures = {}
        for col in df.columns:
            if df[col].dtype == object:
                coerced = pd.to_numeric(df[col], errors="coerce")
                conversion_failures[col] = int((df[col].notna() & coerced.isna()).sum())
        for col in df.columns:
            if df[col].dtype == object:
                df[col] = df[col].replace(["", "NA", "N/A", "#N/A", "nan", "NaN", "null"], np.nan)
        numeric, categorical = infer_numeric_categorical(df)
        design = cfg.get("design", "independent")
        group_col = cfg.get("group")
        task = cfg.get("task") or ("regression" if cfg.get("predictors") else
                                   "compare_groups" if group_col else "describe")
        id_like = {c for c in df.columns if str(c).lower() in ("id", "row_id", "index")}
        outcome_cols = list(cfg.get("outcome") or [c for c in numeric if c not in id_like and c != group_col])
        issues = []   # incomplete deliverables -> partial
        warnings = [] # caveats that do not make a complete analysis partial
        failed_coercions = {c: n for c, n in conversion_failures.items() if n}
        if failed_coercions:
            warnings.append(f"numeric coercion failures recorded in data dictionary: {failed_coercions}")
        if task == "compare_groups" and not group_col:
            candidates = [c for c in categorical if c not in outcome_cols]
            if len(candidates) == 1:
                group_col = candidates[0]
                warnings.append(f"grouping column inferred as {group_col}; confirm against data dictionary")
            else:
                issues.append("group comparison requested but grouping column is not explicit; descriptive results only")
                task = "describe"
        if group_col and group_col not in df.columns:
            raise ValueError(f"grouping column not found: {group_col}")
        outcome_cols = [c for c in outcome_cols if c != group_col]
        if not outcome_cols:
            raise ValueError("no numeric outcome columns specified or detected")

        duplicates_exact = int(df.duplicated().sum())
        duplicate_policy = cfg.get("duplicate_policy")
        repeated_design = (design in ("paired", "repeated", "repeated_measures")
                           or bool(cfg.get("pair_id") or cfg.get("subject_id") or cfg.get("repeated_measures")))
        if duplicate_policy in ("drop_exact_duplicates", "drop_confirmed_records") or (
                duplicate_policy is None and not repeated_design):
            df_clean = df.drop_duplicates().copy()
            duplicates_removed = duplicates_exact
            duplicate_action = "drop_exact_duplicates"
            duplicate_justification = (cfg.get("duplicate_justification") or
                                       "independent-record task: exact full-row duplicate entries removed; original count and input hash retained")
            if duplicates_exact and duplicate_policy is None:
                warnings.append("exact duplicate rows removed under the independent-record assumption; verify against the data dictionary")
        else:
            df_clean = df.copy()
            duplicates_removed = 0
            duplicate_action = "flag_keep"
            duplicate_justification = ("repeated/paired design or explicit flag_keep: identical measurements are retained as potentially distinct observations")
        missing = SL.summarize_missing(df_clean)
        missing.update({"method": "per_analysis_complete_case", "rows_removed": 0,
                        "justification": "no global row deletion; each statistic uses non-missing values for its variables"})
        for col, count in missing["per_column"].items():
            if count / len(df_clean) > 0.20:
                warnings.append(f"missing proportion >20% in {col}; complete-case estimates may have selection bias; report effective n")

        detected_outliers = {}
        for col in outcome_cols:
            values = pd.to_numeric(df_clean[col], errors="coerce").dropna()
            detected_outliers[col] = {"iqr": SL.detect_outliers_iqr(values),
                                      "mad": SL.detect_outliers_mad(values)}
        continuous = {col: SL.describe_numeric(pd.to_numeric(df_clean[col], errors="coerce"))
                      for col in outcome_cols}
        cat_cols = list(dict.fromkeys(([group_col] if group_col else []) + categorical))
        descriptive = {"continuous": continuous, "categorical": describe_categorical(df_clean, cat_cols)}
        figures = make_figures(df_clean, outcome_cols, group_col, out_dir)

        if task == "regression":
            predictors = list(cfg.get("predictors") or [c for c in numeric
                              if c not in outcome_cols and c not in id_like and c != group_col])
            analysis = run_regression(df_clean, outcome_cols, predictors)
        elif task == "correlate":
            analysis = run_correlate(df_clean, outcome_cols)
        elif task == "compare_groups":
            analysis = run_compare(df_clean, outcome_cols, group_col, design)
        else:
            analysis = {"descriptive": descriptive}
        if isinstance(analysis, list):
            for item in analysis:
                inf = item.get("inference")
                if item.get("skipped") or ("model" not in item and (not inf or inf.get("p_value") is None)):
                    issues.append(f"analysis incomplete for {item.get('outcome')}")
                if "model" in item and item["model"].get("f_p_value") is None:
                    issues.append(f"regression incomplete for {item.get('outcome')}")
                if "model" in item:
                    diagnostics = item["model"].get("diagnostics") or {}
                    if (diagnostics.get("residual_normality") or {}).get("conclusion") == "non_normal":
                        warnings.append(f"non-normal regression residuals for {item.get('outcome')}")
                    if (diagnostics.get("heteroscedasticity") or {}).get("conclusion") == "heteroscedastic":
                        warnings.append(f"heteroscedastic regression residuals for {item.get('outcome')}")
                if item.get("skipped_groups"):
                    issues.append(f"groups with n<3 excluded for {item.get('outcome')}: {item['skipped_groups']}")
                if item.get("zero_variance_groups"):
                    warnings.append(f"zero within-group variance for {item.get('outcome')}: {item['zero_variance_groups']}; rank test used")
                for comp in item.get("comparisons", []):
                    if comp.get("p_adjusted") is None:
                        issues.append(f"pairwise comparison incomplete for {item.get('outcome')}: {comp.get('groups')}")
        elif isinstance(analysis, dict) and "pairs" in analysis:
            for pair in analysis["pairs"]:
                p_value = (pair.get("inference") or {}).get("p_value")
                if p_value is None or not np.isfinite(p_value):
                    issues.append(f"correlation incomplete for {pair.get('pair')}")
        assumptions, inference, effect = assemble_analysis(analysis, design)
        db_meta = database_metadata(cfg)
        code_dir = out_dir / "code"
        code_dir.mkdir(exist_ok=True)
        for name in ("analyze.py", "stats_lib.py"):
            shutil.copyfile(Path(__file__).resolve().parent / name, code_dir / name)

        result.update({
            "input": {"source": cfg.get("data"), "table": db_meta.get("table"),
                      "database": db_meta or None,
                      "n_rows_raw": int(len(df)), "n_cols": int(df.shape[1]), "files": file_manifest(cfg)},
            "data_dictionary": build_data_dictionary(df, cfg, raw_dtypes, conversion_failures),
            "cleaning": {"missing": missing,
                         "outliers": {"method": "iqr+mad", "detected": detected_outliers,
                                      "action": "flag_keep", "justification": "outliers are flagged, not deleted without external evidence"},
                         "duplicates": {"exact": duplicates_exact, "near": None, "removed": duplicates_removed,
                                        "action": duplicate_action, "justification": duplicate_justification},
                         "n_rows_final": int(len(df_clean))},
            "descriptive": descriptive, "assumptions": assumptions, "inference": inference,
            "effect_size": effect, "confidence_intervals": build_confidence_intervals(analysis),
            "interpretation": build_interpretation(analysis), "figures": figures,
            "code": {"scripts": ["code/analyze.py", "code/stats_lib.py"], "seed": args.seed,
                     "environment": result["code"]["environment"], "log": "run.log"},
            "uncertainty": warnings + issues, "anomalies": [],
        })
        result, missing_contract = merge_contract(result, declared_contract(cfg))
        issues.extend(f"required contract field is null: {p}" for p in missing_contract)
        invalid_numeric = nonfinite_paths(result)
        issues.extend(f"non-finite numeric result requires review: {p}" for p in invalid_numeric)
        result["uncertainty"] = warnings + issues
        result["status"] = "partial" if issues else "ok"
        df_clean.to_csv(out_dir / "cleaned_data.csv", index=False)
        (out_dir / "report.md").write_text(build_report(result, analysis), encoding="utf-8")
        events.append(f"status={result['status']}; rows_raw={len(df)}; rows_final={len(df_clean)}")
        write_json(out_dir / "result.json", result)
        (out_dir / "run.log").write_text("\n".join(events) + "\n", encoding="utf-8")
        print(json.dumps({"status": result["status"], "result": str(out_dir / "result.json"),
                          "n_rows_raw": len(df), "n_rows_final": len(df_clean)}, ensure_ascii=False))
        return 0
    except Exception as exc:
        result, _ = merge_contract(result, declared_contract(cfg))
        result["status"] = "failed"
        result["anomalies"] = [{"type": type(exc).__name__, "message": str(exc)}]
        result["uncertainty"] = ["analysis did not complete; see run.log"]
        write_json(out_dir / "result.json", result)
        events.append(traceback.format_exc())
        (out_dir / "run.log").write_text("\n".join(events) + "\n", encoding="utf-8")
        (out_dir / "report.md").write_text(f"# Analysis failed\n\n{type(exc).__name__}: {exc}\n", encoding="utf-8")
        print(json.dumps({"status": "failed", "error": str(exc),
                          "result": str(out_dir / "result.json")}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    sys.exit(main())
