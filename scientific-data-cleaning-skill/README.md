# 科研数据清洗与质量报告 Skill

Agentic Science Playground 题目「科研数据清洗与处理」（challenge-a0e888fa）的参赛作品。

一个可被 Agent 加载的 **Skill**：把科研数据表按数据字典与清洗工单，清洗成**可复核、可复跑**的结果，并给出与结果表数字一致的数据质量报告。

## 目录

| 文件 | 说明 |
|-|-|
| [`SKILL.md`](SKILL.md) | **Skill 本体**（入口）：触发条件、总原则、工作流、五类清洗判定、输出契约 |
| [`scripts/clean_case.py`](scripts/clean_case.py) | 一键流水线：读 `case.json` → 快照 → 清洗 → 质量报告 → `result.json` + 自检；可选描述性统计/图表/数据库查询 |
| [`scripts/sci_clean.py`](scripts/sci_clean.py) | 清洗工具库：编码嗅探、乱码修复、缺失分类、单位换算、去重、报告自检 |
| [`references/`](references/) | 数据字典、规则表、变更日志、质量报告、编码乱码、单位换算六份规范/模板 |
| [`examples/example-input.md`](examples/example-input.md) | 最小调用示例（示意） |
| [`SUBMISSION.md`](SUBMISSION.md) | 作品说明（好任务 / 好作品 / 好效果） |

## 怎么用（三步）

1. **读输入**：`/input/case.json`（`case_id`、材料、`output_contract`）、`task.md`、数据字典、QC 规则、数据表。
2. **写清洗计划** `rules.json`（语义判断）：字段目标单位、QC 上下限、主键、缺失哨兵、乱码映射；按工单可选 `statistics` / `chart` / `sql`。
3. **跑流水线**：

```bash
python3 scripts/clean_case.py --input /input --work /app/work \
    --output /app/output --rules /app/work/rules.json
```

产物落在 `/app/output/`：`cleaned_data.csv`、`change_log.csv`、`rules_applied.json`、`quality_report.md`、`statistics.json`、`figures/`、`query_result.csv`、`raw_manifest.json`、`run.log`、`result.json`。

## 核心原则

- 先读字典/工单，后碰数据；原始数据只读、永不覆盖。
- 缺失/无效源值**不填补、不推断**，只分类标记（未检测 / 低于检出限 / 录入缺失 / 真值 0）。
- 每条改动进变更日志（原始值 → 规则 → 动作 → 结果 → 依据），可溯源、可逆。
- 质量报告每个数字由清洗表复算一致，`result.json` 逐字满足 `output_contract` 字段 + `case_id`。
- 统计只做**描述性**，不做推断统计、不推断总体。
