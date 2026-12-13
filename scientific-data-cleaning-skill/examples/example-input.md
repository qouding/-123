# 最小调用示例（示意，非正式案例结果）

> 本文件是**示意**，用于说明接口与完整使用流程，不冒充任何正式案例结果。

## 输入

假设 `/input/case.json` 为：

```json
{
  "case_id": "CASE-DEMO-000",
  "materials": {
    "dictionary": "/input/materials/dictionary.csv",
    "table": "/input/materials/table.csv",
    "qc_rules": "/input/materials/qc_rules.json"
  },
  "task_md": "/input/task.md",
  "output_contract": ["cleaned_table", "quality_report", "change_log", "rules", "summary"]
}
```

`task.md`（工单，示意）要求：统一浓度单位为 `μg/mL`；把 `ND` 标为未检测；按 `subject_id + timepoint` 去重；生成质量报告。

## 调用方式

1. 读 `/input/case.json` 提取 `case_id`、材料路径、`output_contract`、`task_md`。
2. 读工单与字典；快照原始文件到 `/app/work/raw/`。
3. 用 `scripts/sci_clean.py` 读表、修复乱码、分类缺失、统一单位、主键去重，产出清洗表与变更日志。
4. 生成质量报告并用 `assert_report_consistent()` 自检。
5. 写 `/app/output/result.json`，含 `case_id` 与 `output_contract` 五个字段。

## 示意输出（result.json 片段）

```json
{
  "case_id": "CASE-DEMO-000",
  "status": "success",
  "cleaned_table": "cleaned_data.csv",
  "quality_report": "quality_report.md",
  "change_log": "change_log.csv",
  "rules": "rules.json",
  "summary": {
    "n_rows_raw": 120,
    "n_rows_clean": 118,
    "n_duplicate_groups": 2,
    "n_unit_conversions": 5,
    "n_not_detected": 3,
    "n_below_limit": 2
  }
}
```

> 说明：正式案例以平台提供的 `/input/case.json` 与实际材料为准，`output_contract` 字段可能不同，按 §7 逐字满足。
