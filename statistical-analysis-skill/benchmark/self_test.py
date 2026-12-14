#!/usr/bin/env python3
"""End-to-end self-test benchmark for the statistical-analysis skill.

Uses deterministic synthetic data to check cleaning semantics, output-contract
completeness, three-group post-hoc correction, and honest failure artifacts.
This is a reproducibility check, not a replacement for the platform's cases.
Run: python benchmark/self_test.py
"""
from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
ANALYZE = ROOT / "scripts" / "analyze.py"


def build_dataset(seed=0):
    rng = np.random.default_rng(seed)
    n = 30
    df = pd.DataFrame({"id": range(1, 2 * n + 1), "group": ["A"] * n + ["B"] * n,
                       "outcome": np.concatenate([rng.normal(10.0, 2.0, n), rng.normal(12.0, 2.0, n)])})
    df.loc[0, "outcome"] = np.nan
    df.loc[5, "outcome"] = 100.0
    return pd.concat([df, df.iloc[1:2]], ignore_index=True)


def check(name, cond):
    if not cond:
        raise AssertionError(f"FAIL: {name}")
    print(f"  ok: {name}")


def schema_missing(template, actual, prefix=""):
    missing = []
    if isinstance(template, dict):
        if not isinstance(actual, dict):
            return [prefix or "<root>"]
        for key, value in template.items():
            path = f"{prefix}.{key}" if prefix else key
            if key not in actual:
                missing.append(path)
            else:
                missing.extend(schema_missing(value, actual[key], path))
    return missing


def run_case(tmp, name, cfg):
    path = tmp / f"{name}.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    out = tmp / f"out_{name}"
    proc = subprocess.run([sys.executable, str(ANALYZE), "--config", str(path),
                           "--out", str(out), "--seed", "0"], capture_output=True, text=True)
    return proc, out


def main():
    tmp = Path(tempfile.mkdtemp())
    df = build_dataset()
    data_path = tmp / "data.csv"
    df.to_csv(data_path, index=False)
    cfg = {"case_id": "self_test", "data": str(data_path), "outcome": ["outcome"],
           "group": "group", "task": "compare_groups"}
    proc, out = run_case(tmp, "base", cfg)
    check("base analysis exits 0", proc.returncode == 0)
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    template = json.loads((ROOT / "RESULT_TEMPLATE.json").read_text(encoding="utf-8"))
    check("all template top-level keys present", set(template) <= set(result))
    check("nested template schema present", schema_missing(template, result) == [])
    check("no nonstandard analysis wrapper", "analysis" not in result)
    check("status is ok for complete analysis", result["status"] == "ok")

    check("n_rows_raw == 61", result["input"]["n_rows_raw"] == 61)
    check("duplicate removed for independent records", result["cleaning"]["duplicates"]["exact"] == 1
          and result["cleaning"]["duplicates"]["removed"] == 1)
    check("n_rows_final == 60", result["cleaning"]["n_rows_final"] == 60)
    check("missing detected", result["cleaning"]["missing"]["per_column"]["outcome"] == 1)
    check("missing policy documented", result["cleaning"]["missing"]["method"] == "per_analysis_complete_case")
    outliers = result["cleaning"]["outliers"]["detected"]["outcome"]
    check("outlier flagged and retained", len(outliers["iqr"]) >= 1
          and result["cleaning"]["outliers"]["action"] == "flag_keep")
    check("top-level inference populated", result["inference"]["p_value"] is not None)
    check("top-level effect size populated", result["effect_size"]["value"] is not None)
    check("interpretation generated", bool(result["interpretation"]))
    check("input SHA-256 recorded", bool(result["input"]["files"][0].get("sha256")))
    cleaned = pd.read_csv(out / "cleaned_data.csv")
    check("group B median > group A median",
          cleaned[cleaned.group == "B"].outcome.median() > cleaned[cleaned.group == "A"].outcome.median())
    for name in ("cleaned_data.csv", "report.md", "run.log", "code/analyze.py", "code/stats_lib.py"):
        check(f"{name} exists", (out / name).exists())
    check("figures produced", len(result["figures"]) >= 2)

    contract_cfg = dict(cfg, output_contract=["case_id", "status", "inference", "effect_size", "required_but_unavailable"])
    proc, contract_out = run_case(tmp, "contract", contract_cfg)
    contract_result = json.loads((contract_out / "result.json").read_text(encoding="utf-8"))
    check("unknown required contract key is retained", "required_but_unavailable" in contract_result)
    check("null required field yields honest partial", contract_result["status"] == "partial"
          and any("required_but_unavailable" in x for x in contract_result["uncertainty"]))

    keep_cfg = dict(cfg, duplicate_policy="flag_keep",
                    duplicate_justification="synthetic test explicitly marks equal rows as legitimate observations")
    proc, keep_out = run_case(tmp, "keep", keep_cfg)
    kept = json.loads((keep_out / "result.json").read_text(encoding="utf-8"))
    check("explicit flag_keep retains one duplicate", proc.returncode == 0
          and kept["cleaning"]["n_rows_final"] == 61
          and kept["cleaning"]["duplicates"]["removed"] == 0)

    rng = np.random.default_rng(7)
    n = 20
    three = pd.DataFrame({"group": ["A"] * n + ["B"] * n + ["C"] * n,
                          "y": np.concatenate([rng.normal(0, 1, n), rng.normal(1, 1, n), rng.normal(2, 1, n)])})
    three_path = tmp / "three.csv"
    three.to_csv(three_path, index=False)
    three_cfg = {"case_id": "three", "data": str(three_path), "outcome": ["y"],
                 "group": "group", "task": "compare_groups"}
    proc, three_out = run_case(tmp, "three", three_cfg)
    three_result = json.loads((three_out / "result.json").read_text(encoding="utf-8"))
    comparisons = three_result["inference"]["comparisons"]
    check("three-group analysis exits 0", proc.returncode == 0)
    check("all three pairwise comparisons present", len(comparisons) == 3)
    check("pairwise comparisons retain outcome", all(c.get("outcome") == "y" for c in comparisons))
    check("Holm-adjusted p values present", all(c.get("p_adjusted") is not None for c in comparisons))
    check("pairwise effect sizes present", all(c.get("effect_size") for c in comparisons))
    check("correction declared", three_result["inference"]["multiple_comparison_correction"] == "holm")

    db_path = tmp / "regression.db"
    x = np.linspace(0, 1, 30)
    reg = pd.DataFrame({"x": x, "y": 2 + 3 * x})
    reg.to_sql("obs", sqlite3.connect(db_path), index=False)
    reg_cfg = {"case_id": "sqlite_reg", "data": str(db_path), "outcome": ["y"],
               "predictors": ["x"], "task": "regression"}
    proc, reg_out = run_case(tmp, "regression", reg_cfg)
    reg_result = json.loads((reg_out / "result.json").read_text(encoding="utf-8"))
    check("SQLite regression exits 0", proc.returncode == 0 and reg_result["status"] == "ok")
    check("SQLite auto-detects data table", reg_result["input"]["n_rows_raw"] == 30)
    check("regression recovers R2=1", abs(reg_result["effect_size"]["value"] - 1) < 1e-9)
    check("regression coefficient CI present", "x" in reg_result["confidence_intervals"]["y"])
    reg_coefficients = reg_result["inference"]["per_outcome"]["y"]["coefficients"]
    check("regression estimates and p values retained", all("estimate" in c and "p_value" in c for c in reg_coefficients))

    constant_path = tmp / "constant.csv"
    pd.DataFrame({"x": [1.0] * 12, "y": np.arange(12)}).to_csv(constant_path, index=False)
    proc, constant_out = run_case(tmp, "constant", {"case_id": "constant", "data": str(constant_path),
                                                   "outcome": ["x", "y"], "task": "correlate"})
    constant_text = (constant_out / "result.json").read_text(encoding="utf-8")
    constant_result = json.loads(constant_text)
    check("constant correlation is partial", constant_result["status"] == "partial")
    check("constant correlation emits no NaN token", "NaN" not in constant_text)
    check("correlation matrix retained", "correlation_matrix" in constant_result["inference"])
    check("constant correlation has no fabricated p", constant_result["inference"]["comparisons"][0]["inference"]["p_value"] is None)

    paired_cfg = dict(cfg, design="paired")
    proc, paired_out = run_case(tmp, "paired", paired_cfg)
    paired_result = json.loads((paired_out / "result.json").read_text(encoding="utf-8"))
    check("paired design without pair ID is partial", paired_result["status"] == "partial")
    check("paired design does not misuse independent posthoc", paired_result["inference"]["comparisons"] == [])
    check("paired design retains repeated observations", paired_result["cleaning"]["n_rows_final"] == 61)

    high_missing = df.copy()
    high_missing.loc[:18, "outcome"] = np.nan
    high_path = tmp / "high_missing.csv"
    high_missing.to_csv(high_path, index=False)
    high_cfg = dict(cfg, data=str(high_path))
    proc, high_out = run_case(tmp, "high_missing", high_cfg)
    high_result = json.loads((high_out / "result.json").read_text(encoding="utf-8"))
    check("high missing outcome still completes inference", high_result["status"] == "ok"
          and high_result["inference"]["p_value"] is not None)
    check("high missing selection-bias caveat recorded", any("selection bias" in x for x in high_result["uncertainty"]))

    proc, fail_out = run_case(tmp, "failure", {"case_id": "failure", "data": str(tmp / "absent.csv"),
                                               "result_schema": ["case_id", "custom_required_on_failure"]})
    failed = json.loads((fail_out / "result.json").read_text(encoding="utf-8"))
    check("failure exits nonzero", proc.returncode != 0)
    check("failure result.json still written", failed["status"] == "failed" and failed["anomalies"])
    check("failure preserves result_schema fields", "custom_required_on_failure" in failed)
    check("failure preserves nested template schema", schema_missing(template, failed) == [])
    check("failure log written", (fail_out / "run.log").exists())

    print("\nself_test passed: cleaning, post-hoc tests, output schema and failure artifacts are reproducible.")


if __name__ == "__main__":
    main()
