#!/usr/bin/env python3
"""End-to-end self-test benchmark for the statistical-analysis skill.

Creates a deterministic dataset with a KNOWN group difference and injected
data-quality problems (one missing value, one exact duplicate, one outlier),
runs the full `scripts/analyze.py` pipeline, and checks that the result.json is
structurally complete and that key computed values match golden expectations.

This is a reproducibility check, not a replacement for the platform's fixed
cases. Run:  python benchmark/self_test.py
"""
from __future__ import annotations

import json
import os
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
    g1 = rng.normal(10.0, 2.0, n)
    g2 = rng.normal(12.0, 2.0, n)
    df = pd.DataFrame({"id": range(1, 2 * n + 1), "group": ["A"] * n + ["B"] * n,
                       "outcome": np.concatenate([g1, g2])})
    df.loc[0, "outcome"] = np.nan          # one missing
    df.loc[5, "outcome"] = 100.0           # one outlier
    df = pd.concat([df, df.iloc[1:2]], ignore_index=True)  # one exact duplicate
    return df


def check(name, cond):
    if not cond:
        raise AssertionError(f"FAIL: {name}")
    print(f"  ok: {name}")


def main():
    tmp = Path(tempfile.mkdtemp())
    df = build_dataset()
    df.to_csv(tmp / "data.csv", index=False)
    cfg = {"case_id": "self_test", "data": str(tmp / "data.csv"),
           "outcome": ["outcome"], "group": "group", "task": "compare_groups"}
    (tmp / "case.json").write_text(json.dumps(cfg), encoding="utf-8")

    r = subprocess.run([sys.executable, str(ANALYZE), "--config", str(tmp / "case.json"),
                        "--out", str(tmp / "out"), "--seed", "0"],
                       capture_output=True, text=True)
    check("analyze.py exit 0", r.returncode == 0)

    result = json.loads((tmp / "out" / "result.json").read_text(encoding="utf-8"))

    # 1) structural completeness (all key sections present)
    for key in ("case_id", "status", "input", "data_dictionary", "cleaning",
                "descriptive", "analysis", "figures", "code"):
        check(f"result.json has {key}", key in result)

    # 2) cleaning correctness
    check("n_rows_raw == 61", result["input"]["n_rows_raw"] == 61)
    check("duplicate removed", result["cleaning"]["duplicates"]["removed"] == 1)
    check("n_rows_final == 60", result["cleaning"]["n_rows_final"] == 60)
    check("missing detected", result["cleaning"]["missing"]["per_column"]["outcome"] == 1)
    check("outlier detected", len(result["cleaning"]["outliers"]["outcome"]["iqr"]) >= 1)

    # 3) inference/effect-size present and direction correct (B > A)
    analysis = result["analysis"]
    check("analysis is a list", isinstance(analysis, list) and len(analysis) == 1)
    a0 = analysis[0]
    check("inference present", a0.get("inference") is not None)
    check("effect_size present", a0.get("effect_size") is not None)
    desc = a0["descriptive"]
    # Median is used for the direction check because group A carries the injected
    # outlier (100.0), which is correctly kept-but-flagged and inflates its mean.
    check("group B median > group A median", desc["B"]["median"] > desc["A"]["median"])

    # 4) figures and cleaned table exist on disk
    check("cleaned_data.csv exists", (tmp / "out" / "cleaned_data.csv").exists())
    check("figures produced", len(result["figures"]) >= 2)

    print("\nself_test passed: pipeline is reproducible and result.json is complete.")


if __name__ == "__main__":
    main()
