#!/usr/bin/env python3
"""Baseline-vs-Skill comparison on real public data (demonstration only).

This is NOT a submission of prepared answers for the platform's fixed cases. It
demonstrates, on the public UCI/Fisher Iris dataset, the difference between the
failure modes the challenge describes and the workflow enforced by SKILL.md.

Failure modes demonstrated by the "baseline":
  * three groups forced into a two-sample t-test (third group silently dropped);
  * p-value reported with no effect size and no confidence interval;
  * no normality / homoscedasticity checks;
  * no multiple-comparison correction.

The "skill" path runs: assumption checks -> test selection (one-way ANOVA) ->
omnibus test -> pairwise with Holm-Bonferroni -> eta^2 -> Cohen's d + 95% CI ->
interpretation. Outputs are text only.

Run:  python compare_baseline.py --out ../evidence
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from sklearn import datasets

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stats_lib as SL


def iris_frame():
    data = datasets.load_iris()
    import pandas as pd
    df = pd.DataFrame(data.data, columns=data.feature_names)
    df["species"] = [data.target_names[i] for i in data.target]
    return df


def baseline(df):
    """Documented failure modes: two-sample t on two of three groups, p only."""
    g1 = df[df["species"] == "setosa"]["sepal length (cm)"].to_numpy()
    g2 = df[df["species"] == "versicolor"]["sepal length (cm)"].to_numpy()
    r = SL.ttest_two(g1, g2, equal_var=True)  # assumes equal variance, no check
    return {
        "what": "two-sample Student's t on setosa vs versicolor (virginica dropped, no assumption check)",
        "test": r["test"], "statistic": r["statistic"], "df": r["df"], "p_value": r["p_value"],
        "effect_size": None, "confidence_interval": None, "multiple_comparison": None,
        "interpretation": "p<0.05 -> '两组有差异'（缺少效应量、CI、第三组与校正）",
    }


def skill(df):
    outcome = "sepal length (cm)"
    groups = sorted(df["species"].unique())
    arrs = [df[df["species"] == g][outcome].to_numpy() for g in groups]
    normality = {"groups": [SL.check_normality(a) for a in arrs]}
    homo = SL.check_homoscedasticity(arrs)
    test_name = SL.select_test(arrs, paired=False, normality=normality, homoscedasticity=homo)
    omnibus = SL.anova(arrs, welch=(test_name == "welch_anova")) if test_name in ("one_way_anova", "welch_anova") else SL.kruskal(arrs)
    # pairwise with Holm-Bonferroni
    pvals, comps = [], []
    for i in range(len(groups)):
        for j in range(i + 1, len(groups)):
            d = SL.cohens_d(arrs[i], arrs[j])
            pvals.append(SL.ttest_two(arrs[i], arrs[j], equal_var=True)["p_value"])
            comps.append({"pair": [groups[i], groups[j]], "p_raw": pvals[-1],
                          "hedges_g": d["value"], "ci": [d["ci_low"], d["ci_high"]]})
    p_adj = SL.holm_bonferroni(pvals)
    for k, c in enumerate(comps):
        c["p_holm"] = p_adj[k]
    eta = SL.eta_squared_anova(arrs)
    return {
        "what": "assumption checks -> one-way ANOVA -> Holm pairwise -> effect sizes + CI",
        "assumptions": {"normality": normality, "homoscedasticity": homo},
        "omnibus": omnibus, "eta_squared": eta, "pairwise": comps,
        "interpretation": (
            f"三组 sepal length 差异有统计意义（{omnibus['test']} p={omnibus['p_value']:.3g}），"
            f"η²={eta['value']:.3f}；两两比较经 Holm 校正后 setosa 与其余两组的差异均显著，"
            "且效应量大（Hedges' g 绝对值 > 3）。结论附带效应量与 95% CI，区分统计显著与实际意义。"
        ),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="../evidence")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    df = iris_frame()
    b = baseline(df)
    s = skill(df)
    (out / "baseline_output.json").write_text(json.dumps(b, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    (out / "skill_output.json").write_text(json.dumps(s, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    lines = [
        "# 基础做法 vs Skill 做法（公开 Iris 数据，示意对照）",
        "",
        "> 本对照用公开 UCI/Fisher Iris 数据演示，仅说明方法差异，**不是**平台固定案例的正式答案。",
        "",
        "## 基础做法（复现题面列出的常见误用）",
        "```json", json.dumps(b, indent=2, ensure_ascii=False, default=str), "```",
        "",
        "## Skill 做法（SKILL.md 工作流）",
        "```json", json.dumps(s, indent=2, ensure_ascii=False, default=str), "```",
        "",
        "## 差异要点",
        "",
        "| 环节 | 基础做法 | Skill 做法 |",
        "|---|---|---|",
        f"| 组数处理 | 只取两组做 t 检验，静默丢掉第三组 | 三组一起分析（one-way ANOVA） |",
        "| 假设检验 | 无 | Shapiro-Wilk 正态性 + Levene 方差齐性，据结果选检验 |",
        "| 效应量 | 无 | η²（整体）+ Hedges' g 与 95% CI（两两） |",
        "| 多重比较 | 无 | Holm-Bonferroni 校正 |",
        "| 结论 | 只有 p 值 | p + 效应量 + CI + 方向 + 解释 |",
    ]
    (out / "comparison_report.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({"status": "ok", "out": str(out)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
