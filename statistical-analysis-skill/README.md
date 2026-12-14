# 科研数据统计分析与结果解读 Skill

> 一个可被 Agent 加载、可复跑的科研数据统计分析 Skill：把带缺失、异常、重复和单位不明的研究数据，处理到「可以下结论」的状态，并交付可复核的结果。核心立场——**给出结果，也保留计算依据**。

本题（Agentic Science Playground · challenge-c0e1e220「统计分析与结果解读」）要求制作一个统计分析 Skill，在固定科研案例（UCI Concrete / Iris / Wine 及 SQLite 数据库）上完成清洗、描述统计、推断统计、效应量、置信区间与结果解读，并与基础 Agent 对照评分。本目录即该 Skill 的完整提交包。

## 一、这个 Skill 解决什么问题

科研人员拿到手的往往不是干净的表，而是实验测量记录、问卷导出或数据库查询结果。通用 Agent 几分钟能算出一串数字，问题出在数字之外：

| 常见误用 | 本 Skill 的做法 |
|---|---|
| 缺失值被当成 0 参与计算 | 区分真缺失与哨兵值，报告缺失模式，按比例选择处理并给理由 |
| 异常值不识别直接进均值 | IQR + MAD 双方法检出，先查录入/单位错误，保留并标注 |
| 重复记录不去重，样本量虚高 | 独立记录默认删除完全重复行并留痕；配对/重复测量或显式 `flag_keep` 时保留 |
| 三组数据塞进两样本 t 检验 | 先做正态性/方差齐性检验，按分布、样本量与设计选检验 |
| 报告只有 p 值 | 结论 = 效应量 + 95% CI + 检验证据 + 实际意义判断 |
| 多重比较不校正 | 三组及以上两两比较用 Holm-Bonferroni / BH 校正 |
| 代码换环境跑不起来 | 只依赖 numpy/scipy/pandas/matplotlib，固定随机种子、记录版本 |
| 数据库字段单位 μg 还是 mg 没人交代 | 先读表结构与数据字典，单位不明标注 unknown，不臆造 |

## 二、目录结构

```
statistical-analysis-skill/
├── SKILL.md                      # Skill 主体：触发条件、工作流、七类情形规则、决策表、结果契约
├── README.md                     # 本文件：项目说明与快速上手
├── SUBMISSION.md                 # 提交说明：好任务 / 好作品 / 好效果
├── RESULT_TEMPLATE.json          # 可填写的 result.json 模板（契约未声明字段时的默认结构）
├── requirements.txt              # 依赖（仅 numpy/scipy/pandas/matplotlib）
├── scripts/
│   ├── stats_lib.py              # 可复用统计函数库（效应量、Welch ANOVA、校正、假设检验）
│   ├── analyze.py                # 端到端驱动：数据 → 清洗 → 描述 → 假设检验 → 推断 → 出图 → result.json
│   └── compare_baseline.py       # 生成「基础做法 vs Skill 做法」的公开数据对照证据
├── docs/
│   ├── method_reference.md       # 检验与效应量公式、决策表、口径
│   ├── result_schema.md          # result.json 字段说明与示例
│   ├── interpretation_guide.md   # 结果解读写作规范
│   └── failure_cases.md          # 16 类失败模式目录与处置
├── examples/
│   ├── example_call.md           # 最小调用示例（示意输出，非正式案例结果）
│   └── worked_examples.md        # 相关 / 分类关联 / 配对比较示例
├── tests/
│   └── test_stats_lib.py         # 统计函数单元测试（金标准数值校验）
├── evidence/
│   ├── comparison_report.md      # 公开 Iris 数据上的方法对照报告
│   ├── baseline_output.json      # 基础做法原始输出
│   └── skill_output.json         # Skill 做法原始输出
└── benchmark/
    └── self_test.py              # 端到端自测基准：缺失/异常/重复注入 + 金标准校验
```

## 三、快速上手

### 3.1 安装依赖
```bash
pip install -r requirements.txt
```
（评测环境已预装 numpy/scipy/pandas/matplotlib，无需额外安装。）

### 3.2 跑一个案例
```bash
# case.json 声明数据来源、结局/分组变量、任务类型与 output_contract
python scripts/analyze.py --config /input/case.json --out /app/output --seed 0
```
产物：`/app/output/result.json`（结构化结果）、`cleaned_data.csv`（清洗后数据）、`report.md`（人读报告）、`run.log`（运行日志）、`code/`（代码副本）及若干 `fig_*.png`（图表）。独立记录任务默认删除完全重复行并报告删除数；配对/重复测量或显式 `duplicate_policy=flag_keep` 时保留。缺失值采用逐分析完整案例口径，高缺失仍报告有效样本量与选择偏倚，不因固定比例阈值直接停止分析。

### 3.3 只调统计函数
```python
import sys; sys.path.insert(0, "scripts")
import stats_lib as SL
import numpy as np
g1, g2 = np.array([10.1, 9.8, 10.4, 11.0]), np.array([12.2, 12.5, 11.8, 12.9])
norm = {"groups": [SL.check_normality(g1), SL.check_normality(g2)]}
homo = SL.check_homoscedasticity([g1, g2])
test = SL.select_test([g1, g2], paired=False, normality=norm, homoscedasticity=homo)
res  = SL.ttest_two(g1, g2, equal_var=(homo["conclusion"] == "equal_var"))
eff  = SL.cohens_d(g1, g2)   # Hedges' g + 95% CI
```

### 3.4 自测与对照
```bash
python tests/test_stats_lib.py        # 统计函数金标准校验
python benchmark/self_test.py         # 端到端自测基准
python scripts/compare_baseline.py    # 生成基础 vs Skill 对照（公开 Iris 数据）
```

## 四、方法论要点

1. **先读数据字典与约束，再动数据**；原始文件是事实依据。
2. **方法由数据分布、样本量与设计结构决定**：正态性（Shapiro-Wilk）+ 方差齐性（Levene）→ 决策表选 t / Welch / Mann-Whitney / ANOVA / Welch ANOVA / Kruskal-Wallis / 配对 / Friedman / χ² / Fisher / Pearson / Spearman；连续结局 × 多个连续预测变量用 OLS 回归（系数 SE/t/p/CI、R²、调整 R²、F）。
3. **效应量 + 置信区间**：Cohen's d / Hedges' g / 秩双列相关 / η² / ε² / Cramér's V / Pearson r / R²，附 95% CI 与方向。
4. **结果解读**：区分统计显著与实际意义，标注适用条件与剩余不确定性；p<0.05 不写「证明有效」。

## 五、结果契约（result.json）

`result.json` 位于 `/app/output/`，必须包含 `case_id` 与 `/input/case.json` 中声明的全部 `output_contract` 字段。字段说明见 `docs/result_schema.md`。当契约未声明时，使用默认 schema（含 data_dictionary / cleaning / descriptive / assumptions / inference / effect_size / confidence_intervals / interpretation / figures / code / uncertainty / anomalies）。

## 六、适用边界

**适用**：横断面或实验数据；连续、有序、分类变量；独立或配对设计；单表 CSV/TSV 或 SQLite。
**不适用**（须明确说明）：纵向/生存数据、高维组学批次校正、因果推断、实验设计与样本量估算、论文写作。

## 七、复现与维护

- 随机种子固定 `seed=0`；环境版本记录在 `result.json` 的 `code.environment`。
- 统计函数有单元测试（`tests/`）与自测基准（`benchmark/`），修改后可一键复算校验。
- 依赖仅四个库，避免 statsmodels 等额外依赖带来的环境漂移。
