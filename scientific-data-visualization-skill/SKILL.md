---
name: scientific-publication-visualization
description: >-
  Use when research tables or SQLite data must become complete, reproducible,
  publication-ready figures. Provides deterministic CSV/TSV/SQLite plotting for
  histograms, scatter plots, grouped distributions, group means with declared
  error bars and correlation heatmaps; exports PDF/SVG/300-dpi PNG, captions,
  statistics, plot data and reproduction files; strictly checks output_contract
  fields and every declared deliverable. Never writes prepared answers.
---

# 科研数据可视化：完整、正确、可复跑的图件交付

本 Skill 只解决一个问题：**把给定科研数据做成任务要求的全部图件与结果，使每个数值可溯源、每张图可直接检查、每次运行可复现。** 它不提供“建议画柱状图”的文字答案，也不提交任何正式案例的预制结果。

## 0. 铁律与路径

- 输入文件永不修改；缺失、零、不适用分别记录，不能互相替代。
- **相同测量行默认保留**。只有任务书或数据字典明确给出重复判定规则时才去重。
- 未检验写 `not_tested`，不能写 `ns`；`ns` 只用于已完成检验且不显著。
- 不自动补值、不静默删异常、不编造单位或统计结论。
- `result.json` 保留原始 `case_id` 和全部 `output_contract` 字段；`status=ok|partial|failed` 必须诚实。
- 所有最终结果和可复核证据交付到 `/app/output`；中间文件放 `/app/work`。

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
mkdir -p /app/work /app/output/evidence
```

## 1. 核心流程：先落盘，再完整交付

### 第 1 步：读取实际任务并立即写出部分结果

```bash
python "$SKILL_DIR/scripts/contract.py" extract --case /input/case.json
python "$SKILL_DIR/scripts/contract.py" init --case /input/case.json --out /app/output/result.json
```

实际读取 `/input/case.json`、`/input/task.md`、数据字典、`environment/resources.yaml` 和真实数据文件。列名不是字段语义的证据。

建立任务覆盖清单，逐项列出：

1. `task.md` 要求的分析、筛选、统计和面板；
2. `case.json` 的每个 `deliverables` 文件及其精确名称；
3. `output_contract` 的每个字段、嵌套字段和类型。

**完成全部清单才是目标。** 预算不足时保留当前成果并标为 `partial`，不能用“一张图”冒充完整交付。

### 第 2 步：审计数据口径，默认不删行

```bash
python "$SKILL_DIR/scripts/data_audit.py" --input <数据文件> --out /app/output/evidence/audit.json \
    --cleaned /app/work/analysis_table.csv --changelog /app/output/evidence/change-log.csv
# SQLite 加 --table <表名>
```

默认 `duplicate_policy=retain`，`analysis_table.csv` 保留所有原始行。只有明确授权时才追加 `--deduplicate`；变更日志会保存被删行的完整原值。若采用其他清洗规则，必须在 `change_records` 中写明规则、前后值和影响。

审计至少确认：行列数、字段类型、缺失 token、零计数、重复行、1.5×IQR 异常值、类别基数。异常值只标记，不自动删除。

### 第 3 步：根据任务选择图型与变量映射

| 数据结构 × 目的 | 推荐 `render_figure.py --kind` | 避免 |
|---|---|---|
| 连续变量分布 | `histogram` | 饼图、把连续值当无序类别 |
| 连续 × 连续关系 | `scatter`，必要时 `--regression` | 用柱图破坏配对关系 |
| 类别 × 连续分布 | `box` 或 `violin`，保留原始点 | 只画均值掩盖分布 |
| 类别 × 连续均值比较 | `bar --error sd|sem|ci95` | 饼图、未声明误差线 |
| 多变量相关 | `heatmap --method pearson|spearman` | 无范围说明的颜色映射 |

选型必须同时记录推荐理由和被排除图型的原因。类别过多时分面、筛选或合并，并说明规则；不要硬塞进单面板。PCA、模型拟合、显著性检验不是默认步骤，只有任务明确要求时才做。

### 第 4 步：一次命令生成图件及全部证据

```bash
python "$SKILL_DIR/scripts/render_figure.py" \
    --data /app/work/analysis_table.csv --kind box \
    --x <类别列> --y <数值列> --y-unit <单位> \
    --out /app/output/<图件基名>
```

每个 `<图件基名>` 自动生成：

- `<基名>.pdf/.svg/.png`：矢量图及 ≥300 dpi 位图；
- `<基名>.caption.txt`：独立可读图注；
- `<基名>.stats.json`：输入行数、实际绘图行数、排除原因、统计量和软件版本；
- `<基名>.plot_data.csv`：实际用于绘图的行与值；
- `<基名>.manifest.json`：变量、单位、颜色、误差线、显著性和色标口径；
- `<基名>.reproduce.json` 与 `<基名>.plot.py`：复现配置和可执行绘图入口；
- `<基名>.qa.json`：真实导出文件及分辨率检查。

常用接口：

```bash
# 分布
python "$SKILL_DIR/scripts/render_figure.py" --data <表> --kind histogram \
    --column <数值列> --x-unit <单位> --out /app/output/distribution
# 分组均值，SD 误差线并叠加原始点
python "$SKILL_DIR/scripts/render_figure.py" --data <表> --kind bar \
    --x <类别列> --y <数值列> --error sd --out /app/output/group_means
# 相关矩阵
python "$SKILL_DIR/scripts/render_figure.py" --data <表> --kind heatmap \
    --columns <列1,列2,列3> --method pearson --out /app/output/correlation
```

需要显著性或其他统计时，显式调用：

```bash
python "$SKILL_DIR/scripts/stats_helper.py" summarize --data /app/work/analysis_table.csv \
    --column <数值列> --group <类别列> --test none --out /app/output/evidence/stats.json
# 只有任务要求且设计适用时，才将 --test none 改为 welch/student/mannwhitney/kruskal
```

p 值必须配效应量和区间；多组 omnibus 检验不能自动生成未校正的两两显著性标记。

### 第 5 步：补齐全部交付物并更新 result.json

- 将清洗表、统计表、查询结果和其他 deliverables 写到 `case.json` 指定的精确路径。
- 将最终审计、变更日志、额外统计和版本信息放入 `/app/output/evidence/`。
- 图件、绘图代码、图注和统计数据必须留在 `/app/output`，不能只留在 `/app/work`。
- 每完成一个交付物就更新 `/app/output/result.json`；`sources` 指向真实输入，`evidence_map` 指向具体文件与行列/面板。
- 若某项未完成，在 `limitations` 和 `uncertainty` 中写明缺项及原因，`status=partial`。

### 第 6 步：严格验收并做目标尺寸目检

```bash
python "$SKILL_DIR/scripts/contract.py" verify \
    --case /input/case.json --result /app/output/result.json --output-dir /app/output
```

`verify` 检查嵌套契约、数组元素、字段类型、枚举，以及所有 deliverables 的存在性、非空和基本格式。任何失败都要修复或转为诚实的 `partial`。

最后在目标物理尺寸检查 PNG：文字不重叠、图例不遮挡数据、刻度与单位可读、灰度下系列可区分、中文无乱码。自动 QA 通过不等于完成目检。

## 2. 图件规范

- 比较量级优先位置与长度，不用角度或面积夸大差异；时间序列用折线而非并列柱。
- 柱状图包含零基线；确需截断时在图注声明。对数轴在标目和图注中明确写出。
- 颜色使用 Okabe-Ito；分组散点同时用形状编码，不能只依赖颜色。
- 坐标轴标目包含变量名与已知单位；图例说明系列，色标说明范围和统计量。
- 误差线必须写明 SD、SEM 或 95% CI 及各组 n；n<2 不估计离散度。
- 单栏约 88–89 mm、双栏约 180 mm；最终字号通常 ≥7 pt，线宽 ≥0.5 pt。
- 多面板按 (a)(b)(c) 编号；直接比较的面板保持同刻度、同单位、同配色。

## 3. 异常处理

- 字段缺失、SQLite 表不存在、无数值可画、类别超过上限：工具返回非零并说明原因；不得改用臆测字段。
- 缺失组标签、非数值和非有限值：在统计文件中报告排除数量，不静默丢弃。
- 字体、权限或导出失败：保留已生成文件，记录失败步骤和缺失格式。
- 自检脚本只验证工具行为，不能替代正式案例的正确性判断。

## 4. 最小调用示例（合成，非正式答案）

`examples/` 使用合成 case id `SYNTHETIC-EXAMPLE-0001`。每组三个原始重复测量，催化剂量为空，正确结果写 `not reported`，不估计缺失值。

```bash
SKILL_DIR=/skills/weekly-skill
bash "$SKILL_DIR/examples/run_demo.sh" /tmp/visualization-demo
python "$SKILL_DIR/scripts/contract.py" verify \
    --case "$SKILL_DIR/examples/case.json" \
    --result /tmp/visualization-demo/result.json \
    --output-dir /tmp/visualization-demo
```

该示例真实生成图件、统计、图注和 CSV；生成物是接口演示，不是正式案例结果。示意 JSON/图注见 `examples/sample-output/`。

## 5. 资源与依赖

| 资源 | 用途 |
|---|---|
| `scripts/render_figure.py` | 六类真实图件及图注、统计、绘图数据、复现和 QA 一体化生成 |
| `scripts/contract.py` | 初始化 partial 结果、生成骨架、递归校验契约和 deliverables |
| `scripts/data_audit.py` | 数据审计；默认保留重复测量，显式授权才去重 |
| `scripts/stats_helper.py` | 描述统计、排除台账及显式请求的假设检验 |
| `scripts/vizlib.py` | 配色、样式、尺寸、导出、图注和坐标轴 helper |
| `scripts/figure_contract.py` | 自定义图件的 manifest 完整性及声明值核对 |
| `scripts/figure_qa.py` | 自定义图件导出后的文件、分辨率、字体和占位符检查 |
| `scripts/gain_check.py` | 可选弱溯源启发式；不作为质量或分数的替代证据 |
| `tests/self_test.py` | 确定性自测与负例对照 |
| `templates/`、`examples/` | 空白/合成模板与可运行接口示例 |

运行环境：Python 3.10+；`numpy`、`pandas`、`matplotlib`、`scipy` 由平台 `scientific-python` 工具链提供。`contract.py`、`figure_contract.py`、`gain_check.py` 仅使用标准库；`figure_qa.py` 复用 `vizlib.py` 的图像几何 helper。无网络、无额外安装、无个人文件依赖。

维护后运行：

```bash
PYTHONDONTWRITEBYTECODE=1 python "$SKILL_DIR/tests/self_test.py"
bash "$SKILL_DIR/examples/run_demo.sh" /tmp/visualization-demo
```
