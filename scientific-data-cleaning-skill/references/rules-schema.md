# 规则表（rules.json）规范

分两层：

- **输入清洗计划（input plan）**：Agent 依据数据字典与工单写出的 `rules.json`，`clean_case.py` 据此执行。本文件开头先定义它。
- **输出应用记录（applied rules）**：脚本生成 `rules_applied.json`，记录实际应用的动作与依据，供复核。

## 输入清洗计划（input plan）Schema

```json
{
  "table_file": "data.csv",
  "target_units": {"ALT": "U/L", "CRP": "mg/L"},
  "qc_limits": {"ALT": {"lo": 0, "hi": 1000}},
  "primary_keys": ["subject_id", "timepoint"],
  "anomaly_action": "flag",
  "missing_tokens": {"not_detected": ["未检出"], "below_limit": ["<LOD"], "missing": ["-"]},
  "encoding_fixes": {"Ã¼": "ü"},
  "drop_columns": [],
  "keep": "first"
}
```

| 键 | 含义 |
|-|-|
| `table_file` | 转写数据表路径（相对 `/input/materials` 或绝对） |
| `source_table` | （可选，仅工单要求核对原论文时）从原论文抽取的金标准表路径；默认不写 |
| `target_units` | 字段 → 目标单位（字典声明） |
| `qc_limits` | 字段 → `{lo, hi}` 物理/QC 上下限 |
| `primary_keys` | 真实主键列组合 |
| `anomaly_action` | `flag`（默认，只标记）/ `drop` / `winsorize` |
| `missing_tokens` | 额外缺失哨兵（按字典声明，覆盖默认） |
| `encoding_fixes` | 额外乱码映射 |
| `drop_columns` | 待删除列 |
| `keep` | 去重保留策略 `first`/`last` |
| `statistics` | `true` 时生成描述性统计（只描述样本，不推断总体） |
| `chart` | `{"column","kind","bins"}` 生成简单图（histogram/bar，非出版级） |
| `sql` | 只读 SQL 查询（仅材料含 .db/.sqlite 且工单要求时） |

## 输出应用记录（applied rules）Schema

```json
{
  "schema_version": "1.0",
  "source": "<字典与工单路径>",
  "generated_at": "<ISO时间>",
  "rules": [
    {
      "rule_id": "R001",
      "field": "ALT",
      "action": "convert_unit | classify_missing | flag_anomaly | repair_encoding | dedup | normalize_format | keep | drop | winsorize | noop",
      "params": { "from_unit": "mg/L", "to_unit": "ug/mL" },
      "evidence": "字典第X条：单位统一为 ug/mL；工单步骤3",
      "n_affected": 12,
      "reason": "……",
      "reversible": true
    }
  ]
}
```

## action 枚举与 params

| action | params（示例） | 说明 |
|-|-|-|
| `classify_missing` | `{"token":"ND","kind":"not_detected"}` | 缺失分类，不填补 |
| `flag_anomaly` | `{"method":"qc_limit","lo":0,"hi":1000}` | 越界/离群标记 |
| `winsorize` | `{"lo":0,"hi":1000}` | 盖帽（工单要求时才做） |
| `keep` / `drop` | `{"keep":"first"}` | 异常/重复保留或剔除 |
| `convert_unit` | `{"from_unit":"mg/L","to_unit":"ug/mL"}` | 单位换算，留映射 |
| `repair_encoding` | `{"from":"Ã¼","to":"ü"}` | 乱码修复 |
| `normalize_format` | `{"to":"YYYY-MM-DD"}` | 日期/数值格式 |
| `dedup` | `{"keys":["subject_id","timepoint"]}` | 主键去重 |
| `noop` | `{}` | 只核验不改动 |

## 硬性要求

- 每条规则必须带 `evidence`（字典/工单条目定位）与 `reason`。
- `n_affected` 必须等于变更日志中该 `rule_id` 的条数（报告可复算）。
- `reversible=false` 的规则（如删除）必须同时落一份快照，保证可回退。
- 规则表本身是 UTF-8 文本，随结果提交。
