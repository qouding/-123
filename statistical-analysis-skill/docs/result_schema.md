# result.json 字段说明与填写示例

`result.json` 是本 Skill 的结构化交付物，放在 `/app/output/result.json`。它必须：
1. 包含 `case_id`；
2. 包含 `/input/case.json` 中声明的**全部 `output_contract` 字段**（字段名以契约为准）；
3. 数值用 JSON 数字，缺失信息写 `null`，不编造；
4. 有效数字与原始数据精度一致，单位与字段口径一致。

## 1. 默认字段说明

| 字段 | 类型 | 含义 |
|---|---|---|
| `case_id` | string | 案例标识 |
| `status` | string | `ok` / `partial` / `failed` |
| `input` | object | 数据来源、原始行列数 |
| `data_dictionary` | array | 每字段的名称、类型、单位、角色、缺失数 |
| `cleaning` | object | 缺失/异常/重复的处理规则、行数与理由 |
| `descriptive` | object | 连续/分类变量的描述统计 |
| `assumptions` | object | 正态性、方差齐性、独立性、设计结构 |
| `inference` | object | 检验名、统计量、自由度、p 值（原始与校正后）、两两比较 |
| `effect_size` | object | 效应量名、值、CI、方向、解释 |
| `confidence_intervals` | object | 关键估计的区间 |
| `interpretation` | string | 结论表述 |
| `figures` | array | 图表文件相对路径 |
| `code` | object | 脚本、随机种子、环境版本 |
| `uncertainty` | array | 剩余不确定性、待人工确认项 |
| `anomalies` | array | 异常、失败、无法解释项 |

## 2. 填写规则

- **缺失信息**：写 `null` 或空数组，并在 `anomalies`/`uncertainty` 说明「材料缺失，无法判断」。
- **部分结果**：`status=partial`，在 `uncertainty` 列出未完成项与局限；不要把 partial 伪装成完整结果。
- **失败**：`status=failed`，在 `anomalies` 写明失败原因（如数据库连接失败、字段不存在），不编造数据。
- **图表/脚本/清洗表**：作为独立文件放 `/app/output/`，在 `figures`/`code.scripts` 给出相对路径。

## 3. 示例（示意，非正式案例结果）

```json
{
  "case_id": "demo-iris",
  "status": "ok",
  "input": {"source": "data.db", "table": "iris", "n_rows_raw": 150, "n_cols": 5},
  "data_dictionary": [
    {"name": "sepal_length", "dtype_raw": "float64", "dtype_final": "float64", "unit": "cm", "role": "outcome", "missing": 0, "notes": ""},
    {"name": "species", "dtype_raw": "object", "dtype_final": "category", "unit": "none", "role": "group", "missing": 0, "notes": "three levels"}
  ],
  "cleaning": {
    "missing": {"n_rows": 150, "per_column": {"sepal_length": 0}, "method": "complete_case", "rows_removed": 0, "justification": "no missing values in this column"},
    "outliers": {"method": "iqr+mad", "detected": [], "action": "keep", "justification": "no values outside fences"},
    "duplicates": {"exact": 0, "removed": 0, "justification": "no exact duplicate rows"},
    "n_rows_final": 150
  },
  "descriptive": {
    "sepal_length": {"n": 150, "mean": 5.843, "sd": 0.828, "median": 5.80, "iqr": 1.30, "min": 4.3, "max": 7.9}
  },
  "assumptions": {
    "normality": {"groups": [{"test": "shapiro-wilk", "p_value": 0.876, "conclusion": "normal"}]},
    "homoscedasticity": {"test": "levene", "p_value": 0.532, "conclusion": "equal_var"},
    "independence": "independent samples per study design",
    "design": "independent, three groups"
  },
  "inference": {
    "test": "one_way_anova",
    "statistic": 119.26,
    "df": [2, 147],
    "p_value": 1.67e-31,
    "p_adjusted": null,
    "multiple_comparison_correction": "none (omnibus only)"
  },
  "effect_size": {"name": "eta_squared", "value": 0.6187, "ci_low": null, "ci_high": null, "direction": null, "interpretation": "species explains 61.9% of variance in sepal length"},
  "confidence_intervals": {"sepal_length_mean": [5.71, 5.98]},
  "interpretation": "三组间 sepal_length 存在差异，且效应量大（η²=0.62）；建议结合两两比较与 Bonferroni 校正确认具体差异方向。",
  "figures": ["fig_sepal_length_by_species.png", "fig_sepal_length_dist.png"],
  "code": {"scripts": ["scripts/analyze.py", "scripts/stats_lib.py"], "seed": 0, "environment": {"python": "3.12", "numpy": "2.3", "pandas": "2.3"}},
  "uncertainty": ["两两比较的效应量与 CI 需进一步补充"],
  "anomalies": []
}
```

> 以上数字为**示意示例**，用于说明字段结构，不是任何正式案例的结果。
