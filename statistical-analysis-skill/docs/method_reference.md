# 方法参考与公式口径

本文档给出本 Skill 使用的检验、效应量与置信区间的公式、适用条件与解读口径。所有实现见 `scripts/stats_lib.py`（仅依赖 numpy/scipy/pandas，不含 statsmodels）。

## 1. 描述统计口径

- 样本量 n：非缺失观测数（有效样本量），缺失数单独报告。
- 均值：算术平均；标准差：样本标准差（ddof=1）。
- 中位数与四分位数：`numpy.percentile`（线性插值），IQR = Q3 − Q1。
- 偏度/峰度：`scipy.stats.skew`（Fisher-Pearson 标准化三阶矩）、`scipy.stats.kurtosis`（超出正态的峰度，正态=0）。

## 2. 异常值识别

- IQR 法：界 = [Q1 − 1.5·IQR, Q3 + 1.5·IQR]，界外为异常；适合近似对称分布。
- MAD 法（稳健）：z = 0.6745·(x − median)/MAD，|z| > 3 为异常；适合偏态分布。
- 两种方法结果交叉报告；异常值≠错误值，先查录入/单位错误，否则保留并标注。

## 3. 假设检验

### 3.1 正态性
- n ≤ 5000 用 Shapiro-Wilk（`scipy.stats.shapiro`）；更大用 D'Agostino-Pearson K²（`scipy.stats.normaltest`）。
- 两组比较：对每组分别检验；多组 ANOVA：原则上应检验**残差**的正态性，工程上常用每组正态性近似，必要时说明。
- 结合 Q-Q 图判断；n 很大时轻度偏离对参数法影响有限，可说明后继续。

### 3.2 方差齐性
- Levene（`scipy.stats.levene`，center="median" 更稳健）为默认；Bartlett 对正态性敏感，仅在近似正态时参考。
- 结论：p ≥ 0.05 记「方差齐」，否则「方差不齐」。

### 3.3 设计结构
- 独立样本 vs 配对/重复测量；两组 vs 多组。由研究设计与数据字典决定，不凭猜。

## 4. 检验选择（决策表）

| 结局 | 组数 | 结构 | 条件 | 检验 |
|---|---|---|---|---|
| 连续 | 2 | 独立 | 正态+方差齐 | Student's t |
| 连续 | 2 | 独立 | 正态+方差不齐 | Welch's t |
| 连续 | 2 | 独立 | 非正态/强离群 | Mann-Whitney U |
| 连续 | ≥3 | 独立 | 正态+方差齐 | one-way ANOVA |
| 连续 | ≥3 | 独立 | 正态+方差不齐 | Welch ANOVA |
| 连续 | ≥3 | 独立 | 非正态 | Kruskal-Wallis |
| 连续 | 2 | 配对 | 差值正态 | 配对 t |
| 连续 | 2 | 配对 | 差值非正态 | Wilcoxon signed-rank |
| 连续 | ≥3 | 配对 | 正态 | 重复测量 ANOVA |
| 连续 | ≥3 | 配对 | 非正态 | Friedman |
| 分类 | r×c | — | 期望频数均≥5 | χ² 独立性检验 |
| 分类 | 2×2 | — | 期望频数<5 | Fisher 精确检验 |
| 连续×连续 | — | — | 线性+双变量正态 | Pearson r |
| 连续×连续 | — | — | 否则 | Spearman ρ |
| 连续结局×多个连续预测 | — | — | 残差近似正态+线性 | OLS 回归（系数 SE/t/p/CI、R²、F） |

Welch ANOVA 公式（各组 nᵢ、均值 mᵢ、方差 vᵢ、权重 wᵢ=nᵢ/vᵢ）：

```
grand = Σ(wᵢ·mᵢ)/Σwᵢ
F = [Σ wᵢ(mᵢ−grand)²/(k−1)] / [1 + 2(k−2)/(k²−1)·λ]
λ = Σ (1 − wᵢ/Σw)²/(nᵢ−1)
df1 = k−1, df2 = 1/[3/(k²−1)·λ]
```

## 5. 效应量

| 设计 | 效应量 | 公式 | 阈值参考 |
|---|---|---|---|
| 两组均值差 | Cohen's d | (M₁−M₂)/s_pooled，s_pooled=√[((n₁−1)s₁²+(n₂−1)s₂²)/(n₁+n₂−2)] | 0.2/0.5/0.8 |
| 小样本校正 | Hedges' g | d·[1 − 3/(4(n₁+n₂)−9)] | 同上 |
| 配对 | Cohen's dz | mean(diff)/SD(diff) | 同上 |
| Mann-Whitney | 秩双列相关 r | 1 − 2U₁/(n₁n₂)（U₁ 为 SciPy 第一组 U；负值表示第一组倾向更大） | 0.1/0.3/0.5 |
| ANOVA | η² | SS_between/SS_total | 0.01/0.06/0.14 |
| Kruskal-Wallis | ε² | H/(n−1) | 0.01/0.06/0.14 |
| 相关 | Pearson r / Spearman ρ | — | 0.1/0.3/0.5 |
| 分类关联 | Cramér's V | √(χ²/(n·min(r−1,c−1))) | 0.1/0.3/0.5 |
| 回归解释比例 | R² / 调整 R² | 1−SS_res/SS_tot；1−(1−R²)(n−1)/(n−k)，k 含截距 | 0.02/0.13/0.26（Cohen 建议，粗略） |

阈值仅为「粗略参考」，实际意义须结合领域背景与 CI 上下限判断。

### 5.1 最小二乘回归（OLS）公式

对 X（n×p，可含截距）与 y：

```
β = (XᵀX)⁻¹Xᵀy
残差 e = y − Xβ；s² = eᵀe/(n−k)（k 为参数个数，含截距）
SE(β) = √(diag((XᵀX)⁻¹)·s²)
t = β/SE(β)；p = 2·P(T > |t|, df=n−k)
系数 95% CI = β ± t_{0.975,n−k}·SE(β)
R² = 1 − SS_res/SS_tot；调整 R² = 1 − (1−R²)(n−1)/(n−k)，k 为含截距的参数个数
F = [(SS_tot−SS_res)/(k−1)] / [SS_res/(n−k)]
```

实现见 `scripts/stats_lib.py::linear_regression`（仅 numpy/scipy，无 statsmodels）。残差正态性用 Shapiro-Wilk；异方差用 Breusch–Pagan 辅助回归（LM=n·R²_aux，渐近 χ²）；$R^2$ 的 95% CI 采用固定种子的整行重抽样 bootstrap 分位数。线性关系仍需结合残差—拟合值图判断，不能由某个 p 值单独证明。

## 6. 置信区间

- Cohen's d 的 95% CI（大样本近似）：
  ```
  SE = √[(n₁+n₂)/(n₁n₂) + d²/(2(n₁+n₂))]
  CI = d ± 1.96·SE
  ```
- Pearson r 的 95% CI：Fisher z 变换 `z = atanh(r)`，`SE = 1/√(n−3)`，反变换 `r = tanh(z ± 1.96·SE)`。
- 秩双列相关、η²、Kruskal–Wallis ε² 的 95% CI：在各组内有放回重抽样（固定种子 0，默认 1000 次），取 bootstrap 分布的 2.5% 与 97.5% 分位数；结果注明 `ci_method=within-group bootstrap percentile`。
- CI 含义：对总体参数的估计不确定范围，非个体取值范围。95% CI 不含无效值（均值差为 0、比值/OR 为 1）与 α=0.05 双侧检验结论一致；不一致时先查口径（单/双侧、校正前后、成对删除）。

## 7. 多重比较校正

- Holm-Bonferroni：逐步降法，控制族错误率 FWER；对三组及以上两两比较推荐。
- Benjamini-Hochberg：控制假发现率 FDR，适合探索性/高维分析。
- 报告校正前与校正后 p 值、所用方法。

## 8. 解读分级

- p 与 CI 一致支持 → 「支持存在差异/关联」。
- 临界（p 接近阈值、CI 跨越无效值但接近）→ 「证据有限，需更大样本」。
- 不支持 → 「未观察到有统计意义的差异」，不写「证明无差异」。
- p<0.05 不写「证明有效」；须与效应量大小和 CI 是否越过实际意义阈值一起判断。
