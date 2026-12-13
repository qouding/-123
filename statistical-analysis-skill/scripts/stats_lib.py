"""Reusable, dependency-light statistical helpers for research data analysis.

Only numpy / scipy / pandas / matplotlib are required. Effect sizes, Welch
ANOVA and multiple-comparison corrections are implemented directly so the
workflow does not depend on statsmodels.

Conventions:
  * sample standard deviation is ddof=1 throughout;
  * two-sided tests and two-sided 95% confidence intervals throughout;
  * every function returns plain Python/JSON-serialisable values where possible.
"""
from __future__ import annotations

import math
from typing import Iterable, List, Optional, Sequence, Tuple

import numpy as np
from scipy import stats

# --------------------------------------------------------------------------- #
# Missing values, outliers, duplicates
# --------------------------------------------------------------------------- #

def summarize_missing(df, sentinel_values=(None,), na_strings=("", "NA", "N/A", "#N/A", "nan", "NaN", "null")):
    """Count missingness per column.

    `na_strings` are replaced by NaN before counting. Sentinel numeric codes
    (e.g. -999) should be passed by the caller as explicit values and are NOT
    treated as missing automatically, to avoid treating a legitimate 0 as
    missing.
    """
    import pandas as pd
    work = df.copy()
    for col in work.columns:
        if work[col].dtype == object:
            work[col] = work[col].replace(na_strings, np.nan)
    per_column = {col: int(work[col].isna().sum()) for col in work.columns}
    return {
        "n_rows": int(len(df)),
        "n_cols": int(len(df.columns)),
        "per_column": per_column,
        "per_column_pct": {c: round(v / len(df) * 100, 3) for c, v in per_column.items()},
    }


def detect_outliers_iqr(x: Sequence[float], k: float = 1.5) -> List[dict]:
    x = np.asarray(x, dtype=float)
    x = x[~np.isnan(x)]
    q1, q3 = np.percentile(x, [25, 75])
    iqr = q3 - q1
    lo, hi = q1 - k * iqr, q3 + k * iqr
    return [{"value": float(v), "criterion": "iqr", "threshold": [float(lo), float(hi)]}
            for v in x if v < lo or v > hi]


def detect_outliers_mad(x: Sequence[float], k: float = 3.0) -> List[dict]:
    x = np.asarray(x, dtype=float)
    x = x[~np.isnan(x)]
    med = np.median(x)
    mad = np.median(np.abs(x - med))
    if mad == 0:
        return []
    score = 0.6745 * (x - med) / mad
    return [{"value": float(v), "criterion": "mad", "z": float(z)}
            for v, z in zip(x, score) if abs(z) > k]


def describe_numeric(x: Sequence[float], ddof: int = 1) -> dict:
    x = np.asarray(x, dtype=float)
    valid = x[~np.isnan(x)]
    n = int(len(valid))
    if n == 0:
        return {"n": 0, "missing": int(len(x)), "mean": None, "sd": None,
                "median": None, "iqr": None, "min": None, "max": None,
                "q1": None, "q3": None, "skew": None, "kurtosis": None}
    q1, q2, q3 = np.percentile(valid, [25, 50, 75])
    return {
        "n": n,
        "missing": int(len(x) - n),
        "mean": float(np.mean(valid)),
        "sd": float(np.std(valid, ddof=ddof)),
        "median": float(q2),
        "iqr": float(q3 - q1),
        "min": float(np.min(valid)),
        "max": float(np.max(valid)),
        "q1": float(q1),
        "q3": float(q3),
        "skew": float(stats.skew(valid)) if n >= 3 else None,
        "kurtosis": float(stats.kurtosis(valid)) if n >= 4 else None,
    }


# --------------------------------------------------------------------------- #
# Assumption checks
# --------------------------------------------------------------------------- #

def check_normality(x: Sequence[float], n: int = None) -> dict:
    x = np.asarray(x, dtype=float)
    x = x[~np.isnan(x)]
    n = int(n or len(x))
    if len(x) < 3:
        return {"test": "shapiro", "statistic": None, "p_value": None,
                "conclusion": "insufficient_data", "note": "n<3, cannot test normality"}
    # Shapiro-Wilk for n <= 5000 (scipy limit); D'Agostino otherwise.
    if len(x) <= 5000:
        w, p = stats.shapiro(x)
        return {"test": "shapiro-wilk", "statistic": float(w), "p_value": float(p),
                "conclusion": "normal" if p >= 0.05 else "non_normal"}
    k2, p = stats.normaltest(x)
    return {"test": "dagostino-k2", "statistic": float(k2), "p_value": float(p),
            "conclusion": "normal" if p >= 0.05 else "non_normal"}


def check_homoscedasticity(groups: Sequence[Sequence[float]], center: str = "median") -> dict:
    """Levene (robust) by default; Bartlett as the parametric alternative."""
    groups = [np.asarray(g, dtype=float) for g in groups]
    groups = [g[~np.isnan(g)] for g in groups]
    usable = [g for g in groups if len(g) >= 2]
    if len(usable) < 2:
        return {"test": "levene", "statistic": None, "p_value": None,
                "conclusion": "insufficient_data", "note": "fewer than two groups with n>=2"}
    lev = stats.levene(*usable, center=center)
    out = {"test": "levene", "statistic": float(lev.statistic), "p_value": float(lev.pvalue),
           "conclusion": "equal_var" if lev.pvalue >= 0.05 else "unequal_var"}
    if all(len(g) >= 3 for g in usable):
        bt = stats.bartlett(*usable)
        out["bartlett"] = {"statistic": float(bt.statistic), "p_value": float(bt.pvalue),
                           "conclusion": "equal_var" if bt.pvalue >= 0.05 else "unequal_var"}
    return out


# --------------------------------------------------------------------------- #
# Inferential tests (thin wrappers returning consistent dicts)
# --------------------------------------------------------------------------- #

def ttest_two(g1, g2, paired: bool = False, equal_var: Optional[bool] = None) -> dict:
    g1 = np.asarray(g1, dtype=float)
    g2 = np.asarray(g2, dtype=float)
    if paired:
        mask = ~(np.isnan(g1) | np.isnan(g2))
        g1, g2 = g1[mask], g2[mask]
        r = stats.ttest_rel(g1, g2)
        return {"test": "paired_t", "statistic": float(r.statistic),
                "df": int(len(g1) - 1), "p_value": float(r.pvalue)}
    g1, g2 = g1[~np.isnan(g1)], g2[~np.isnan(g2)]
    if equal_var is None:
        equal_var = check_homoscedasticity([g1, g2])["conclusion"] == "equal_var"
    r = stats.ttest_ind(g1, g2, equal_var=bool(equal_var))
    return {"test": "welch_t" if not equal_var else "student_t",
            "statistic": float(r.statistic),
            "df": float(r.df) if hasattr(r, "df") else int(len(g1) + len(g2) - 2),
            "p_value": float(r.pvalue)}


def mannwhitney(g1, g2, paired: bool = False) -> dict:
    g1 = np.asarray(g1, dtype=float)
    g2 = np.asarray(g2, dtype=float)
    if paired:
        mask = ~(np.isnan(g1) | np.isnan(g2))
        g1, g2 = g1[mask], g2[mask]
        r = stats.wilcoxon(g1, g2)
        return {"test": "wilcoxon_signed_rank", "statistic": float(r.statistic),
                "p_value": float(r.pvalue), "note": "test on paired differences"}
    g1, g2 = g1[~np.isnan(g1)], g2[~np.isnan(g2)]
    r = stats.mannwhitneyu(g1, g2, alternative="two-sided")
    return {"test": "mann_whitney_u", "statistic": float(r.statistic),
            "p_value": float(r.pvalue), "n1": int(len(g1)), "n2": int(len(g2))}


def anova(groups, welch: bool = False) -> dict:
    groups = [np.asarray(g, dtype=float)[~np.isnan(np.asarray(g, dtype=float))] for g in groups]
    if welch:
        k = len(groups)
        ni = np.array([len(g) for g in groups])
        mi = np.array([np.mean(g) for g in groups])
        vi = np.array([np.var(g, ddof=1) for g in groups])
        wi = ni / vi
        grand = np.sum(wi * mi) / np.sum(wi)
        numerator = np.sum(wi * (mi - grand) ** 2) / (k - 1)
        lam = np.sum((1 - wi / np.sum(wi)) ** 2 / (ni - 1))
        denominator = 1 + 2 * (k - 2) / (k ** 2 - 1) * lam
        f = numerator / denominator
        df1 = k - 1
        df2 = 1 / (3 / (k ** 2 - 1) * lam)
        p = float(stats.f.sf(f, df1, df2))
        return {"test": "welch_anova", "statistic": float(f), "df": [int(df1), float(df2)],
                "p_value": p}
    r = stats.f_oneway(*groups)
    df1 = len(groups) - 1
    df2 = int(sum(len(g) for g in groups) - len(groups))
    return {"test": "one_way_anova", "statistic": float(r.statistic),
            "df": [df1, df2], "p_value": float(r.pvalue)}


def kruskal(groups) -> dict:
    groups = [np.asarray(g, dtype=float)[~np.isnan(np.asarray(g, dtype=float))] for g in groups]
    r = stats.kruskal(*groups)
    return {"test": "kruskal_wallis", "statistic": float(r.statistic),
            "df": int(len(groups) - 1), "p_value": float(r.pvalue)}


def friedman(groups) -> dict:
    import pandas as pd
    df = pd.DataFrame({i: np.asarray(g, dtype=float) for i, g in enumerate(groups)}).dropna()
    r = stats.friedmanchisquare(*[df[c].values for c in df.columns])
    return {"test": "friedman", "statistic": float(r.statistic),
            "df": int(len(groups) - 1), "p_value": float(r.pvalue), "n": int(len(df))}


def chisq(contingency) -> dict:
    contingency = np.asarray(contingency, dtype=float)
    expected = np.outer(contingency.sum(axis=1), contingency.sum(axis=0)) / contingency.sum()
    if np.any(expected < 5):
        r = stats.fisher_exact if contingency.shape == (2, 2) else None
        if r is None:
            return {"test": "chi_square_not_run", "note": "expected counts <5 and table is not 2x2; use exact test or merge categories",
                    "expected_min": float(expected.min())}
        odds, p = stats.fisher_exact(contingency.astype(int))
        return {"test": "fisher_exact", "statistic": float(odds), "p_value": float(p), "note": "odds ratio reported as statistic"}
    r = stats.chi2_contingency(contingency, correction=False)
    return {"test": "chi_square", "statistic": float(r.statistic),
            "df": int(r.dof), "p_value": float(r.pvalue), "expected_min": float(expected.min())}


def correlation(x, y, method: str = "auto") -> dict:
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    mask = ~(np.isnan(x) | np.isnan(y))
    x, y = x[mask], y[mask]
    if method == "auto":
        method = "pearson"
    if method == "pearson":
        r, p = stats.pearsonr(x, y)
    else:
        r, p = stats.spearmanr(x, y)
    return {"test": f"{method}_correlation", "statistic": float(r), "n": int(len(x)),
            "p_value": float(p)}


# --------------------------------------------------------------------------- #
# Effect sizes and confidence intervals
# --------------------------------------------------------------------------- #

def cohens_d(g1, g2, paired: bool = False, hedges: bool = True) -> dict:
    g1 = np.asarray(g1, dtype=float)
    g2 = np.asarray(g2, dtype=float)
    if paired:
        mask = ~(np.isnan(g1) | np.isnan(g2))
        g1, g2 = g1[mask], g2[mask]
        d = float(np.mean(g1 - g2) / (np.std(g1 - g2, ddof=1) or np.nan))
        n1 = n2 = int(len(g1))
        name = "cohens_dz"
    else:
        g1, g2 = g1[~np.isnan(g1)], g2[~np.isnan(g2)]
        n1, n2 = len(g1), len(g2)
        s1, s2 = np.var(g1, ddof=1), np.var(g2, ddof=1)
        sp = math.sqrt(((n1 - 1) * s1 + (n2 - 1) * s2) / (n1 + n2 - 2)) if (n1 + n2 - 2) > 0 else np.nan
        d = float((np.mean(g1) - np.mean(g2)) / sp) if sp and sp > 0 else float("nan")
        name = "cohens_d"
    if hedges and not paired:
        g = d * (1 - 3 / (4 * (n1 + n2) - 9)) if (4 * (n1 + n2) - 9) != 0 else d
        name = "hedges_g"
    else:
        g = d
    # SE and 95% CI (non-central approximation via large-sample variance)
    se = math.sqrt((n1 + n2) / (n1 * n2) + g ** 2 / (2 * (n1 + n2))) if n1 and n2 else float("nan")
    ci_low = g - 1.959964 * se
    ci_high = g + 1.959964 * se
    return {"name": name, "value": float(g), "ci_low": float(ci_low), "ci_high": float(ci_high),
            "n1": int(n1), "n2": int(n2), "direction": "group1_minus_group2"}


def _bootstrap_percentile_ci(values, seed=0):
    values = np.asarray([v for v in values if np.isfinite(v)], dtype=float)
    if len(values) < 100:
        return None, None
    lo, hi = np.percentile(values, [2.5, 97.5])
    return float(lo), float(hi)


def rank_biserial(g1, g2, n_boot: int = 1000, seed: int = 0) -> dict:
    g1 = np.asarray(g1, dtype=float)
    g2 = np.asarray(g2, dtype=float)
    g1, g2 = g1[~np.isnan(g1)], g2[~np.isnan(g2)]
    u = stats.mannwhitneyu(g1, g2, alternative="two-sided").statistic
    n1, n2 = len(g1), len(g2)
    r = 1 - 2 * u / (n1 * n2)
    rng = np.random.default_rng(seed)
    boots = []
    for _ in range(n_boot):
        b1 = rng.choice(g1, size=n1, replace=True)
        b2 = rng.choice(g2, size=n2, replace=True)
        bu = stats.mannwhitneyu(b1, b2, alternative="two-sided").statistic
        boots.append(1 - 2 * bu / (n1 * n2))
    lo, hi = _bootstrap_percentile_ci(boots)
    return {"name": "rank_biserial_r", "value": float(r), "ci_low": lo, "ci_high": hi,
            "ci_method": "within-group bootstrap percentile", "ci_level": 0.95,
            "direction": "negative means group1 tends larger; positive means group2 tends larger"}


def eta_squared_anova(groups, n_boot: int = 1000, seed: int = 0) -> dict:
    groups = [np.asarray(g, dtype=float)[~np.isnan(np.asarray(g, dtype=float))] for g in groups]
    def calc(gs):
        allv = np.concatenate(gs)
        grand = np.mean(allv)
        ss_between = sum(len(g) * (np.mean(g) - grand) ** 2 for g in gs)
        ss_total = float(np.sum((allv - grand) ** 2))
        return float(ss_between / ss_total) if ss_total > 0 else float("nan")
    eta2 = calc(groups)
    rng = np.random.default_rng(seed)
    boots = [calc([rng.choice(g, size=len(g), replace=True) for g in groups]) for _ in range(n_boot)]
    lo, hi = _bootstrap_percentile_ci(boots)
    return {"name": "eta_squared", "value": eta2, "ci_low": lo, "ci_high": hi,
            "ci_method": "within-group bootstrap percentile", "ci_level": 0.95,
            "interpretation": "proportion of total variance explained by group"}


def epsilon_squared_kruskal(groups, n_boot: int = 1000, seed: int = 0) -> dict:
    groups = [np.asarray(g, dtype=float)[~np.isnan(np.asarray(g, dtype=float))] for g in groups]
    n = sum(len(g) for g in groups)
    def calc(gs):
        h = stats.kruskal(*gs).statistic
        return h / (n - 1) if n > 1 else float("nan")
    eps = calc(groups)
    rng = np.random.default_rng(seed)
    boots = [calc([rng.choice(g, size=len(g), replace=True) for g in groups]) for _ in range(n_boot)]
    lo, hi = _bootstrap_percentile_ci(boots)
    return {"name": "epsilon_squared", "value": float(eps), "ci_low": lo, "ci_high": hi,
            "ci_method": "within-group bootstrap percentile", "ci_level": 0.95,
            "interpretation": "proportion of variance in ranks explained by group"}


def cramers_v(contingency) -> dict:
    contingency = np.asarray(contingency, dtype=float)
    n = contingency.sum()
    chi2 = stats.chi2_contingency(contingency, correction=False).statistic
    k = min(contingency.shape)
    v = math.sqrt(chi2 / (n * (k - 1))) if n * (k - 1) > 0 else float("nan")
    return {"name": "cramers_v", "value": float(v)}


def pearson_r_ci(r: float, n: int) -> dict:
    z = math.atanh(r)
    se = 1 / math.sqrt(n - 3) if n > 3 else float("nan")
    lo = math.tanh(z - 1.959964 * se)
    hi = math.tanh(z + 1.959964 * se)
    return {"ci_low": float(lo), "ci_high": float(hi), "method": "fisher_z"}


# --------------------------------------------------------------------------- #
# Multiple-comparison correction
# --------------------------------------------------------------------------- #

def holm_bonferroni(p_values: Sequence[float]) -> List[float]:
    """Holm-Bonferroni adjusted p-values (step-down; controls FWER)."""
    p = np.asarray(p_values, dtype=float)
    n = len(p)
    order = np.argsort(p)
    adjusted = np.empty(n, dtype=float)
    for rank, idx in enumerate(order):
        adjusted[idx] = min(1.0, p[idx] * (n - rank))
    # enforce monotonicity (step-down)
    for i in range(1, n):
        if adjusted[order[i]] < adjusted[order[i - 1]]:
            adjusted[order[i]] = adjusted[order[i - 1]]
    return [float(v) for v in adjusted]


def benjamini_hochberg(p_values: Sequence[float]) -> List[float]:
    """Benjamini-Hochberg FDR-adjusted p-values."""
    p = np.asarray(p_values, dtype=float)
    n = len(p)
    order = np.argsort(p)[::-1]
    adjusted = np.empty(n, dtype=float)
    prev = 1.0
    for i, idx in enumerate(order):
        rank = n - i
        q = min(1.0, p[idx] * n / rank)
        q = min(prev, q)
        adjusted[idx] = q
        prev = q
    return [float(v) for v in adjusted]


# --------------------------------------------------------------------------- #
# Linear regression (OLS via normal equations; no statsmodels required)
# --------------------------------------------------------------------------- #

def linear_regression(X, y, feature_names=None, intercept: bool = True, alpha: float = 0.05,
                      n_boot: int = 500, seed: int = 0) -> dict:
    """Ordinary least squares on continuous predictors.

    Returns per-coefficient estimate, SE, t, p, and (1-alpha) CI, plus
    R^2, adjusted R^2, F statistic and its p-value. Missing rows are dropped
    (pairwise complete for the design matrix and outcome).
    """
    X = np.asarray(X, dtype=float)
    y = np.asarray(y, dtype=float).ravel()
    if X.ndim == 1:
        X = X.reshape(-1, 1)
    mask = ~np.isnan(y)
    if X.shape[1] >= 1:
        mask = mask & ~np.any(np.isnan(X), axis=1)
    X, y = X[mask], y[mask]
    n = int(len(y))
    if feature_names is None:
        feature_names = [f"x{i + 1}" for i in range(X.shape[1])]
    if intercept:
        Xd = np.column_stack([np.ones(n), X]) if n else X
        names = ["intercept"] + list(feature_names)
    else:
        Xd = X
        names = list(feature_names)
    k = int(Xd.shape[1])
    if n <= k:
        return {"error": "insufficient data: n <= number of parameters", "n": n, "k": k}
    beta, *_ = np.linalg.lstsq(Xd, y, rcond=None)
    resid = y - Xd @ beta
    dof = n - k
    s2 = float(resid @ resid) / dof
    xtx_inv = np.linalg.pinv(Xd.T @ Xd)
    se = np.sqrt(np.diag(xtx_inv) * s2)
    with np.errstate(divide="ignore", invalid="ignore"):
        tvals = beta / se
        pvals = 2.0 * stats.t.sf(np.abs(tvals), dof)
    for i, (b, s) in enumerate(zip(beta, se)):
        if s == 0:
            pvals[i] = 0.0 if abs(b) > 0 else 1.0
    tcrit = stats.t.ppf(1 - alpha / 2, dof)
    ss_tot = float(np.sum((y - np.mean(y)) ** 2))
    ss_res = float(resid @ resid)
    r2 = float(1 - ss_res / ss_tot) if ss_tot > 0 else None
    adj_r2 = float(1 - (1 - r2) * (n - 1) / (n - k)) if r2 is not None and n - k > 0 else None
    if ss_res == 0 and ss_tot > 0:
        f, f_p = None, 0.0  # perfect fit; F is undefined because residual variance is zero
    elif k > 1 and dof > 0 and ss_res > 0:
        f = float((ss_tot - ss_res) / (k - 1) / (ss_res / dof))
        f_p = float(stats.f.sf(f, k - 1, dof))
    else:
        f, f_p = None, None
    residual_normality = (check_normality(resid) if np.std(resid) > 0 else
                          {"test": None, "statistic": None, "p_value": None,
                           "conclusion": "not_assessable", "note": "zero residual variance"})
    heteroscedasticity = {"test": "breusch_pagan", "statistic": None, "p_value": None,
                          "conclusion": "not_assessable"}
    if ss_res > 0 and k > 1:
        aux_y = resid ** 2
        aux_beta, *_ = np.linalg.lstsq(Xd, aux_y, rcond=None)
        aux_resid = aux_y - Xd @ aux_beta
        aux_ss_tot = float(np.sum((aux_y - np.mean(aux_y)) ** 2))
        if aux_ss_tot > 0:
            aux_r2 = max(0.0, 1 - float(aux_resid @ aux_resid) / aux_ss_tot)
            lm = n * aux_r2
            heteroscedasticity = {"test": "breusch_pagan", "statistic": float(lm),
                                  "p_value": float(stats.chi2.sf(lm, k - 1)),
                                  "conclusion": "heteroscedastic" if stats.chi2.sf(lm, k - 1) < 0.05 else "no_evidence"}
    r2_lo = r2_hi = None
    if n_boot and r2 is not None:
        rng = np.random.default_rng(seed)
        boot_r2 = []
        for _ in range(n_boot):
            idx = rng.integers(0, n, size=n)
            xb, yb = Xd[idx], y[idx]
            bb, *_ = np.linalg.lstsq(xb, yb, rcond=None)
            rb = yb - xb @ bb
            ssb_tot = float(np.sum((yb - np.mean(yb)) ** 2))
            if ssb_tot > 0:
                boot_r2.append(1 - float(rb @ rb) / ssb_tot)
        r2_lo, r2_hi = _bootstrap_percentile_ci(boot_r2)
    return {
        "n": n, "k": k, "dof": dof,
        "coefficients": [
            {"name": nm, "estimate": float(b), "se": float(s), "t": float(t) if np.isfinite(t) else None,
             "p_value": float(p) if np.isfinite(p) else None,
             "ci_low": float(b - tcrit * s), "ci_high": float(b + tcrit * s)}
            for nm, b, s, t, p in zip(names, beta, se, tvals, pvals)
        ],
        "r_squared": r2, "adjusted_r_squared": adj_r2,
        "r_squared_ci_low": r2_lo, "r_squared_ci_high": r2_hi,
        "r_squared_ci_method": "row-resampling bootstrap percentile",
        "diagnostics": {"residual_normality": residual_normality,
                        "heteroscedasticity": heteroscedasticity,
                        "linearity": "inspect residual-versus-fitted plot; not established by a p-value alone"},
        "f_statistic": f, "f_p_value": f_p,
    }


# --------------------------------------------------------------------------- #
# Test selection
# --------------------------------------------------------------------------- #

def select_test(groups, paired: bool, normality: dict, homoscedasticity: dict) -> str:
    """Return a recommended test name given assumption check results."""
    k = len(groups)
    normal = all(c.get("conclusion") == "normal" for c in normality.get("groups", [{}])) if normality else True
    equal_var = homoscedasticity.get("conclusion") == "equal_var" if homoscedasticity else True
    if paired:
        return "friedman" if k > 2 else ("paired_t" if normal else "wilcoxon_signed_rank")
    if k == 2:
        if normal and equal_var:
            return "student_t"
        if normal:
            return "welch_t"
        return "mann_whitney_u"
    if normal and equal_var:
        return "one_way_anova"
    if normal:
        return "welch_anova"
    return "kruskal_wallis"
