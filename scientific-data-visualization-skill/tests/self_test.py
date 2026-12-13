#!/usr/bin/env python3
"""Deterministic self-tests for the visualization skill's engines.

Every claim this package makes about its scripts is reproduced here. Negative
controls (a check that must fail) are included so the tests cannot pass by
accident. Runs offline with the declared toolchain only.

Usage:
  python tests/self_test.py
Exits 0 when all tests pass, 1 otherwise.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "scripts")
sys.path.insert(0, SCRIPTS)

import contract  # noqa: E402
import figure_contract  # noqa: E402
import gain_check  # noqa: E402
import stats_helper  # noqa: E402
import vizlib  # noqa: E402

HAS_PANDAS = True
try:
    import data_audit  # noqa: E402
except ImportError:
    HAS_PANDAS = False

CASE = {
    "case_id": "SELF-1",
    "title": "self-test",
    "output_contract": {
        "summary": "string",
        "key_findings": ["string"],
        "confidence": "low|medium|high",
    },
    "deliverables": ["f.csv"],
}


def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  PASS  {name}")
    else:
        FAIL += 1
        print(f"  FAIL  {name}")


def test_contract():
    print("[contract]")
    skel = contract.skeleton_for(CASE)
    check("skeleton carries case_id", skel.get("case_id") == "SELF-1")
    check("skeleton has every contract key",
          all(k in skel for k in CASE["output_contract"]))
    ok_result = {"case_id": "SELF-1", "summary": "done",
                 "key_findings": ["a"], "confidence": "high"}
    check("verify passes complete result", contract.verify(CASE, ok_result) == [])
    bad = {"case_id": "WRONG", "summary": "TODO", "key_findings": [], "confidence": "nope"}
    fails = contract.verify(CASE, bad)
    check("negative: case_id mismatch fails", any("case_id mismatch" in f for f in fails))
    check("negative: placeholder fails", any("placeholder" in f for f in fails))
    check("negative: bad enum fails", any("not in" in f for f in fails))


def test_data_audit():
    print("[data_audit]")
    if not HAS_PANDAS:
        print("  SKIP  (pandas unavailable)")
        return
    with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False) as fh:
        fh.write("x,label\n0,未检测\n1.5,ok\n0,未检测\n")
        path = fh.name
    df = data_audit.load_table(path, None)
    rep = data_audit.audit(df)
    os.unlink(path)
    x = rep["columns"]["x"]
    lab = rep["columns"]["label"]
    check("zero_count counts real zeros", x["zero_count"] == 2)
    check("missing tokens distinguish 未检测 from zero",
          lab["missing"]["tokens"].get("未检测") == 2)
    check("duplicate row detected", rep["duplicate_rows"] == 1)


def test_vizlib():
    print("[vizlib]")
    r = vizlib.suggest_chart("categorical", "continuous", "compare")
    check("compare -> bar chart", any("bar" in s for s in r["recommend"]))
    check("compare rejects pie", "pie" in " ".join(r["reject"]).lower())
    d = vizlib.suggest_chart("continuous", None, "distribution")
    check("distribution rejects pie (negative)",
          "pie" in " ".join(d["reject"]).lower())
    ok, _ = vizlib.greyscale_check(vizlib.GREYSAFE)
    check("greysafe palette passes greyscale check", ok)
    ok2, _ = vizlib.greyscale_check(["#000000", "#000000"])
    check("negative: identical colours fail greyscale check", not ok2)
    check("significance marker", vizlib.significance_marker(0.003) == "**")
    check("significance ns", vizlib.significance_marker(0.3) == "ns")


def test_gain_check():
    print("[gain_check]")
    with tempfile.TemporaryDirectory() as td:
        src = os.path.join(td, "data.csv")
        with open(src, "w", encoding="utf-8") as fh:
            fh.write("run,yield_pct\nA,42.1\nB,51.8\n")
        corpus, ident = gain_check._collect_source(td)
        corpus = corpus + gain_check._recompute_csv_stats(td)
        ans = {"summary": "yield_B = 51.8, fabricated = 999.9",
               "key_findings": ["B > A"]}
        g = gain_check.grounding(ans, corpus)
        check("grounded number found", 51.8 in [v for v in corpus if abs(v - 51.8) < 0.5])
        check("negative: fabricated number ungrounded", 999.9 in g["ungrounded"])


def test_figure_contract():
    print("[figure_contract]")
    m = figure_contract.init_manifest()
    check("init has all required fields",
          all(k in m for k in figure_contract.REQUIRED))
    check("empty manifest fails check (negative)",
          len(figure_contract._check_fields(m)) > 0)
    filled = dict(m)
    filled.update({
        "case_id": "T", "chart_type": "bar", "analysis_goal": "comparison",
        "x_label": "group", "y_label": "yield (%)", "legend": "group",
        "error_bar": {"kind": "SD", "n": 3, "declared": True},
        "significance": {"test": "Welch t", "alpha": 0.05, "markers": "ns", "effect_size": "d"},
        "palette": {"hexes": ["#0072B2"], "cvd_safe": True, "greyscale_note": "x"},
        "color_scale_range": "n/a", "panel_labels": ["a"], "caption": "caption",
        "data_source": "d.csv", "plotted_values": []})
    check("filled manifest passes check", figure_contract._check_fields(filled) == [])


def test_stats_helper():
    print("[stats_helper]")
    desc = stats_helper.describe([1.0, 2.0, 3.0])
    check("describe computes n/mean/sd", desc["n"] == 3 and abs(desc["mean"] - 2.0) < 1e-9
          and desc["sd"] is not None)
    cmp = stats_helper.compare([1.0, 2.0, 3.0], [4.0, 5.0, 6.0], ("A", "B"))
    check("compare has group summaries", "groups" in cmp and "A" in cmp["groups"])


def test_figure_qa():
    print("[figure_qa (png geometry)]")
    # read_png_geometry lives in vizlib; exercised with a real PNG here.
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(3.5, 2.0))
        ax.bar([1, 2], [1, 2])
        with tempfile.TemporaryDirectory() as td:
            good = os.path.join(td, "good.png")
            low = os.path.join(td, "low.png")
            fig.savefig(good, dpi=300)
            fig.savefig(low, dpi=72)
            w, h, dpi_good = vizlib.read_png_geometry(good)
            _, _, dpi_low = vizlib.read_png_geometry(low)
            check("good PNG >= 300 dpi", dpi_good is not None and dpi_good >= 300)
            check("negative: low-dpi PNG flagged", dpi_low is not None and dpi_low < 300)
        plt.close("all")
    except ImportError:
        print("  SKIP  (matplotlib unavailable)")


def main():
    global PASS, FAIL
    PASS = FAIL = 0
    test_contract()
    test_data_audit()
    test_vizlib()
    test_gain_check()
    test_figure_contract()
    test_stats_helper()
    test_figure_qa()
    print(f"\n{FAIL} failures, {PASS + FAIL} assertions")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
