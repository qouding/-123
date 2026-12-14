---
name: scientific-publication-visualization
description: >-
  Use when research tables or SQLite data must become complete, reproducible,
  publication-ready figures. A plan-driven runner audits real inputs, generates
  histograms, scatter plots, grouped distributions, group means and correlation
  heatmaps, writes tables and read-only query results, independently rechecks
  source-to-figure values, exports PDF/SVG/300-dpi PNG with captions and
  reproduction files, and verifies every output_contract field and deliverable.
  Never writes prepared answers.
---

# 科研数据可视化：完整、正确、可复跑的案例交付

本 Skill 只解决一个问题：**把给定科研数据做成任务要求的全部图件与结果，使每个数值可溯源、每张图可检查、每次运行可复现。** 不提供绘图建议代替真实图件，不包含正式案例的预制结果。

## 0. 铁律

- 实际读取 `/input/case.json`、`task.md`、数据字典、资源清单和数据文件；不能凭列名或领域标签臆断内容。
- 输入文件永不修改；缺失、零、不适用分别记录。
- **相同测量行默认保留**。只有任务书或数据字典明确给出规则时才去重，并记录授权依据和原始行值。
- 未检验写 `not_tested`，不能写 `ns`；p 值必须配效应量与区间。
- 不自动补值、不静默删异常、不编造单位、统计量或软件状态。
- 最终结果和可复核证据进入 `/app/output`；中间文件放 `/app/work`。
- `result.json` 保留原始 `case_id` 和全部 `output_contract` 字段，`status=ok|partial|failed` 必须诚实。

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
```

## 1. 统一入口：计划 → 执行 → 独立复核 → 目检收尾

### 第 1 步：建立任务覆盖清单和执行计划

先逐项列出：

1. `task.md` 要求的分析、筛选、统计、查询和面板；
2. `case.json` 的每个 `deliverables` 文件及精确名称；
3. `output_contract` 的每个字段、嵌套字段和类型。

复制 `templates/case-plan.json` 到 `/app/work/case_plan.json`，根据真实任务和数据填写：

- `figures`：每张图的输入、类型、变量、单位、误差线和输出基名；
- `tables`：分组统计表或原样分析表；
- `queries`：只读 SQLite SELECT/WITH 查询；
- `result`：契约要求的结果、证据定位、限制和置信度；
- `visual_review`：初始必须为 `passed=false`。

**完成全部清单才是目标。** 一张图只能是失败降级，不能冒充完整交付。

### 第 2 步：一次运行生成全部产物

```bash
python "$SKILL_DIR/scripts/run_case.py" \
  --case /input/case.json --plan /app/work/case_plan.json \
  --output /app/output --work /app/work
```

`run_case.py` 自动完成：

1. 立即写出 `status=partial` 的 `/app/output/result.json`；
2. 对每个输入执行数据审计，默认保留所有重复测量；
3. 批量生成所有计划图件、统计表和只读查询结果；
4. 每完成一个产物就更新结果和失败台账；
5. 从原始输入独立复算绘图行、分组统计和相关系数；
6. 检查实际 SVG 标目、PNG 分辨率、契约字段和全部 deliverables；
7. 写出真实耗时、产物数量和失败状态等运行记录。

生成的核心证据位于：

```text
/app/output/
├── result.json
├── <任务声明的图件、表格和查询结果>
└── evidence/
    ├── execution_plan.json
    ├── audit_*.json
    ├── change-log_*.csv
    ├── figure_verification.json
    ├── contract_verification.json
    └── run_metrics.json
```

每个图件基名还自动生成 `.pdf/.svg/.png`、`.caption.txt`、`.stats.json`、`.plot_data.csv`、`.manifest.json`、`.reproduce.json`、`.plot.py` 和 `.qa.json`。

### 第 3 步：根据实际统计完善结果并逐图目检

读取生成的统计、图注和 `result.json`，修正计划中尚未完成或与计算不一致的 `result` 字段。所有数字必须来自实际产物，不能手工估计。

实际打开每张最终 PNG，在目标物理尺寸检查：

- 标目、刻度、单位、图例和面板编号是否完整；
- 文字是否重叠，图例是否遮挡数据；
- 灰度下系列是否可区分，中文是否乱码；
- 误差线、显著性标记和色标是否与统计文件一致。

**只有实际完成目检后**，才把计划中的 `visual_review.passed` 设为 `true`，并在 `notes` 记录检查范围。然后无需重画，直接收尾：

```bash
python "$SKILL_DIR/scripts/run_case.py" \
  --case /input/case.json --plan /app/work/case_plan.json \
  --output /app/output --work /app/work --verify-only
```

只有契约、独立复核、导出 QA 和目检全部通过，状态才为 `ok`。否则保留 `partial` 并在 `limitations` 写明缺项。

## 2. 图型与统计口径

| 数据结构 × 目的 | 推荐 `kind` | 避免 |
|---|---|---|
| 连续变量分布 | `histogram` | 饼图、把连续值当无序类别 |
| 连续 × 连续关系 | `scatter`，任务需要时加 `regression` | 用柱图破坏配对关系 |
| 类别 × 连续分布 | `box` 或 `violin`，保留原始点 | 只画均值掩盖分布 |
| 类别 × 连续均值比较 | `bar`，显式 `error=sd|sem|ci95` | 饼图、未声明误差线 |
| 多变量相关 | `heatmap`，明确 `method` | 无范围说明的颜色映射 |

- 比较量级优先位置与长度；时间序列用折线而非并列柱。
- 柱状图包含零基线；截断或对数变换必须在标目和图注中声明。
- 分组散点同时使用颜色和形状；不能只依赖颜色。
- 类别过多时分面、筛选或合并，并记录规则，不硬塞进单面板。
- 误差线写明 SD、SEM 或 95% CI 及各组 n；n<2 不估计离散度。
- 单栏约 88–89 mm、双栏约 180 mm；字号通常 ≥7 pt，线宽 ≥0.5 pt。
- PCA、模型拟合和显著性检验不是默认步骤；只有任务明确要求时才执行。

需要额外统计时：

```bash
python "$SKILL_DIR/scripts/stats_helper.py" summarize \
  --data /app/work/analysis_01.csv --column <数值列> --group <类别列> \
  --test none --out /app/output/evidence/stats.json
```

仅在任务要求且设计适用时将 `--test none` 改为 `welch|student|mannwhitney|kruskal`。多组 omnibus 检验不能自动生成未校正的两两显著性标记。

## 3. 自定义图件与异常处理

需要六类之外的图时，可编写实际绘图脚本并复用 `vizlib.py` 的样式与导出 helper；使用 `figure_contract.py` 和 `figure_qa.py` 做自定义图件检查。自定义产物同样必须进入执行计划和交付清单。

- 字段缺失、SQLite 表不存在、无数值可画、类别超过上限：返回错误并保留其他已完成产物。
- 缺失组标签、非数值和非有限值：在统计文件中报告排除数量。
- 去重未提供授权依据：拒绝执行去重。
- 查询不是 SELECT/WITH 或含写入操作：拒绝执行。
- 字体、权限或导出失败：保留已有成果，记录失败步骤和缺失格式。
- 自测只证明工具行为，不能替代正式案例的正确性与完整性判断。

## 4. 最小调用示例（合成，非正式答案）

`examples/` 使用合成 case id `SYNTHETIC-EXAMPLE-0001`，每组三个原始重复测量，催化剂量为空。示例计划、示意 JSON/CSV/图注均标明为合成接口示例。

```bash
SKILL_DIR=/skills/weekly-skill
bash "$SKILL_DIR/examples/run_demo.sh"
```

该命令真实生成图件、统计表、图注和证据。由于示例不代替目检，首次运行结果为 `partial`；检查生成的 PNG 后，可设置计划中的 `visual_review.passed=true` 并用 `--verify-only` 收尾。运行生成的二进制图件不是提交包中的预制结果。

## 5. 资源、依赖与维护

| 资源 | 用途 |
|---|---|
| `scripts/run_case.py` | 计划驱动的一键编排、逐产物更新、最终状态控制与运行记录 |
| `scripts/render_figure.py` | 六类真实图件及图注、统计、绘图数据、复现和 QA |
| `scripts/verify_case.py` | 从原始数据独立复核绘图行、统计、SVG 标目和 PNG 分辨率 |
| `scripts/contract.py` | 初始化 partial、递归契约校验和全部 deliverables 检查 |
| `scripts/data_audit.py` | 数据审计；默认保留重复测量，显式授权才去重 |
| `scripts/stats_helper.py` | 描述统计、排除台账和显式请求的假设检验 |
| `scripts/vizlib.py` | 配色、样式、物理尺寸、导出、图注和坐标轴 helper |
| `scripts/figure_contract.py` | 自定义图件 manifest 与声明值核对 |
| `scripts/figure_qa.py` | 自定义图件的文件、分辨率、字体和占位符检查 |
| `scripts/gain_check.py` | 可选弱溯源启发式，不替代质量或平台对照证据 |
| `templates/` | 空白执行计划、图件契约、变更日志和结果模板 |
| `examples/` | 可运行的合成端到端示例 |
| `tests/self_test.py` | 确定性自测、负例、编排、SQLite 查询和篡改检测 |

运行环境：Python 3.10+；`numpy`、`pandas`、`matplotlib`、`scipy` 由平台 `scientific-python` 工具链提供。`contract.py`、`figure_contract.py`、`gain_check.py` 仅使用标准库；`figure_qa.py` 复用 `vizlib.py` 的图像几何 helper。无网络、无额外安装、无个人文件依赖。

维护后执行：

```bash
PYTHONDONTWRITEBYTECODE=1 python "$SKILL_DIR/tests/self_test.py"
bash "$SKILL_DIR/examples/run_demo.sh"
```
