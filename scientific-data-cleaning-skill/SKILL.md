---
name: scientific-data-cleaning
description: >-
  科研数据清洗与质量报告。当任务涉及科研/实验数据表的缺失值、异常值、重复记录、
  格式与单位转换、编码乱码修复、数据字典核对或数据质量报告时使用；尤其适用于带
  数据字典与清洗工单、需要逐字段可复核可复跑的固定案例。不适用于统计建模与假设检验、
  实验方案设计或论文写作。
---

# 科研数据清洗与质量报告（scientific-data-cleaning）

本 Skill 教 Agent 把一份"脏"科研数据表，按数据字典与清洗工单，清洗成可复核、可复跑的结果，并给出与结果表数字一致的质量报告。**核心方法：Agent 只做语义判断（读字典/工单 → 写 rules.json），机械清洗全部交给自带脚本 `clean_case.py`。**

---

## 1. 触发与边界

- **触发**：清洗/标准化/核对科研数据表；处理缺失、异常、重复、单位/格式、编码乱码、质量报告。
- **适用**：带数据字典、字段语义、单位/QC 规则、清洗工单的结构化表格案例（含已发表聚合表转写）。
- **不负责**：统计建模与假设检验、出版级图表、数据库运维、实验方案设计、论文写作。工单要求时只做最小必要并注明。

## 2. 不可违反的原则（每条都做，违反即未完成）

1. **先读后动**：先读 `/input/case.json`、`task.md`、数据字典、QC 规则、真实数据，再写任何代码/规则。
2. **以字典/工单为准**：字段语义、单位、QC 上下限、主键、清洗顺序，以数据字典与工单为事实依据；材料里若有原论文/参考文献，可作为**核对来源**，但仅当工单明确要求时使用，不据此无条件改值。
3. **原始只读、永不覆盖**：脚本自动快照到 `/app/work/raw/`；任何情况下不改 `/input/` 或原文件。
4. **不填补、不推断**：缺失/无效源值一律不填补、不插值、不算总体统计；只分类标记。
5. **逐条可溯源**：每条改动进 `change_log.csv`（原始值→规则→动作→结果→依据）。
6. **报告可复算**：质量报告每个数字由清洗表复算；脚本自带自检。
7. **诚实报告**：缺失/异常/失败/单位不明/无法解释，如实写；部分完成标 `partial`，绝不编数据。

## 3. 快速工作流（省预算，照此执行）

1. **读输入**：`/input/case.json`（提取 `case_id`、材料路径、`output_contract`、`task_md`）+ `task.md` + 数据字典 + QC 规则 + 数据表。
2. **写清洗计划** `rules.json`（放 `/app/work/rules.json`），内容见 §4。这是唯一需要你动脑的步骤。
3. **跑流水线**：
   ```bash
   cp /skills/weekly-skill/scripts/*.py /app/work/ 2>/dev/null || true
   cd /app/work && python3 clean_case.py --input /input --work /app/work \
       --output /app/output --rules /app/work/rules.json
   ```
   （脚本不存在时，按 §4/§5 手写等价 pandas 代码，规则不变。）
4. **核对输出**：检查 `/app/output/result.json` 的 `status`、`summary.report_consistent`、以及 `output_contract` 字段是否齐全；检查 `quality_report.md` 与 `cleaned_data.csv`。
5. **补漏**：脚本没覆盖到的语义动作（罕见），手工补并写进 `changes`/`notes`；重跑脚本保持幂等。

## 4. 怎么写 rules.json（语义判断 → 清洗计划）

```json
{
  "table_file": "data.csv",
  "target_units": {"ALT": "U/L", "CRP": "mg/L"},
  "qc_limits": {"ALT": {"lo": 0, "hi": 1000}},
  "primary_keys": ["subject_id", "timepoint"],
  "anomaly_action": "flag",
  "missing_tokens": {"not_detected": ["未检出"], "below_limit": ["<LOD"]},
  "encoding_fixes": {"Ã¼": "ü"},
  "drop_columns": [],
  "keep": "first"
}
```

- `table_file`：主数据表（相对 `/input/materials` 或绝对路径）。
- `target_units`：字典声明的目标单位；只对"能解析出数值+单位"的单元格换算，可逆、留映射；`<0.01` 等低于检出限与缺失哨兵**不动**。
- `qc_limits`：字典/QC 规则的物理上下限；`anomaly_action` 默认 `flag`（只标记），`drop`/`winsorize` 仅在工单明确要求时用。
- `primary_keys`：字典声明的真实主键（样品号/时间戳/受试者标识等），组合去重；近似键（大小写/空白/全角）脚本自动归一。
- `missing_tokens` / `encoding_fixes`：仅在字典声明了额外哨兵/乱码写法时覆盖默认值。
- 字典里"单位不明、主键未声明、QC 上限缺失"的字段：**不要猜**，留空并在结果里注明。
- `source_table`（可选，仅工单要求核对原论文时）：指向从论文抽取的金标准表，脚本按其逐格对照并修复不一致项；**默认不写、不启用**。

### 4.1 结果产出模块（按工单要求启用，默认关闭）

- `"statistics": true`：生成 `statistics.json`——**仅描述性统计**（计数/均值/中位数/标准差/极值，逐数值列），**不做推断统计、不推断总体**。
- `"chart": {"column": "ALT", "kind": "histogram|bar", "bins": 10}`：生成一个简单图（非出版级）。分布用 `histogram`，分类用 `bar`。
- `"sql": "SELECT ..."`：材料里有 `.db/.sqlite` 且工单要求查询时，执行**只读最小查询**，写 `query_result.csv` + `query.sql`；无查询要求则不执行。

## 5. 五类处理判定要点（写 rules.json 时的判断依据）

| 类 | 判定 | 动作 |
|-|-|-|
| 缺失值 | 区分 **未检测**(ND/未检出)、**低于检出限**(<0.01/<LOD)、**录入缺失**(空/NA/-999)、**真值 0** | 只分类标记（`_missing_kind` 列），**不填补**；0 不是缺失 |
| 异常值 | 先查 QC 上下限，再 IQR/MAD 辅助诊断 | 默认只标记；保留/剔除/盖帽都写理由 |
| 重复 | 真实主键 + 近似键归一（大小写/空白/全角/单位写法） | 保留信息最完整/字典指定的一条，其余标 `drop_duplicate` 留快照 |
| 格式/单位 | 科学计数法、千分位、全角数字、`−`(U+2212) 减号 | 换算可逆、用 Decimal 保精度、留映射表；不静默丢精度 |
| 编码 | 嗅探编码(UTF-8/BOM/GB18030/GBK/Latin-1)，修 mojibake（`Î¼g→μg` 等） | 修复后用字典合法 token 验证；无法确定标 `unresolved_encoding` 不猜测 |

## 6. 输出与契约

脚本产出到 `/app/output/`：`cleaned_data.csv`、`change_log.csv`、`rules_applied.json`、`quality_report.md`、`statistics.json`、`figures/`、`query_result.csv`、`raw_manifest.json`、`run.log`、`result.json`。

- `result.json` 必含 `case_id` 与 `output_contract` **每一个**字段（脚本自动逐字满足），并**内联**字段级统计与变更汇总（不只外链文件）。
- `status` 三选一：`success`/`partial`/`failed`；脚本用"报告复算一致"判定 success。
- 路径必须真实存在；不存在不写。

## 7. 异常与边界

空表/全列缺失/乱码无法确定/单位不明/主键冲突/文件损坏/权限不足 → 保留原值或原文件，标 `partial`/`failed`，报告与 `result.json` 说明；不猜测、不覆盖、不编数据。

## 8. 预算提示

执行预算约 64 次请求 / 900 秒 / 每次 16k token。**把回合花在"读字典 + 写 rules.json"上，其余交给脚本**；一次读全材料、一次写对 rules、一次跑脚本；每步落盘，尽早写出可交付的 `result.json`。

## 9. 随附资源

- `scripts/clean_case.py`：一键流水线（读 case.json → 快照 → 清洗 → 报告 → result.json + 自检）。
- `scripts/sci_clean.py`：工具库（编码嗅探/乱码修复/缺失分类/数值解析/单位换算/去重/报告自检）。
- `scripts/pdf_extract.py`：**可选**——原论文 PDF → 文本/页面图，仅当工单要求核对原论文时用。
- `references/`：数据字典、规则表、变更日志、质量报告、编码乱码、单位换算六份规范/模板。
- `examples/example-input.md`：最小调用示例（示意，非正式案例结果）。
