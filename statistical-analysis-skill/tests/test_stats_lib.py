#!/usr/bin/env python3
"""Unit tests for stats_lib.py against hand-computed golden values.

Run:  python tests/test_stats_lib.py
Requires only numpy + scipy (already in the runtime).
"""
from __future__ import annotations

import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import stats_lib as SL

PASS = 0


def approx(a, b, tol=1e-6):
    return abs(a - b) <= tol


def check(name, cond):
    global PASS
    if not cond:
        raise AssertionError(f"FAIL: {name}")
    PASS += 1
    print(f"  ok: {name}")


def test_cohens_d():
    d = SL.cohens_d([1.0, 2.0, 3.0], [4.0, 5.0, 6.0])
    # means 2 vs 5, pooled sd = 1, d = -3; hedges g = -3*(1-3/15) = -2.4
    check("cohens_d value", approx(d["value"], -2.4))
    check("cohens_d name is hedges_g", d["name"] == "hedges_g")


def test_holm():
    adj = SL.holm_bonferroni([0.01, 0.02, 0.03])
    check("holm [0.03,0.04,0.04]", all(approx(a, b) for a, b in zip(adj, [0.03, 0.04, 0.04])))


def test_bh():
    adj = SL.benjamini_hochberg([0.01, 0.02, 0.03])
    check("bh [0.03,0.03,0.03]", all(approx(a, 0.03) for a in adj))


def test_pearson_r_ci():
    ci = SL.pearson_r_ci(0.0, 30)
    z = 1.959964 / math.sqrt(27)
    lo, hi = math.tanh(-z), math.tanh(z)
    check("pearson ci lo", approx(ci["ci_low"], lo))
    check("pearson ci hi", approx(ci["ci_high"], hi))


def test_cramers_v():
    v = SL.cramers_v([[10, 0], [0, 10]])
    check("cramers_v perfect assoc = 1", approx(v["value"], 1.0))


def test_eta_squared():
    eta = SL.eta_squared_anova([[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]])
    # ss_between = 13.5, ss_total = 17.5 -> 0.771428...
    check("eta_squared", approx(eta["value"], 13.5 / 17.5))


def test_anova():
    r = SL.anova([[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]])
    check("anova F", approx(r["statistic"], 13.5))
    check("anova df", r["df"] == [1, 4])


def test_outliers_and_missing():
    import pandas as pd
    df = pd.DataFrame({"a": [1.0, 2.0], "b": [np.nan, 3.0]})
    s = SL.summarize_missing(df, na_strings=())
    check("summarize_missing counts NaN", s["per_column"]["b"] == 1)
    out = SL.detect_outliers_iqr([1.0, 2.0, 3.0, 100.0])
    check("iqr detects 100", any(o["value"] == 100.0 for o in out))


def test_select_test():
    groups = [[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]]
    norm = {"groups": [{"conclusion": "normal"}, {"conclusion": "normal"}]}
    homo = {"conclusion": "equal_var"}
    check("select student_t", SL.select_test(groups, False, norm, homo) == "student_t")
    norm_nn = {"groups": [{"conclusion": "non_normal"}, {"conclusion": "normal"}]}
    check("select mann_whitney_u", SL.select_test(groups, False, norm_nn, homo) == "mann_whitney_u")
    check("select kruskal (3 groups non-normal)",
          SL.select_test([groups[0], groups[1], groups[0]], False,
                         {"groups": [{"conclusion": "non_normal"}] * 3}, homo) == "kruskal_wallis")


def test_linear_regression():
    # y = 2 + 3x exactly -> intercept 2, slope 3, R^2 = 1
    x = np.array([0.0, 1.0, 2.0, 3.0])
    y = 2.0 + 3.0 * x
    r = SL.linear_regression(x, y, feature_names=["x"])
    check("regression intercept", approx(r["coefficients"][0]["estimate"], 2.0))
    check("regression slope", approx(r["coefficients"][1]["estimate"], 3.0))
    check("regression r2=1", approx(r["r_squared"], 1.0))
    check("regression n", r["n"] == 4)
    check("regression has CI", r["coefficients"][1]["ci_low"] is not None)


if __name__ == "__main__":
    for fn in [test_cohens_d, test_holm, test_bh, test_pearson_r_ci, test_cramers_v,
               test_eta_squared, test_anova, test_outliers_and_missing, test_select_test,
               test_linear_regression]:
        fn()
    print(f"\n{PASS} checks passed.")
