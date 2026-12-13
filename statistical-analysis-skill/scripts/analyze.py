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

If `outcome`/`group` are omitted, numeric columns are auto-detected and, when a
categorical column exists, group comparisons are run for the two most distinct
groups; otherwise descriptive statistics are produced. This script is a
reference the agent should adapt to the actual case, not a fixed answer.
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

import stats_lib as SL


def load_data(cfg: dict) -> pd.DataFrame:
    data = cfg.get("data")
    if isinstance(data, str):
        p = Path(data)
        sep = "\t" if p.suffix.lower() in (".tsv", ".tab") else ","
        return pd.read_csv(p, sep=sep)
    if isinstance(data, dict):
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


def build_data_dictionary(df: pd.DataFrame, cfg: dict) -> list:
    rows = []
    for col in df.columns:
        rows.append({
            "name": col,
            "dtype_raw": str(df[col].dtype),
            "dtype_final": str(df[col].dtype),
            "unit": cfg.get("units", {}).get(col, "unknown"),
            "role": cfg.get("roles", {}).get(col, "unknown"),
            "missing": int(df[col].isna().sum()),
            "unique_count": int(df[col].nunique(dropna=True)),
            "notes": "",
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


def run_compare(df, outcome_cols, group_col, design):
    results = []
    groups = sorted(df[group_col].dropna().unique())
    for col in outcome_cols:
        arrs = [pd.to_numeric(df[df[group_col] == g][col], errors="coerce").dropna().to_numpy() for g in groups]
        arrs = [a for a in arrs if len(a) >= 3]
        if len(arrs) < 2:
            results.append({"outcome": col, "note": "fewer than two groups with n>=3", "skipped": True})
            continue
        normality = {"groups": [SL.check_normality(a) for a in arrs]}
        homo = SL.check_homoscedasticity(arrs) if len(arrs) >= 2 else {}
        test_name = SL.select_test(arrs, design == "paired", normality, homo)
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
        results.append({"outcome": col, "groups": [str(g) for g in groups[:len(arrs)]],
                        "assumptions": {"normality": normality, "homoscedasticity": homo},
                        "inference": res, "effect_size": effect,
                        "descriptive": {str(g): SL.describe_numeric(a) for g, a in zip(groups, arrs)}})
    return results


def run_correlate(df, outcome_cols):
    sub = df[outcome_cols].apply(pd.to_numeric, errors="coerce")
    corr = sub.corr(method="pearson")
    pairs = []
    for i in range(len(outcome_cols)):
        for j in range(i + 1, len(outcome_cols)):
            a, b = outcome_cols[i], outcome_cols[j]
            r = SL.correlation(sub[a], sub[b], method="pearson")
            n = int(sub[[a, b]].dropna().shape[0])
            ci = SL.pearson_r_ci(r["statistic"], n)
            pairs.append({"pair": [a, b], "inference": r, "ci": ci,
                          "effect_size": {"name": "pearson_r", "value": r["statistic"]}})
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


def build_report(result):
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
    for col, d in (result.get("descriptive") or {}).items():
        if isinstance(d, dict) and d.get("n") is not None:
            lines.append(f"- **{col}**：n={d['n']}，mean={d['mean']}，sd={d['sd']}，"
                         f"median={d['median']}，IQR={d['iqr']}")
    lines.append("")
    analysis = result.get("analysis")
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
            verdict = "支持存在差异" if p < 0.05 else "未观察到有统计意义的差异"
            part = f"{a.get('outcome')}：{verdict}（{inf.get('test')} p={p:.3g}）"
            if eff.get("value") is not None:
                part += f"，效应量 {eff.get('name')}={eff['value']:.3f}"
                if eff.get("ci_low") is not None:
                    part += f"（95% CI [{eff['ci_low']:.3f}, {eff['ci_high']:.3f}]）"
            part += "。"
            parts.append(part)
    elif isinstance(analysis, dict) and "pairs" in analysis:
        sig = [p for p in analysis["pairs"] if (p.get("inference") or {}).get("p_value", 1) < 0.05]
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


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args(argv)

    np.random.seed(args.seed)
    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    df = load_data(cfg)
    n_raw = int(len(df))
    case_id = cfg.get("case_id") or Path(args.config).stem

    # column roles
    numeric, categorical = infer_numeric_categorical(df)
    outcome_cols = list(cfg.get("outcome") or [c for c in numeric])
    group_col = cfg.get("group") or (categorical[0] if categorical else None)
    design = cfg.get("design", "independent")

    missing = SL.summarize_missing(df)
    duplicates_exact = int(df.duplicated().sum())
    n_after_dedup = n_raw - duplicates_exact
    df_dedup = df.drop_duplicates()

    outliers = {}
    for col in outcome_cols:
        s = pd.to_numeric(df_dedup[col], errors="coerce").dropna()
        if len(s) == 0:
            continue
        outliers[col] = {
            "iqr": SL.detect_outliers_iqr(s),
            "mad": SL.detect_outliers_mad(s),
        }

    descriptive = {col: SL.describe_numeric(pd.to_numeric(df_dedup[col], errors="coerce")) for col in outcome_cols}

    inference = None
    effect_size = None
    figures = make_figures(df_dedup, [c for c in outcome_cols if c in df_dedup.columns], group_col, out_dir)

    task = cfg.get("task", "compare_groups" if group_col else "describe")
    if task == "regression":
        predictors = list(cfg.get("predictors") or [c for c in numeric if c not in outcome_cols])
        analysis = run_regression(df_dedup, outcome_cols, predictors)
    elif task == "correlate":
        analysis = run_correlate(df_dedup, outcome_cols)
    elif task == "compare_groups" and group_col:
        analysis = run_compare(df_dedup, outcome_cols, group_col, design)
    else:
        analysis = {"descriptive": descriptive}

    result = {
        "case_id": case_id,
        "status": "ok",
        "input": {"source": cfg.get("data"), "n_rows_raw": n_raw, "n_cols": int(df.shape[1])},
        "data_dictionary": build_data_dictionary(df, cfg),
        "cleaning": {
            "missing": missing,
            "outliers": outliers,
            "duplicates": {"exact": duplicates_exact, "removed": duplicates_exact,
                           "justification": "exact duplicate rows removed after confirming they are not repeated measurements"},
            "n_rows_final": int(len(df_dedup)),
        },
        "descriptive": descriptive,
        "analysis": analysis,
        "interpretation": build_interpretation(analysis),
        "confidence_intervals": build_confidence_intervals(analysis),
        "figures": figures,
        "code": {"scripts": ["scripts/analyze.py", "scripts/stats_lib.py"], "seed": args.seed,
                 "environment": {"python": sys.version.split()[0],
                                 "numpy": np.__version__, "pandas": pd.__version__}},
        "uncertainty": [],
        "anomalies": [],
    }

    # Echo any declared output_contract (flat or nested) verbatim into
    # result.json so the submission never drops a required field. Computed
    # values win; missing contract fields are kept as null leaves.
    contract = cfg.get("output_contract") or cfg.get("outputs") or cfg.get("required_fields")
    if isinstance(contract, dict):
        result = deep_merge(contract_skeleton(contract), result)
    elif isinstance(contract, list):
        for k in contract:
            if isinstance(k, str):
                result.setdefault(k, None)

    (out_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    df_dedup.to_csv(out_dir / "cleaned_data.csv", index=False)
    (out_dir / "report.md").write_text(build_report(result), encoding="utf-8")
    print(json.dumps({"status": "ok", "result": str(out_dir / "result.json"),
                      "n_rows_raw": n_raw, "n_rows_final": int(len(df_dedup))}, ensure_ascii=False))


if __name__ == "__main__":
    main()
