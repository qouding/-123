# 基础做法 vs Skill 做法（公开 Iris 数据，示意对照）

> 本对照用公开 UCI/Fisher Iris 数据演示，仅说明方法差异，**不是**平台固定案例的正式答案。

## 基础做法（复现题面列出的常见误用）
```json
{
  "what": "two-sample Student's t on setosa vs versicolor (virginica dropped, no assumption check)",
  "test": "student_t",
  "statistic": -10.52098626754911,
  "df": 98.0,
  "p_value": 8.985235037487079e-18,
  "effect_size": null,
  "confidence_interval": null,
  "multiple_comparison": null,
  "interpretation": "p<0.05 -> '两组有差异'（缺少效应量、CI、第三组与校正）"
}
```

## Skill 做法（SKILL.md 工作流）
```json
{
  "what": "assumption checks -> one-way ANOVA -> Holm pairwise -> effect sizes + CI",
  "assumptions": {
    "normality": {
      "groups": [
        {
          "test": "shapiro-wilk",
          "statistic": 0.977698549796646,
          "p_value": 0.4595131499174534,
          "conclusion": "normal"
        },
        {
          "test": "shapiro-wilk",
          "statistic": 0.9778356785897521,
          "p_value": 0.4647370359250263,
          "conclusion": "normal"
        },
        {
          "test": "shapiro-wilk",
          "statistic": 0.971179397111026,
          "p_value": 0.25831474614079086,
          "conclusion": "normal"
        }
      ]
    },
    "homoscedasticity": {
      "test": "levene",
      "statistic": 6.35272002048269,
      "p_value": 0.0022585277836218586,
      "conclusion": "unequal_var",
      "bartlett": {
        "statistic": 16.005701874401502,
        "p_value": 0.0003345076070163035,
        "conclusion": "unequal_var"
      }
    }
  },
  "omnibus": {
    "test": "welch_anova",
    "statistic": 138.90828526893796,
    "df": [
      2,
      92.21114532045739
    ],
    "p_value": 1.5050589627451774e-28
  },
  "eta_squared": {
    "name": "eta_squared",
    "value": 0.6187057307384857,
    "ci_low": 0.541704218208749,
    "ci_high": 0.6978066895769047,
    "ci_method": "within-group bootstrap percentile",
    "ci_level": 0.95,
    "interpretation": "proportion of total variance explained by group"
  },
  "pairwise": [
    {
      "pair": [
        "setosa",
        "versicolor"
      ],
      "p_raw": 8.985235037487079e-18,
      "hedges_g": -2.0880525175493885,
      "ci": [
        -2.575291118508463,
        -1.600813916590314
      ],
      "p_holm": 1.7970470074974158e-17
    },
    {
      "pair": [
        "setosa",
        "virginica"
      ],
      "p_raw": 6.892546060674059e-28,
      "hedges_g": -3.0536286333456824,
      "ci": [
        -3.6304818307597726,
        -2.476775435931592
      ],
      "p_holm": 2.0677638182022178e-27
    },
    {
      "pair": [
        "versicolor",
        "virginica"
      ],
      "p_raw": 1.7248563024547942e-07,
      "hedges_g": -1.117194946686078,
      "ci": [
        -1.5386584100118268,
        -0.6957314833603292
      ],
      "p_holm": 1.7248563024547942e-07
    }
  ],
  "interpretation": "三组 sepal length 差异有统计意义（welch_anova p=1.51e-28），η²=0.619；两两比较经 Holm 校正后 setosa 与其余两组的差异均显著，且效应量大（Hedges' g 绝对值 > 3）。结论附带效应量与 95% CI，区分统计显著与实际意义。"
}
```

## 差异要点

| 环节 | 基础做法 | Skill 做法 |
|---|---|---|
| 组数处理 | 只取两组做 t 检验，静默丢掉第三组 | 三组一起分析（one-way ANOVA） |
| 假设检验 | 无 | Shapiro-Wilk 正态性 + Levene 方差齐性，据结果选检验 |
| 效应量 | 无 | η²（整体）+ Hedges' g 与 95% CI（两两） |
| 多重比较 | 无 | Holm-Bonferroni 校正 |
| 结论 | 只有 p 值 | p + 效应量 + CI + 方向 + 解释 |