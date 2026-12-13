# 最小调用示例

> **说明**：以下输入与输出均为**示意示例**，用于说明 Skill 的调用方式与输出结构，**不是任何正式案例的结果**。正式案例由平台在评测时提供。

## 输入

`/input/case.json` 给出数据位置、字段语义与任务要求，例如：

```json
{
  "case_id": "demo",
  "data": {"db": "/input/data.db", "table": "measurements"},
  "outcome": ["concentration"],
  "group": "treatment",
  "design": "independent",
  "task": "compare_groups",
  "output_contract": ["case_id", "status", "descriptive", "assumptions", "inference", "effect_size", "confidence_intervals", "interpretation"]
}
```

## 调用

按 `SKILL.md` 第 3 节流程执行，可直接用参考脚本：

```bash
python scripts/analyze.py --config /input/case.json --out /app/output --seed 0
```

或将 `scripts/stats_lib.py` 的纯函数按需组合（当任务要求与参考驱动不同时）。核心调用示例：

```python
import stats_lib as SL
import numpy as np

g1 = np.array([10.1, 9.8, 10.4, 11.0, 9.9])
g2 = np.array([12.2, 12.5, 11.8, 12.9, 12.1])

norm = {"groups": [SL.check_normality(g1), SL.check_normality(g2)]}
homo = SL.check_homoscedasticity([g1, g2])
test = SL.select_test([g1, g2], paired=False, normality=norm, homoscedasticity=homo)  # -> "welch_t" or "student_t"
res = SL.ttest_two(g1, g2, equal_var=(homo["conclusion"] == "equal_var"))
effect = SL.cohens_d(g1, g2)
```

## 示意输出（`/app/output/result.json`，节选）

```json
{
  "case_id": "demo",
  "status": "ok",
  "cleaning": {
    "missing": {"n_rows": 10, "per_column": {"concentration": 0}, "rows_removed": 0, "justification": "no missing values"},
    "outliers": {"method": "iqr+mad", "detected": [], "action": "keep"},
    "duplicates": {"exact": 0, "removed": 0}
  },
  "assumptions": {
    "normality": {"groups": [{"test": "shapiro-wilk", "p_value": 0.84, "conclusion": "normal"}]},
    "homoscedasticity": {"test": "levene", "p_value": 0.62, "conclusion": "equal_var"},
    "design": "independent, two groups"
  },
  "inference": {"test": "student_t", "statistic": -8.94, "df": 8, "p_value": 1.9e-5},
  "effect_size": {"name": "hedges_g", "value": -5.34, "ci_low": -8.21, "ci_high": -2.39, "direction": "group1_minus_group2"},
  "confidence_intervals": {"mean_difference": [-2.83, -1.71]},
  "interpretation": "treatment 组 concentration 高于对照，差异大（Hedges' g≈-5.3，95% CI 不含 0），与检验结论一致。"
}
```

> 以上数字为**示意示例**，不冒充正式案例结果。
