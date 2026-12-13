# 补充工作示例（示意，非正式案例结果）

> 以下输入与输出均为**示意示例**，说明不同任务类型（相关、分类关联、配对比较）的调用方式与输出结构，**不是平台固定案例的正式结果**。

## 示例 A：相关性分析（类似 Concrete 成分—强度）

**输入** `case.json`：
```json
{
  "case_id": "demo-correlation",
  "data": {"db": "/input/concrete.db", "table": "concrete"},
  "outcome": ["cement", "water", "strength"],
  "task": "correlate"
}
```

**核心输出**（节选）：
```json
{
  "inference": {
    "test": "correlation",
    "comparisons": [
      {"pair": ["cement", "strength"],
       "inference": {"test": "pearson_correlation", "statistic": 0.498, "n": 1030, "p_value": 1.2e-64},
       "ci": {"ci_low": 0.45, "ci_high": 0.54, "method": "fisher_z"},
       "effect_size": {"name": "pearson_r", "value": 0.498}}
    ]
  },
  "effect_size": {"name": "pearson_r", "per_outcome": {"cement-strength": {"name": "pearson_r", "value": 0.498}}},
  "confidence_intervals": {"cement-strength": [0.45, 0.54]},
  "interpretation": "cement 与 strength 呈中等正相关（r=0.50, 95% CI [0.45,0.54]）。"
}
```

## 示例 B：分类变量关联（χ² / Fisher）

**输入**：两个分类变量（如「处理组 × 是否缓解」），构成 2×2 列联表。

**核心输出**（节选）：
```json
{
  "inference": {"test": "chi_square", "statistic": 8.12, "df": 1, "p_value": 0.0044},
  "effect_size": {"name": "cramers_v", "value": 0.32, "interpretation": "中等关联强度"}
}
```

## 示例 C：配对比较（处理前后）

**输入** `case.json`：
```json
{
  "case_id": "demo-paired",
  "data": "paired.csv",
  "outcome": ["score"],
  "group": "time",
  "design": "paired"
}
```

**核心输出**（节选）：
```json
{
  "assumptions": {"normality": {"groups": [{"test": "shapiro-wilk", "p_value": 0.31, "conclusion": "normal"}]}},
  "inference": {"test": "paired_t", "statistic": -3.42, "df": 19, "p_value": 0.0029},
  "effect_size": {"name": "cohens_dz", "value": -0.77, "ci_low": -1.28, "ci_high": -0.25, "direction": "post_minus_pre"}
}
```

> 以上数字为**示意示例**，不冒充正式案例结果。
