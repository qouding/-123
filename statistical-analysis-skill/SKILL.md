---
name: statistical-analysis
description: 科研数据的清洗、描述统计、推断统计、效应量、置信区间与结果解读。当任务要求对实验测量、临床随访、问卷、组学或数据库导出的数据做统计分析、假设检验、组间比较、相关性分析并写出可复核结论时使用。覆盖缺失值、异常值、重复记录、统计假设检验、图表选择、代码运行与数据库字段七类情形。
---

# 科研数据统计分析与结果解读

本 Skill 用于把一份「不干净」的科研数据，按可复核的流程处理到可以下结论的状态：先读数据字典与约束，再完成清洗、描述统计、假设检验选择、推断检验、效应量与置信区间、图表与结果解读，最后交付结构化的 `result.json`。核心立场：**给出结果，也保留计算依据**——每个数字都能被复算，每步删改都有规则和理由，不静默处理。

## 0. 硬规则与立即执行（最高优先级，逐条执行，不可省略）

### A. 硬规则

1. **先读 `/input/case.json` 与 `task.md`**，定位其中的 `output_contract`（也可能叫 `outputs` / `required_fields` / `result_schema` / `expected_outputs`）。**`result.json` 必须原样保留契约里的每一个键名**，再往这些键里填计算值；不得只输出默认 schema。`case_id` 必须一并写入。
2. **实际执行代码**得到每个数字，不写伪结果；用 numpy/scipy/pandas/matplotlib，固定 `np.random.seed(0)`。
3. **缺失/异常/重复必须识别并报告**（规则+影响行数+理由），不静默删除、不把缺失当 0。
4. **先做正态性/方差齐性检验，再选检验方法**；三组及以上两两比较必须做多重比较校正。
5. **每个主结论配效应量 + 95% CI + 方向**，不只给 p 值；p<0.05 不写成「证明有效」。
6. **图表、清洗表、脚本、日志都落到 `/app/output/`**，`result.json` 里给相对路径。

### B. 立即执行协议（先跑脚本，再补契约，不要从零重写流程）

1. 读 `/input/case.json`，提取 `case_id`、`data`（CSV/SQLite 路径或表名）、`outcome`/`group`（若有）、`design`、`task`、`output_contract`。
2. 把上述信息写成一个配置 JSON，运行 Skill 自带的参考流水线：
   ```
   python /skills/weekly-skill/scripts/analyze.py --config case_config.json --out /app/output --seed 0
   ```
   `scripts/analyze.py` 会：加载 SQLite/CSV → 建数据字典 → 识别并报告缺失/异常/重复 → 描述统计 → 正态性/方差齐性检验 → 选检验 → 推断 + 三组及以上 Holm 两两比较 → 效应量 + 95% CI → 出图 → 写 `result.json`、`report.md`、`run.log` 与代码副本。独立记录任务默认删除完全重复行并报告删除数；配对/重复测量或显式 `duplicate_policy=flag_keep` 时保留。高缺失变量仍按可用样本完成分析，但必须报告有效样本量与选择偏倚，样本不足时才标 `partial`。脚本安装在 `/skills/weekly-skill/scripts/`；若该路径不可用，先定位本 Skill 的实际安装目录后运行其 `scripts/analyze.py`。
3. 打开 `/app/output/result.json`，逐键核对 `output_contract`：脚本**会自动回显契约键名**（缺失的填 `null`）。契约里要求但脚本没算的字段，用脚本已算出的中间量补上；仍无法计算的填 `null` 并在 `uncertainty` 说明。
4. 逐条核对硬规则 3/4/5 已在结果中体现；缺什么就补什么。
5. 确认 `case_id`、`status`（ok/partial/failed）正确，图表/清洗表/脚本/日志都在 `/app/output/`，`figures`/`code.scripts` 给相对路径。
6. 诚实收尾：`status=partial` 时在 `uncertainty` 列出未完成项；失败在 `anomalies` 写原因，不编造。

## 1. 触发条件与适用边界

**何时使用**：任务涉及对一份真实科研数据完成统计描述、两组/多组差异比较、相关性、效应量与置信区间、结果解释，或要求输出可复核的统计报告与图表时。

**适用**：横断面或实验数据；连续、有序、二分类/多分类变量；独立或配对设计；单表 CSV/TSV 或 SQLite 数据库。参考驱动自动执行独立组比较、相关与 OLS；配对设计必须另有明确受试者/配对 ID 并核对差值结构，否则只交付描述统计并标 `partial`，不得套用独立样本两两检验。

**不适用（须明确说明）**：纵向/生存数据（需专门的重复测量、混合模型或生存分析）、高维组学（需专门的批次校正与多重检验控制）、因果推断、实验设计与样本量估算、论文写作。遇到这些情况，报告「超出范围」并说明需要人工或专门工具，不硬套本流程。

**能力边界**：本 Skill 不替代对研究问题的理解。字段口径（单位是 μg 还是 mg、是浓度还是剂量）、分组是否有临床意义，若数据字典未说明，应**主动追问或在结果中标注为待人工确认**，而不是猜测后硬算。

## 2. 总原则

1. **先读数据字典、字段语义与约束，再动数据**。原始文件是事实依据，不依据错误的领域标签补造数据。
2. **原始数据只读**。任何修改都记录：规则、影响行数、理由、修改前后值。
3. **不静默**。缺失、异常、重复、查询失败、无法解释的结果，都要显式报告。
4. **方法由数据分布、样本量与设计结构决定**，先做假设检验再选方法，不默认套 t 检验。
5. **p 值不是结论**。结论 = 效应量 + 置信区间 + 检验证据 + 实际意义判断。
6. **可复算**：固定随机种子、记录环境与版本、保存脚本与中间结果。
7. **按输出契约交付**：先定位 `output_contract`，`result.json` 必须包含其全部字段和 `case_id`。

## 3. 标准工作流（按序执行）

### 3.1 定位输入与契约
- 读 `/input/case.json`（或任务给定的输入描述）与 `task.md`，确定：数据来源路径/表名、分组变量、结局变量、任务要求、以及 `output_contract` 字段。
- 读 `environment/resources.yaml`（若存在）确认可用资源、依赖与版本。
- 若数据在 SQLite 数据库：用 `sqlite3`/Python `sqlite3` 先 `PRAGMA table_info(<table>)` 和 `SELECT * FROM <table> LIMIT 5` 查看 schema、字段类型与样例，确认是 TEXT/REAL/INTEGER、NULL 允许情况、是否含单位列。
- 若数据是 CSV/TSV：用 pandas 读入，检查 dtype 推断是否正确（数字被读成字符串、以 `#N/A`/空串表示的缺失等）。

### 3.2 建立数据字典
对每个字段记录：`name`、`dtype`（原始/推断/最终）、`unit`（若可确定）、`role`（id / group / outcome / covariate / other）、`missing_count`、`unique_count`、`notes`。单位不明就写 `unknown`，不臆造。

### 3.3 数据质量检查（七类情形的前三类，逐一执行并记录）
见第 4 节的具体规则。产出清洗规则表与「清洗后数据」。

### 3.4 描述统计
- 连续变量：样本量 n、缺失数、均值、标准差、中位数、IQR、min/max、四分位数、偏度/峰度；**每个统计量都标注口径**（n 为有效样本量，SD 为样本标准差 ddof=1）与单位。
- 分类变量：各类频数与百分比、缺失数。
- 分布形态：结合直方图、核密度图与 Q-Q 图判断偏态与离群。

### 3.5 假设检验与方法选择
按第 5 节的决策规则，先检验前提（正态性、方差齐性、独立性、配对结构），再选检验方法。记录每个假设检验的统计量与 p 值。

### 3.6 推断检验与多重比较
- 执行选定检验，报告：检验名、统计量、自由度、p 值（原始与校正后）。
- 三组及以上两两比较时，用 Holm-Bonferroni（控制 FWER，推荐）或 Benjamini-Hochberg（控制 FDR，探索性分析）；报告所用方法与校正前后 p 值。

### 3.7 效应量与置信区间
按第 6 节给与设计匹配的效应量及其 95% 置信区间，并给出方向（谁比谁大）与口径解释。

### 3.8 图表
按第 7 节的图表选择规则出图，保存 PNG/SVG，文件名含案例标识；在 `result.json` 的 `figures` 中列出路径。图表必须有标题、坐标轴标签与单位、样本量。

### 3.9 结果解读
按第 8 节把统计结论翻译成科研人员可判断的表述，区分统计显著与实际意义，标注适用条件与剩余不确定性。

### 3.10 交付 result.json
按第 9 节的 schema 写 `/app/output/result.json`，同时把清洗表、图表、脚本、日志等放在 `/app/output/` 下。**先把诚实的部分结果写入，再增量完善**；partial 结果必须标注其局限。

## 4. 七大情形的处理规则

### 4.1 缺失值
- **识别**：区分「真缺失」与「哨兵值」（`0`、`-999`、`""`、`NaN`、`#N/A`、`NA`、`null`）。先确认数据字典是否声明了缺失编码，不把合法的 0（如某成分含量为 0）当缺失。
- **报告**：每列缺失数、缺失比例、缺失模式（随机 MCAR / 与某变量相关 MAR / 非随机 MNAR 的判断依据与不确定）。
- **处理（按优先级）**：
  1. 若变量是关键结局且缺失比例低（<5%）：成对删除或完整案例分析，明确报告删除行数；
  2. 中等缺失（5%–20%）：说明选择（均值/中位数插补、多重插补、或保留缺失并报告），给出理由，绝不把缺失当 0；
  3. 高缺失（>20%）：报告各分析有效样本量、缺失机制假设和选择偏倚；样本量满足方法要求时仍完成完整案例推断，不只凭缺失比例停止分析。若有效样本不足或正式合同字段无法填写，标 `partial` 并请求人工确认；不得把缺失当 0 或无声插补。
- **禁止**：静默用 0 填充；整行删除而不报告删了多少、影响哪些变量。
- 记录到 `cleaning.missing`：`per_column`、`method`、`rows_removed`、`justification`。

### 4.2 异常值
- **识别**：用 IQR（`Q1-1.5·IQR` / `Q3+1.5·IQR`）与基于稳健中位数的 MAD（`|x-median|/MAD > 3`）交叉检查；对明显偏态分布用 MAD，对近似正态用 IQR 或 z>3。报告每种方法检出的值。
- **判定**：异常值 ≠ 错误值。先核查是否为数据录入/单位错误（可修正则修正并记录），否则**保留**并在结果中标注，除非有明确证据（如物理上不可能的负浓度、重复录入）。删除异常值必须给出明确理由并报告影响。
- **禁止**：不识别直接进均值；「图好看」就删点；重复换方法直到得到显著结果。
- 记录到 `cleaning.outliers`：`method`、`detected`、`action`、`justification`。

### 4.3 重复记录
- **识别**：先确定主键（如样本 ID）。`DataFrame.duplicated()` 查完全重复行；对 ID 相同但值不同的记录，检查是否为重复测量、重复录入或应合并的多行。
- **处理**：独立横断面任务默认删除完全重复行，并报告删除行数、原始输入哈希及「独立记录」假设；配对/重复测量或配置显式 `duplicate_policy=flag_keep` 时保留。任务说明另有规定时以任务说明为准。
- **禁止**：确认重复的独立录入仍保留而虚增样本量；把配对或重复测量误当重复录入删除。
- 记录到 `cleaning.duplicates`：`exact`、`near`、`removed`、`justification`。

### 4.4 统计假设
- **正态性**：n<50 用 Shapiro-Wilk；n≥50 用 Shapiro-Wilk（对 50<n<500 可用）或 D'Agostino-K²（scipy `normaltest`）。对每组的**残差或原始值**检验。结合 Q-Q 图判断；对 n 很大时轻度偏离正态影响小，可说明后仍用参数法。
- **方差齐性**：Levene 检验（对偏离正态更稳健，默认）；数据近似正态且 n 较小时可用 Bartlett。报告 F 与 p。
- **独立性**：依据研究设计判断，数据字典应说明；说明性说明即可。
- **设计结构**：明确是独立样本还是配对/重复测量；两组还是多组；这决定检验选择。
- **结果记录**：`assumptions` 里给出每项检验名、统计量、p 值、结论（满足/不满足/近似满足）。

### 4.5 图表选择（先问「要回答什么问题」再选图）
- 单连续变量分布：直方图（叠加核密度）或 Q-Q 图。
- 分组比较：箱线图或小提琴图（加散点/抖动显示原始点与样本量），优于纯柱状图；柱状图必须带误差线并注明是 SD 还是 95% CI。
- 两连续变量关系：散点图（加拟合线时注明方法）；多变量相关：相关系数热图。
- 分类变量关系：堆叠/分组条形图（比例）。
- 效应量与 CI：森林图（点估计 + 95% CI）。
- 每张图：标题、轴标签（含单位）、图例、样本量 n。

### 4.6 代码运行
- **实际执行**代码，不写「伪结果」。用 numpy/scipy/pandas/matplotlib（预装）；如无 `statsmodels`，效应量、Welch ANOVA、多重比较校正需按公式手写（见 `scripts/stats_lib.py`）。
- **可复现**：固定 `numpy.random.seed`；记录 `python --version`、`numpy/scipy/pandas` 版本；保存分析脚本到 `/app/output/`。
- 换环境能跑：脚本只依赖上述库，路径用绝对路径或相对 `case.json` 的路径。
- 每段计算先跑通、核对一个已知小例子再用于全量数据。

### 4.7 数据库字段
- 读表结构（`PRAGMA table_info`）与样例，确认：字段名、类型（TEXT/REAL/INTEGER）、是否可 NULL、主键/外键。
- 数值字段若存为 TEXT（如 `"12.5"`），先检查非数值串与单位，再安全转换（`pd.to_numeric(errors='coerce')`），报告转换失败数。
- 单位：从字段名、注释或数据字典确认；单位不明就标注 `unknown` 并列入待确认。
- 查询失败（表不存在、字段名拼写、权限）→ 如实报告失败，不编造查询结果。

## 5. 检验方法选择（决策规则）

设结局变量类型为：
- **连续 + 两组 + 独立**：每组近似正态 + 方差齐 → Student's t；正态 + 方差不齐 → Welch's t；非正态或强离群 → Mann-Whitney U。
- **连续 + 多组 + 独立**：各组近似正态 + 方差齐 → one-way ANOVA；正态 + 方差不齐 → Welch ANOVA；非正态 → Kruskal-Wallis。
- **连续 + 两组 + 配对**：差值近似正态 → 配对 t；否则 Wilcoxon signed-rank。
- **连续 + 多组 + 配对**：近似正态 → 重复测量 ANOVA；否则 Friedman。
- **分类结局（列联表）**：期望频数均 ≥5 → 卡方检验；否则 Fisher 精确检验。
- **两连续变量相关**：线性且双变量近似正态 → Pearson r；否则 Spearman ρ。
- **两分类变量关联强度**：Cramér's V（>2×2）或 φ 系数（2×2）。
- **一个连续结局 + 多个连续预测变量（预测/回归，如 Concrete 成分→强度）**：先看残差近似正态与线性，用最小二乘回归（OLS）报告系数、SE、t、p、95% CI、R²、调整 R²、F；对偏态结局或异方差，先报告并说明限制，必要时转稳健方法（本 Skill 提供 OLS 参考实现，不依赖 statsmodels）。

决策结果必须与第 4.4 的假设检验一致；若假设不成立却仍用参数法，需说明理由（如 n 大、对偏离稳健）。

## 6. 效应量与置信区间（公式口径）

- **两组均值差**：Cohen's d = (M₁−M₂)/s_pooled，s_pooled = √[((n₁−1)s₁²+(n₂−1)s₂²)/(n₁+n₂−2)]；小样本校正用 Hedges' g = d·[1 − 3/(4(n₁+n₂)−9)]。
  - 95% CI：SE_d = √[(n₁+n₂)/(n₁n₂) + d²/(2(n₁+n₂))]，CI = d ± 1.96·SE_d。
  - 解读阈值（仅作粗略参考，须结合领域）：|d|≈0.2 小、0.5 中、0.8 大。
- **Welch 情形**：用 Glass's Δ = (M₁−M₂)/s_control 或仍报告 Hedges' g 并注明所用分母。
- **Mann-Whitney**：秩双列相关 r = 1 − 2U₁/(n₁n₂)，其中 U₁ 为 SciPy 对第一组返回的 U；负值表示第一组倾向更大，解释为「一组高于另一组的概率优势」。
- **ANOVA 解释比例**：η² = SS_between/SS_total；广义 η²（有重复测量时）η²_G = SS_effect/(SS_effect+SS_subjects+SS_error)。
- **Kruskal-Wallis**：ε² = H/(n−1)（epsilon-squared）；若改用 η²_H = (H−k+1)/(n−k)，必须明确标为 η²_H，不与 ε² 混用。
- **相关**：Pearson r 直接报告；其 95% CI 用 Fisher z 变换：z=atanh(r)，SE=1/√(n−3)，CI 反变换。
- **分类关联**：Cramér's V = √(χ²/(n·min(r−1,c−1)))。
- **回归解释比例**：R² = 1 − SS_res/SS_tot；调整 R² = 1 − (1−R²)(n−1)/(n−k)，其中 k 为含截距的参数个数；单个预测变量效应量为标准化系数或该系数的 95% CI（不跨越 0 表示与检验一致）。
- **两两比较效应量**：仍用上述两组口径，方向写清（如「组 A − 组 B」为正表示 A 更大）。

**置信区间含义**：区间是「对总体参数估计的不确定性范围」，不是「个体取值的范围」。区间与检验应一致：若 95% CI 不跨越无效值（0 或 1），则与 α=0.05 的显著性检验结论一致；若出现不一致，检查口径（如单侧 vs 双侧、校正前后）。

## 7. 结果解读规则

1. 先给**方向与大小**（谁比谁大、大多少、单位是什么），再给**证据强度**（p、效应量、CI）。
2. 区分**统计显著**与**实际意义**：p<0.05 只能说「观测到该差异由抽样误差单独解释的概率低」，不能写成「证明有效」。结合效应量大小、CI 上下限是否都越过「有实际意义」的阈值、以及样本量（大样本易得到微小但无意义的显著差异）判断实际意义。
3. 措辞分级：p 与 CI 支持 →「支持存在差异」；临界 →「证据有限，需更大样本」；不支持 →「未观察到有统计意义的差异（不等同于『证明无差异』）」。
4. 报告每个结论的**适用条件**（假设是否成立、样本是否代表、字段口径）与**剩余不确定性**（缺失比例、异常值处理、单位待确认、多重比较后的稳健性）。
5. 把「需要人工确认」的环节单独列出。

## 8. 输出契约 result.json

`/app/output/result.json` 必须包含 `case_id`，以及 `/input/case.json` 中声明的**全部 `output_contract` 字段**。若契约字段命名与下方默认 schema 不同，以契约为准；契约未声明时使用如下默认 schema（缺失信息写 `null`，不编造）：

```json
{
  "case_id": null,
  "status": "ok | partial | failed",
  "input": {"source": null, "table": null, "n_rows_raw": null, "n_cols": null},
  "data_dictionary": [{"name": null, "dtype_raw": null, "dtype_final": null, "unit": null, "role": null, "missing": null, "notes": null}],
  "cleaning": {
    "missing": {"per_column": {}, "method": null, "rows_removed": null, "justification": null},
    "outliers": {"method": null, "detected": [], "action": null, "justification": null},
    "duplicates": {"exact": null, "near": null, "removed": null, "justification": null},
    "n_rows_final": null
  },
  "descriptive": {"continuous": {}, "categorical": {}},
  "assumptions": {"normality": {}, "homoscedasticity": {}, "independence": null, "design": null},
  "inference": {"test": null, "statistic": null, "df": null, "p_value": null, "p_adjusted": null, "multiple_comparison_correction": null, "comparisons": []},
  "effect_size": {"name": null, "value": null, "ci_low": null, "ci_high": null, "direction": null, "interpretation": null},
  "confidence_intervals": {},
  "interpretation": null,
  "figures": [],
  "code": {"scripts": [], "seed": null, "environment": {}},
  "uncertainty": [],
  "anomalies": []
}
```

数值结果建议用 JSON 数字而非字符串；有效数字与单位口径一致（如均值保留到原始数据精度的 ±1 位）。图表、清洗表、脚本、日志作为独立文件放在 `/app/output/` 下，并在相应字段给出相对路径。

## 9. 异常处理

- 样本量不足（如某组 n<3）→ 报告「样本量不足以进行可靠推断」，不强行检验。
- 组内方差为零（某组所有值相同）→ 报告，该组不参与方差类检验，说明原因。
- 缺失比例过高、统计假设不成立 → 换非参数/稳健方法并说明，或报告证据不足。
- 字段单位不明、分组意义不明 → 列入 `uncertainty`，不硬算。
- 数据库/文件不存在、连接失败、表或字段不存在 → 如实报告 `status=failed` 与错误信息，不编造数据。
- 无法解释的结果 → 放入 `anomalies` 并说明「需人工确认」。

## 10. 复现与自查

- 记录随机种子、库版本、脚本、中间结果路径，保证他人复跑出同一组数字。
- 提交前逐项自查：
  - [ ] 读到了数据字典与字段语义；单位已确认或标注 unknown
  - [ ] 缺失/异常/重复都已识别、有规则、有理由、有行数
  - [ ] 检验方法与假设检验结论一致（不是默认 t 检验）
  - [ ] 有三组以上时做了多重比较校正
  - [ ] 有与设计匹配的效应量 + 95% CI + 方向
  - [ ] 结论区分了统计显著与实际意义，标注了适用条件与不确定性
  - [ ] `result.json` 含 `case_id` 与全部 output_contract 字段
  - [ ] 图表、脚本、日志、清洗表都在 `/app/output/` 且路径正确

## 11. 资源文件

- `RESULT_TEMPLATE.json`：可填写的 `result.json` 模板；契约未声明字段时以此为默认结构。
- `scripts/stats_lib.py`：可复用的统计函数（效应量、Welch ANOVA、多重比较校正、异常值/缺失/重复检测、假设检验）。
- `scripts/analyze.py`：端到端分析驱动脚本，读 case 配置与数据、跑流程、写 `result.json` 与图表；会自动把 `output_contract` 声明的键回显进 `result.json`。
- `scripts/compare_baseline.py`：在公开数据上生成「基础做法 vs Skill 做法」的对照证据（仅用于说明方法差异，非正式案例答案）。
- `docs/method_reference.md`：各检验与效应量的公式、适用条件、参考口径。
- `docs/result_schema.md`：`result.json` 字段说明与填写示例。
- `docs/interpretation_guide.md`：结果解读写作规范（措辞分级、禁止写法、模板）。
- `docs/failure_cases.md`：16 类失败模式目录与处置。
- `examples/example_call.md`、`examples/worked_examples.md`：最小调用示例与相关/分类/配对示例（示意，非正式案例结果）。
- `tests/test_stats_lib.py`：统计函数金标准单元测试（`python tests/test_stats_lib.py`）。
- `benchmark/self_test.py`：端到端自测基准，校验流水线可复现且 `result.json` 完整（`python benchmark/self_test.py`）。
- `evidence/`：`compare_baseline.py` 在公开 Iris 数据上生成的文本对照输出。

使用方式：Agent 先通读本 SKILL.md（重点第 0 节硬规则与第 3 节工作流），再执行；需要具体公式或实现时查 `docs/` 与 `scripts/`。脚本作为参考实现，可直接调用或按需适配到当前案例；提交前可跑 `tests/` 与 `benchmark/` 自查。
