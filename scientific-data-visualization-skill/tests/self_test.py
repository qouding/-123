#!/usr/bin/env python3
"""Deterministic self-tests and negative controls for the visualization skill.

Runs offline with the declared scientific-python toolchain. These tests validate
tool behavior; they do not replace correctness review on formal cases.

Usage: PYTHONDONTWRITEBYTECODE=1 python tests/self_test.py
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "scripts")
sys.path.insert(0, SCRIPTS)

import contract  # noqa: E402
import data_audit  # noqa: E402
import figure_contract  # noqa: E402
import gain_check  # noqa: E402
import render_figure  # noqa: E402
import stats_helper  # noqa: E402
import vizlib  # noqa: E402

CASE = {
    "case_id": "SELF-1",
    "title": "self-test",
    "output_contract": {"summary": "string", "key_findings": ["string"],
                        "confidence": "low|medium|high"},
    "deliverables": ["f.csv"],
}
PASS = 0
FAIL = 0


def check(name, condition):
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  PASS  {name}")
    else:
        FAIL += 1
        print(f"  FAIL  {name}")


def valid_result():
    return {"case_id": "SELF-1", "summary": "done", "key_findings": ["a"],
            "confidence": "high", "status": "ok", "sources": ["input.csv"],
            "uncertainty": [], "change_records": []}


def test_contract():
    print("[contract]")
    skel = contract.skeleton_for(CASE)
    check("skeleton carries case_id", skel.get("case_id") == "SELF-1")
    check("skeleton has every contract key", all(k in skel for k in CASE["output_contract"]))
    check("enum skeleton is not a prefilled answer", skel["confidence"] is None)
    check("initial result is honest partial", contract.initial_result(CASE)["status"] == "partial")
    check("complete result passes", contract.verify(CASE, valid_result()) == [])
    bad = {"case_id": "WRONG", "summary": "TODO", "key_findings": [], "confidence": "nope",
           "status": "ok", "sources": [], "uncertainty": [], "change_records": []}
    failures = contract.verify(CASE, bad)
    check("negative: case_id mismatch fails", any("case_id mismatch" in f for f in failures))
    check("negative: placeholder fails", any("placeholder" in f for f in failures))
    check("negative: bad enum fails", any("expected one of" in f for f in failures))
    with tempfile.TemporaryDirectory() as td:
        check("negative: missing deliverable fails",
              any("missing deliverable" in f for f in contract.verify(CASE, valid_result(), td)))
        with open(os.path.join(td, "f.csv"), "w", encoding="utf-8") as fh:
            fh.write("x\n1\n")
        check("existing nonempty deliverable passes", contract.verify(CASE, valid_result(), td) == [])
    nested_case = {"case_id": "N", "output_contract": {"items": [{"name": "string"}]}}
    nested = {"case_id": "N", "items": [], "status": "ok", "sources": ["x"],
              "uncertainty": [], "change_records": []}
    check("negative: empty nested list fails", bool(contract.verify(nested_case, nested)))
    nested["items"] = [{"name": "x"}]
    check("nested object schema passes", contract.verify(nested_case, nested) == [])


def test_data_audit():
    print("[data_audit]")
    with tempfile.TemporaryDirectory() as td:
        source = os.path.join(td, "data.csv")
        cleaned = os.path.join(td, "clean.csv")
        audit_path = os.path.join(td, "audit.json")
        log_path = os.path.join(td, "changes.csv")
        with open(source, "w", encoding="utf-8") as fh:
            fh.write("x,label\n0,未检测\n1.5,ok\n0,未检测\n")
        args = ["--input", source, "--out", audit_path, "--cleaned", cleaned,
                "--changelog", log_path]
        data_audit.main(args)
        report = json.load(open(audit_path, encoding="utf-8"))
        check("identical measurement rows retained by default", len(pd.read_csv(cleaned)) == 3)
        check("duplicate policy recorded as retain", report["duplicate_policy"] == "retain")
        check("zero_count counts real zeros", report["columns"]["x"]["zero_count"] == 2)
        check("missing token is not zero", report["columns"]["label"]["missing"]["tokens"].get("未检测") == 2)
        check("duplicate row detected but not removed", report["duplicate_rows"] == 1 and report["removed_rows"] == 0)
        data_audit.main(args + ["--deduplicate"])
        check("explicit deduplication is available", len(pd.read_csv(cleaned)) == 2)
        check("change log stores original row values", '"x"' in open(log_path, encoding="utf-8").read())


def test_vizlib():
    print("[vizlib]")
    recommendation = vizlib.suggest_chart("categorical", "continuous", "compare")
    check("comparison recommends bar/box", any("bar" in s for s in recommendation["recommend"]))
    check("comparison rejects pie", "pie" in " ".join(recommendation["reject"]).lower())
    distribution = vizlib.suggest_chart("continuous", None, "distribution")
    check("distribution rejects pie", "pie" in " ".join(distribution["reject"]).lower())
    check("greysafe palette passes", vizlib.greyscale_check(vizlib.GREYSAFE)[0])
    check("negative: identical colours fail", not vizlib.greyscale_check(["#000000", "#000000"])[0])
    check("significance marker", vizlib.significance_marker(0.003) == "**")
    check("uncomputed test is not ns", vizlib.significance_marker(None) == "not_tested")
    vizlib.apply_style(width_cm=8.9)
    width_in, height_in = vizlib.plt.rcParams["figure.figsize"]
    check("figure width uses cm-to-inch conversion", abs(width_in - 8.9 / 2.54) < 1e-6)
    check("figure height uses the same unit conversion", abs(height_in - 8.9 * 0.75 / 2.54) < 1e-6)


def test_gain_check():
    print("[gain_check]")
    with tempfile.TemporaryDirectory() as td:
        with open(os.path.join(td, "data.csv"), "w", encoding="utf-8") as fh:
            fh.write("run,yield_pct\nA,42.1\nB,51.8\n")
        corpus, _ = gain_check._collect_source(td)
        corpus += gain_check._recompute_csv_stats(td)
        answer = {"summary": "B=51.8, fabricated=999.9", "key_findings": ["B > A"]}
        grounded = gain_check.grounding(answer, corpus)
        check("source value is grounded", 51.8 not in grounded["ungrounded"])
        check("negative: fabricated value is ungrounded", 999.9 in grounded["ungrounded"])


def test_figure_contract():
    print("[figure_contract]")
    manifest = figure_contract.init_manifest()
    check("init has required fields", all(k in manifest for k in figure_contract.REQUIRED))
    check("negative: empty manifest fails", bool(figure_contract._check_fields(manifest)))
    manifest.update({"case_id": "T", "chart_type": "bar", "analysis_goal": "comparison",
                     "x_label": "group", "y_label": "yield (%)", "legend": "group",
                     "error_bar": {"kind": "SD", "n": 3, "declared": True},
                     "significance": {"test": "not_tested", "alpha": 0.05,
                                      "markers": "not_tested", "effect_size": "n/a"},
                     "palette": {"hexes": ["#0072B2"], "cvd_safe": True, "greyscale_note": "labels"},
                     "color_scale_range": "n/a", "panel_labels": ["a"], "caption": "caption",
                     "data_source": "d.csv", "plotted_values": []})
    check("filled custom manifest passes", figure_contract._check_fields(manifest) == [])


def test_stats_helper():
    print("[stats_helper]")
    desc = stats_helper.describe([1.0, 2.0, 3.0])
    check("describe computes n/mean/sd", desc["n"] == 3 and desc["mean"] == 2.0 and desc["sd"] is not None)
    comparison = stats_helper.compare([1.0, 2.0, 3.0], [4.0, 5.0, 6.0], ("A", "B"))
    check("explicit two-group test computes effect and interval",
          "cohens_d" in comparison and "ci95" in comparison["mean_difference"])
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "groups.csv")
        pd.DataFrame({"g": ["A", "A", "B", "B", "C", "C", None],
                      "v": [1, 2, 3, 4, 5, 6, 7]}).to_csv(path, index=False)
        out = os.path.join(td, "stats.json")
        rc = stats_helper.main(["summarize", "--data", path, "--column", "v", "--group", "g",
                                "--test", "none", "--out", out])
        report = json.load(open(out, encoding="utf-8"))
        check("group summary succeeds", rc == 0 and report["used_n"] == 6)
        check("missing group is counted", report["excluded"]["missing_group"] == 1)
        check("default comparison is not_tested", report["comparison"]["status"] == "not_tested")
        rc = stats_helper.main(["summarize", "--data", path, "--column", "v", "--group", "g",
                                "--test", "kruskal", "--out", out])
        check("three-group omnibus test is supported", rc == 0 and
              json.load(open(out, encoding="utf-8"))["comparison"]["test"] == "kruskal")


def test_render_figure():
    print("[render_figure]")
    with tempfile.TemporaryDirectory() as td:
        frame = pd.DataFrame({"g": ["A"] * 3 + ["B"] * 3 + ["C"] * 3 + [None],
                              "x": list(range(10)),
                              "v": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]})
        source = os.path.join(td, "data.csv")
        frame.to_csv(source, index=False)
        out_base = os.path.join(td, "figure")
        args = render_figure.parse_args(["--data", source, "--kind", "bar", "--x", "g", "--y", "v",
                                         "--error", "sd", "--out", out_base])
        summary = render_figure.render(args)
        check("real figure pipeline passes QA", summary["qa"]["ok"])
        check("missing group excluded from plot", summary["input_n"] == 10 and summary["used_n"] == 9)
        check("all figure artifacts exist", all(os.path.getsize(out_base + suffix) > 0 for suffix in
              (".pdf", ".svg", ".png", ".caption.txt", ".stats.json", ".plot_data.csv",
               ".manifest.json", ".reproduce.json", ".plot.py", ".qa.json")))
        manifest = json.load(open(out_base + ".manifest.json", encoding="utf-8"))
        check("manifest derives plotted means from data", len(manifest["plotted_values"]) == 3)
        check("caption says no test was performed", "No significance test" in summary["caption"])
        check("PNG has publication resolution", summary["qa"]["effective_dpi"] >= 300)
        db = os.path.join(td, "data.sqlite")
        with sqlite3.connect(db) as con:
            frame.to_sql("measurements", con, index=False)
        loaded = render_figure.load_table(db, "measurements")
        check("SQLite input loads the requested table", len(loaded) == 10)


def main():
    test_contract()
    test_data_audit()
    test_vizlib()
    test_gain_check()
    test_figure_contract()
    test_stats_helper()
    test_render_figure()
    print(f"\n{FAIL} failures, {PASS + FAIL} assertions")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
