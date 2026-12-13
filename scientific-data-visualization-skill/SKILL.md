---
name: scientific-publication-visualization
description: >-
  Use when research data (tabular CSV/TSV, SQLite, grouped comparisons, time
  series, correlations, regression or classification datasets) must become a
  publication-ready figure: chart type matched to the data, visual encoding
  declared and checked, axes and error bars annotated, a standalone caption
  written, and a print-grade export (vector + >=300 dpi PNG) produced, with the
  whole chain reproducible and its grounding measurable. Covers data audit,
  chart selection, encoding, annotation, export QA, output-contract compliance
  and gain/grounding measurement; never writes prepared answers.
---

# 科研数据可视化 Skill：从原始数据到可投稿图件

把"画一张科研图"固定成一条**完成度优先、可复跑、可测量**的流水线。它不生产"建议用柱状图"的文字，而是每一步有规则、每张图有证据、每个数字能溯源。适用：给定科研数据 + 图要回答的问题，产出能直接进入投稿或正式报告的图件、绘图代码、图注、复现记录与**增益/溯源证据**。

## 0. 定位、边界与铁律

**本 Skill 只解决一个明确问题**：把给定科研数据做成一张**完整、正确、可复现、可发表、可溯源核对**的图。选型、编码、标注、可读性、导出这五个方向都是服务于这个单一目标的规则，而不是五个并列的"产品"。

- **做**：数据口径、图表选择、编码、标注图注、可读性、发表级导出、从数据到成图的可复现链条、增益与溯源测量。
- **不做**：实验设计、统计方法创新、论文写作、图像后期美化；**不写预制答案、不补造数据、不依据错误的领域标签造值**。
- **不适用**：数据无法解析、无数据字典且字段语义不可判定时如实报告，不硬画。
- **铁律**：输入文件永不修改；缺失/零/不适用三种状态不混同；异常值只报告不静默删除；不伪造数据里没有的值；交付 `result.json` 必须带原始 `case_id` 与 `output_contract` 全部字段。

Skill 目录（运行时安装到 `/skills/weekly-skill`）：

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
```

## 1. 完成度优先（fast-path first）

**核心交付物必须先落地，增强检查后置。** 顺序是：

1. **[核心]** 读契约、快速审计、选型、统计、绘图、图注、导出、写 `result.json`。
2. **[增强]** 成图质检、增益/溯源测量、一致性核对（时间/预算允许时）。

**预算护栏**：64 请求 / 900s 内若吃紧，只保留核心路径的最小闭环——**至少产出「一张正确的图（PDF/PNG）+ 绘图脚本 + 独立图注 + 带完整契约字段的 `result.json`」**，增强项缺失就在 `status`/`limitations` 里写明。存在产物永远优于完整的空计划；每个案例先出一版，再迭代修补。

**每案例「完成」的定义（Definition of Done）**：

- [ ] `result.json` 存在，含原始 `case_id` + 全部 `output_contract` 字段（非占位、非空），`status ∈ {ok, partial, failed}` 诚实标注；
- [ ] 至少一份图件（PDF/SVG + PNG ≥300 dpi）+ 对应绘图脚本 + 独立可读图注；
- [ ] 每张图有**图件契约** `figure_contract.json`（画前填、画后查，§2 第 5/7 步）；
- [ ] 数据口径记录（`audit.json` + `change-log.csv`，若做过清洗）；
- [ ] 未完成的部分在 `limitations`/`status` 点名，不假装完成。

## 2. 执行流水线

### 第 1 步 [核心] 读契约与材料

```bash
python "$SKILL_DIR/scripts/contract.py" extract --case /input/case.json
python "$SKILL_DIR/scripts/contract.py" skeleton --case /input/case.json --out /app/work/result-skeleton.json
```

实际读取（用 read/tool 打开，勿凭标签臆断）：`/input/case.json`（`case_id`/`output_contract`/`deliverables`）、`/input/task.md`、数据字典/字段语义文件、`environment/resources.yaml`、真实数据文件（CSV/TSV/SQLite）。**列名不是证据，读真实内容。**

### 第 2 步 [核心] 数据审计（先定口径，再画图）

```bash
# 原始快照（复现证据）：先复制原文件，之后任何处理都不动原件
mkdir -p /app/work/original_snapshot && cp <数据> /app/work/original_snapshot/
# 记录软件版本（复现证据）
python -c "import sys,numpy,pandas,matplotlib,scipy; print('py',sys.version.split()[0],'np',numpy.__version__,'pd',pandas.__version__,'mpl',matplotlib.__version__,'scipy',scipy.__version__)" > /app/work/versions.txt
# 审计
python "$SKILL_DIR/scripts/data_audit.py" --input <数据> --out /app/work/audit.json \
    --cleaned /app/work/cleaned.csv --changelog /app/work/change-log.csv
# SQLite 加 --table <表名>
```

区分三种状态：**缺失 ≠ 零 ≠ 不适用**（`未检测` 不是 `0`）。记录：行列数、dtype、缺失 token、零计数、重复行、1.5×IQR 异常值（只报告不删除）、类别基数。清洗规则与前后值写入 `change-log.csv`。

### 第 3 步 [核心] 分析目标 → 选图型（含案例原型）

先写清：变量类型（连续/有序分类/无序分类/时间）× 分析目的（分布/比较/趋势/相关/构成）+ 样本量 + 量纲差异 + 分组。用决策表（§3）选图，同时给推荐理由和不推荐原因：

```bash
python "$SKILL_DIR/scripts/vizlib.py" suggest --goal <distribution|compare|trend|correlation|composition> \
    --x <continuous|categorical|time> --y <continuous>
```

**按数据原型快速定位**（通用规则，不是答案）：

- **回归型**（一个连续目标 + 若干连续/混合特征，如抗压强度）：特征–目标散点、目标分布直方图、按关键分组的目标比较（箱线/柱+误差线）、多变量相关矩阵 heatmap；若拟合回归，加"预测 vs 实际"散点与残差。
- **分类型**（若干连续特征 + 一个类别标签，如物种/品种）：按类别的特征分布比较（箱线/小提琴）、成对特征散点按类别着色、类别均值柱+误差线；需要降维时做 PCA 投影散点并标注方差解释率。
- **分组比较型**（类别 × 连续测量）：柱+误差线（共享零基线），n 大时箱线/小提琴；n<10 用散点叠加而非仅柱。

### 第 4 步 [核心] 统计口径（验假设，声明误差线）

用 `stats_helper.py` 从数据**重算**图件要用的统计量（绝不手填）：

```bash
python "$SKILL_DIR/scripts/stats_helper.py" summarize --data <数据> --column <数值列> --out /app/work/stats.json
# 分组比较：
python "$SKILL_DIR/scripts/stats_helper.py" summarize --data <数据> --column <数值列> --group <类别列> --out /app/work/stats.json
```

它输出 n、mean、SD、SEM、95% CI、Shapiro-Wilk 正态性、Levene 方差齐性、Welch t 检验、Cohen's d 与推荐误差线。据此：

- 误差线必须先声明 **SD / SEM / CI** 及 n；n<2 不画，n 小优先 SD 或散点。
- p 值必须配**效应量 + 区间**（Cohen's d、r、均值差 CI）；显著性 `* ** *** ns` 对应真实检验。
- 写清检验名、单/双侧、是否配对、alpha。

### 第 5 步 [核心] 编码 + 绘图 + 图注 + 导出（先立契约再画）

**每张图先填契约**（强制，保证完整性可查）：

```bash
python "$SKILL_DIR/scripts/figure_contract.py" init --out /app/work/figure_contract.json
# 用编辑器填入：case_id、chart_type、analysis_goal、x/y_label(含单位)、legend、
# error_bar(kind+n+declared)、significance(test+alpha+markers+effect_size)、palette、
# color_scale_range、panel_labels、caption、data_source、plotted_values
```

再绘图并导出：

```python
import sys; sys.path.insert(0, "$SKILL_DIR/scripts")
from vizlib import apply_style, save_figure, OKABE_ITO, verify_axes, build_caption
apply_style(width_cm=8.9)          # 单栏；双栏 18.0
# ... matplotlib/seaborn 绘图，颜色取 OKABE_ITO，面板 (a)(b)(c) 编号 ...
verify_axes(fig)                   # 坐标轴标目/单位/对数标注检查
save_figure(fig, "/app/output/<图名>", width_cm=8.9, dpi=300)
```

- 编码（§4）：位置 > 长度 > 角度/面积；无序分类不用饼图；时间序列不用并列柱；不无故截断基线，截断要声明；对数轴要标注；类别过多分面/合并；色盲安全+灰度可辨，必要时叠加形状/线型。
- 标注：坐标轴=变量名+单位；图例写系列与误差线类型；显著性标记与 n；色标标范围。
- 图注**独立可读**：数据来源、n、误差线定义、统计方法、显著性水平、面板编号、截断/对数声明。
- 导出：PDF/SVG（字体嵌入）+ PNG（≥300 dpi）；单栏 ≈88–89mm、双栏 ≈180–183mm；字号 ≥7pt、线宽 ≥0.5pt。

### 第 6 步 [核心] 写 result.json 并校验

把结果/证据/异常写入 `/app/output/result.json`：原始 `case_id` + `output_contract` 全部字段（原名/嵌套/类型）+ `status`/`sources`/`uncertainty`/`change_records`；deliverables 写入 `/app/output`。然后：

```bash
python "$SKILL_DIR/scripts/contract.py" verify --case /input/case.json --result /app/output/result.json
```

### 第 7 步 [增强] 成图质检 + 契约校验 + 溯源/增益测量（时间允许）

```bash
python "$SKILL_DIR/scripts/figure_contract.py" check --contract /app/work/figure_contract.json --data /app/work/cleaned.csv
python "$SKILL_DIR/scripts/figure_qa.py" --png <图>.png --pdf <图>.pdf --svg <图>.svg \
    --width-cm 8.9 --palette '#0072B2,#E69F00,#009E73' --out /app/work/qa.json
python "$SKILL_DIR/scripts/gain_check.py" --answer /app/output/result.json \
    --source /input --out /app/work/gain.json
```

- `figure_contract check` 校验图件要素齐全（标目/单位/图例/误差线/显著性/色标/图注/面板编号/导出）并把 `plotted_values` 与源数据逐值核对（支持按分组过滤）。
- `gain_check` 输出 `grounding`（答案数值溯源比例，未溯源者单独列出——**不静默圆整**）与 `coverage`（结论被源材料支持比例；"not reported/未检测"类诚实局限归为 `explicit_limitations`）。
- 在**目标物理尺寸**肉眼复查一次（不放大 300%）。

### 第 8 步 [增强] 一致性核对与复现证据

- 图上每个视觉元素 ↔ 源数据逐项核对：数值、轴类型/刻度、单位、图例与系列、误差线含义、显著性、色标范围。
- 复现证据齐备：原始快照、规则表、`change-log.csv`、绘图脚本、`audit.json`、`qa.json`、`gain.json`、`stats.json`、`figure_contract.json`、软件版本、随机种子。报告数字必须与结果表同源。

## 3. 图表选择决策表

| 数据类型 | 分析目的 | 推荐 | 不推荐及原因 |
|---|---|---|---|
| 连续 | 分布 | 直方图/KDE/箱线+散点 | 饼图、柱图（把连续形状压成类别计数） |
| 连续 × 连续 | 相关 | 散点+回归线(带 CI)/多变量相关 heatmap | 柱图（破坏配对结构） |
| 分类 × 连续 | 比较 | 柱+误差线（共享零基线）/n 大箱线 | 饼图、堆叠面积（藏量级/用于构成） |
| 时间 × 连续 | 趋势 | 折线（采样点才加标记） | 并列柱（打断顺序、夸大离散） |
| 有序类别/时间 | 构成 | 堆叠面积/100% 堆叠柱 | 类别>4 的饼图（不可读） |
| 多变量 | 联合比较 | 分面小图(a)(b)(c)/PCA 投影 | 全部硬塞进单面板 |

## 4. 编码与可读性规则

- 通道精度：**位置 > 长度 > 角度/面积 > 颜色/形状**；比较量级用位置/长度。
- 坐标轴：不无故截断基线，截断必须声明；对数轴写 `log10(x)` 等标注；双轴仅在两量纲不同且有明确关系时用并说明，否则分面。
- 配色：色盲安全首选 Okabe-Ito（`#0072B2` 蓝、`#E69F00` 橙、`#009E73` 绿、`#CC79A7` 紫红、`#56B4E9` 天蓝、`#D55E00` 朱红、`#F0E442` 黄、`#000000` 黑）；灰度打印时叠加形状/线型冗余，或改用 `#000000,#5A5A5A,#9A9A9A,#D0D0D0`。
- 类别 >8 且必须全显示：分面/排序/合并为"其他"并说明。
- 分面面板 (a)(b)(c) 编号；比较面板同刻度/同配色/同字形。

## 5. 必须拒绝（refusal rules）

- 拒绝无规则填补缺失；绝不无依据用列均值填充。
- 拒绝把"未检测/未检出"当零。
- 拒绝静默删除异常值（保留、标注、说明规则）。
- 拒绝把 p 值当结论（必须附效应量与区间）。
- 拒绝在列无法解析/表失败/行被丢弃时声称"全覆盖"。
- 拒绝编造数据里没有的值；绝不覆盖输入文件。
- 拒绝未做目标尺寸肉眼检查就声称"QA 通过"。

## 6. 异常与失败处理（如实报告）

缺失/异常/重复逐条记入 `audit.json` 与 `change-log.csv`；查询失败、解析失败、字体缺失、权限不足、样本量不足、类别过多：写进 `result.json` 的 `limitations`/`status`，注明具体步骤与影响。部分结果必须写清"做了什么、没做什么、为什么"。

## 7. 最小调用示例（合成，仅示范接口）

以下输入为**合成示例**（case id `SYNTHETIC-EXAMPLE-0001`），只证明接口端到端可用，不是任何正式案例答案，也不是分数。真实案例只需把路径换成 `/input/case.json`、`/input/task.md`。

```bash
SKILL_DIR="$PWD/.."   # 示例场景；运行时为 /skills/weekly-skill
python "$SKILL_DIR/scripts/contract.py" extract --case "$SKILL_DIR/examples/case.json"
python "$SKILL_DIR/scripts/contract.py" skeleton --case "$SKILL_DIR/examples/case.json" --out /tmp/result-skeleton.json
python "$SKILL_DIR/scripts/data_audit.py" --input "$SKILL_DIR/examples/material/synthetic-data.csv" --out /tmp/audit.json
python "$SKILL_DIR/scripts/stats_helper.py" summarize --data "$SKILL_DIR/examples/material/synthetic-data.csv" --column yield_pct --group run --out /tmp/stats.json
python "$SKILL_DIR/scripts/vizlib.py" suggest --goal compare --x categorical --y continuous
python "$SKILL_DIR/scripts/figure_contract.py" init --out /tmp/figure_contract.json
# 填契约后绘图、导出；再质检、增益测量、契约校验：
python "$SKILL_DIR/scripts/figure_contract.py" check --contract /tmp/figure_contract.json --data "$SKILL_DIR/examples/material/synthetic-data.csv"
python "$SKILL_DIR/scripts/figure_qa.py" --png <图>.png --pdf <图>.pdf --width-cm 8.9 --out /tmp/qa.json
python "$SKILL_DIR/scripts/gain_check.py" --answer /tmp/result.json --source "$SKILL_DIR/examples" --out /tmp/gain.json
python "$SKILL_DIR/scripts/contract.py" verify --case "$SKILL_DIR/examples/case.json" --result /tmp/result.json
```

合成材料里催化剂量缺失：正确交付写 "not reported"（不估计）；误差线声明为 SD 且 n=3，而不是猜 SEM/CI。

**示意输出**（均标明为示例）：`examples/sample-output/` 内含 `result.example.json`、`caption.example.txt`、`stats.example.json`，展示上述命令产物的结构与格式；`examples/README.md` 说明其合成性质。

## 8. 脚本、模板与自测

| 资源 | 用途 |
|---|---|
| `scripts/contract.py` | 读契约 / 生成 result 骨架 / 校验 result.json |
| `scripts/data_audit.py` | 缺失/零/重复/异常/类别基数审计 + 变更日志 |
| `scripts/stats_helper.py` | 从数据重算 n/mean/SD/SEM/CI/正态性/方差齐性/t 检验/效应量/推荐误差线 |
| `scripts/vizlib.py` | 配色、灰度检查、选型建议、误差线、显著性、样式、导出、图注、坐标轴检查 |
| `scripts/figure_contract.py` | 图件契约 init/check：要素齐全校验 + plotted_values 与源数据逐值核对 |
| `scripts/figure_qa.py` | 导出后质检：存在性、分辨率、字体嵌入、占位符、配色灰度 |
| `scripts/gain_check.py` | 溯源/增益测量：grounding、coverage、与基线答案的 delta |
| `tests/self_test.py` | 确定性自测（含负例对照），离线可复跑 |
| `templates/` | `figure-contract.json`、`change-log.csv`、`result-skeleton.json` |
| `examples/` | 合成接口示例（非答案） |

**依赖与安装**（无需手动安装）：

- **Python**：3.10+（3.11/3.12 均可）。
- **第三方包**：`numpy`、`pandas`、`matplotlib`、`scipy`——由平台 `scientific-python` 工具链预装，来源为运行时 `environment/resources.yaml` 所列；版本在运行时用 §2 第 2 步的 `versions.txt` 记录，不硬编码到脚本。
- **标准库脚本**：`contract.py`、`gain_check.py`、`figure_qa.py`、`figure_contract.py` 仅用 Python 标准库，零第三方依赖。
- **路径约定**：所有脚本以 `"$SKILL_DIR/scripts/..."` 调用，`SKILL_DIR` 见 §0；无网络、无 `pip install`、无个人文件依赖。

自测：`python "$SKILL_DIR/tests/self_test.py"`（0 失败退出）。

## 9. 维护

脚本与模板版本联动；改动后重跑 `tests/self_test.py` 与 §7 合成示例。提交前确认：SKILL.md 与脚本一致、无占位符、无凭证/API Key、`result.json` 通过 `contract.py verify`、`gain_check` 无未溯源伪造值。
