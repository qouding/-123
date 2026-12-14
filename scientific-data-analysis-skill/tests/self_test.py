#!/usr/bin/env python3
"""Deterministic regression tests for the bundled analysis/validation scripts.

Run from the skill directory: `python3 tests/self_test.py`.
These are synthetic checks of the implementation, not benchmark answers.
"""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import run_analysis as ra  # noqa: E402
import prepare_case as pc  # noqa: E402
import verify_delivery as vd  # noqa: E402


class AnalysisTests(unittest.TestCase):

    def test_empty_columns_retained_and_original_shape(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "empty.csv"
            pd.DataFrame({"x": [1, 2, 3], "all_empty": [None, None, None]}).to_csv(
                path, index=False)
            df, src, _ = ra.read_table({"input": {"path": str(path)}}, [])
            self.assertEqual(src["original_shape"], {"rows": 3, "columns": 2})
            self.assertIn("all_empty", df.columns)
            self.assertEqual(src["import_changes"][0]["step"], "empty_columns")

    def test_duplicate_groups_and_excess_rows_are_distinct(self):
        df = pd.DataFrame({"x": [1, 1, 1], "y": [2, 2, 2]})
        _, clean, _ = ra.cleaning_report(df, {"cleaning": {}}, [])
        self.assertEqual(clean["duplicates"]["duplicate_rows"], 3)
        self.assertEqual(clean["duplicates"]["duplicate_groups"], 1)
        self.assertEqual(clean["duplicates"]["excess_duplicate_rows"], 2)

    def test_tsv_auto_detection_and_numeric_alignment(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "input.tsv"
            path.write_text("x\tlabel\n1\ta\n2\tb\n3\ta\n", encoding="utf-8")
            df, src, _ = ra.read_table({"input": {"path": str(path)}}, [])
            self.assertEqual(df.shape, (3, 2))
            self.assertTrue(pd.api.types.is_numeric_dtype(df["x"]))
            self.assertEqual(src["separator"], "auto-detected")

    def test_two_group_nonnormal_uses_mann_whitney(self):
        rng = np.random.default_rng(7)
        df = pd.DataFrame({
            "x": np.r_[rng.exponential(1, 40), rng.exponential(2, 40)],
            "g": ["a"] * 40 + ["b"] * 40,
        })
        rec = ra.group_comparison(df, "g", ["x"], [])["per_feature"][0]
        self.assertEqual(rec["test"]["name"], "Mann-Whitney U")

    def test_missing_group_does_not_shift_labels(self):
        df = pd.DataFrame({
            "x": [np.nan, np.nan, 2, 2, 11, 11],
            "g": ["a", "a", "b", "b", "c", "c"],
        })
        rec = ra.group_comparison(df, "g", ["x"], [])["per_feature"][0]
        self.assertEqual(rec["group_counts"], {"b": 2, "c": 2})
        self.assertEqual(rec["group_means"], {"b": 2.0, "c": 11.0})
        self.assertEqual(rec["skipped_empty_groups"], ["a"])

    def test_posthoc_p_bonferroni(self):
        rng = np.random.default_rng(4)
        df = pd.DataFrame({
            "x": np.r_[rng.normal(0, 1, 60), rng.normal(8, 1, 60),
                       rng.normal(16, 1, 60)],
            "g": ["a"] * 60 + ["b"] * 60 + ["c"] * 60,
        })
        rec = ra.group_comparison(df, "g", ["x"], [])["per_feature"][0]
        for pair in rec["posthoc"]["pairs"]:
            self.assertAlmostEqual(pair["p_bonferroni"], min(1.0, 3 * pair["p"]))

    def test_outlier_transformation_uses_reported_method(self):
        cfg = {"cleaning": {"outlier_method": "zscore", "outlier_threshold": 1.0,
                            "outlier_policy": "drop_rows"}}
        df = pd.DataFrame({"x": [0, 0, 0, 0, 10., 0, 0, 0, 0]})
        _, clean, _ = ra.cleaning_report(df, cfg, [])
        self.assertEqual(clean["outliers"]["x"]["count"], 1)
        cfg["cleaning"]["outlier_policy"] = "winsorize"
        changed, _, changes = ra.cleaning_report(df, cfg, [])
        self.assertNotEqual(float(changed["x"].max()), 10.0)
        self.assertTrue(any(c.get("cells_changed") == 1 for c in changes))

    def test_regression_pairwise_correlation_and_nonzero_p(self):
        df = pd.DataFrame({
            "x1": [1, 2, 3, 4, 5, 6, 7, 8, 9],
            "x2": [2, np.nan, 5, 9, 9, 12, 17, 15, 18],
            "y": [3, 4, 8, 8, 12, 12, 16, 16, 20],
        })
        result = ra.regression(df, "y", ["x1", "x2"], [])
        self.assertEqual(result["correlation_with_target"]["x2"]["n"], 8)
        self.assertIsNotNone(result["correlation_with_target"]["x2"]["pearson_r"])
        self.assertTrue(all(c["p"] > 0 for c in result["coefficients"]))

    def test_successful_pipeline_has_resolvable_evidence(self):
        with tempfile.TemporaryDirectory() as td:
            source = Path(td) / "input.csv"
            pd.DataFrame({
                "x": [1.0, 2.1, 3.0, 4.2, 5.0, 6.1, 7.0, 8.2],
                "g": ["a"] * 4 + ["b"] * 4,
            }).to_csv(source, index=False)
            out = Path(td) / "output"
            cfg = {"input": {"path": str(source)},
                   "task": {"type": "classification", "target": "g"},
                   "output_dir": str(out)}
            self.assertEqual(run_main_config(cfg), 0)
            draft = json.loads((out / "result_draft.json").read_text())
            self.assertEqual(draft["status"], "ok")
            self.assertEqual(draft["inputs"]["shape"], [8, 2])
            evidence = draft["evidence"]
            paths = [evidence["script"], evidence["analysis_summary"],
                     evidence["report"], evidence["cleaned_data"]] + evidence["figures"]
            for rel in paths:
                self.assertTrue((out / rel).is_file(), rel)
            summary = json.loads((out / "analysis_summary.json").read_text())
            self.assertEqual(summary["result_draft"], "result_draft.json")
            self.assertEqual(summary["status"], "ok")

    def test_import_failure_still_writes_honest_draft_and_report(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = {"input": {"path": str(Path(td) / "missing.csv")},
                   "output_dir": str(Path(td) / "out")}
            self.assertEqual(run_main_config(cfg), 1)
            draft = json.loads((Path(cfg["output_dir"]) / "result_draft.json").read_text())
            self.assertEqual(draft["status"], "failed")
            self.assertTrue((Path(cfg["output_dir"]) / "report.md").is_file())


def run_main_config(config):
    old = sys.argv
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
        json.dump(config, fh)
        cfg_path = fh.name
    try:
        sys.argv = ["run_analysis.py", "--config", cfg_path]
        return ra.main()
    finally:
        sys.argv = old
        os.unlink(cfg_path)


class WorkflowTests(unittest.TestCase):

    @staticmethod
    def make_database(path):
        import sqlite3
        with sqlite3.connect(path) as con:
            con.execute("CREATE TABLE observations (x REAL, y REAL)")
            con.executemany("INSERT INTO observations VALUES (?, ?)",
                            [(i, 2 * i + (i % 3)) for i in range(1, 13)])

    def test_task_sql_is_readonly_and_integrated_into_draft(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "study.db"
            self.make_database(db)
            out = Path(td) / "out"
            cfg = {"input": {"path": str(db), "type": "sqlite",
                             "table": "observations"},
                   "task": {"type": "regression", "target": "y", "queries": [
                       {"name": "high_x", "purpose": "synthetic query check",
                        "sql": "SELECT * FROM observations WHERE x >= 10 ORDER BY x"},
                       {"name": "bad_query", "sql": "SELECT * FROM missing_table"},
                   ]}, "output_dir": str(out)}
            self.assertEqual(run_main_config(cfg), 0)  # partial, not a hard process failure
            draft = json.loads((out / "result_draft.json").read_text())
            self.assertEqual(draft["status"], "partial")
            good, bad = draft["results"]["queries"]
            self.assertEqual((good["status"], good["rows"]), ("ok", 3))
            self.assertEqual(bad["status"], "failed")
            for rel in draft["evidence"]["queries"] + draft["evidence"]["query_sql"]:
                self.assertTrue((out / rel).is_file(), rel)
            self.assertIn("Task-specific queries", (out / "report.md").read_text())
            # Read-only execution must leave source database content untouched.
            with sqlite3.connect(db) as con:
                self.assertEqual(con.execute("SELECT COUNT(*) FROM observations").fetchone()[0], 12)

    def test_sql_mutation_is_rejected_even_inside_with(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "study.db"
            self.make_database(db)
            cfg = {"input": {"path": str(db)},
                   "task": {"queries": [{"name": "attempt_write",
                                         "sql": "WITH doomed AS (SELECT 1) DELETE FROM observations"}]}}
            log = []
            records = ra.run_sql_queries(cfg, td, log)
            self.assertEqual(records[0]["status"], "failed")
            with sqlite3.connect(db) as con:
                self.assertEqual(con.execute("SELECT COUNT(*) FROM observations").fetchone()[0], 12)

    def test_wrong_configured_table_fails_instead_of_substitution(self):
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "study.db"
            self.make_database(db)
            with self.assertRaisesRegex(ValueError, "configured table not found"):
                ra.read_table({"input": {"path": str(db), "table": "other"}}, [])

    def test_prepare_case_creates_partial_and_preserves_existing_result(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "input"
            root.mkdir()
            self.make_database(root / "study.db")
            case = {"case_id": "synthetic-case", "output_contract": {
                "type": "object", "required": ["case_id", "status", "results"],
                "properties": {"case_id": {"type": "string"}, "status": {"type": "string"},
                               "results": {"type": "object"}}}}
            (root / "case.json").write_text(json.dumps(case), encoding="utf-8")
            (root / "task.md").write_text("# Synthetic requirement\nUse one table.\n",
                                          encoding="utf-8")
            work, output = Path(td) / "work", Path(td) / "output"
            summary = pc.prepare(root / "case.json", root / "task.md", root, work, output)
            self.assertEqual(summary["required_paths"], 3)
            partial = json.loads((output / "result.json").read_text())
            self.assertEqual(partial["case_id"], "synthetic-case")
            self.assertEqual(partial["status"], "partial")
            inventory = json.loads((output / "case_inventory.json").read_text())
            db_record = next(f for f in inventory["files"] if f["extension"] == ".db")
            self.assertEqual(db_record["sqlite"]["tables"][0]["name"], "observations")
            sentinel = {"case_id": "synthetic-case", "status": "ok", "keep": True}
            (output / "result.json").write_text(json.dumps(sentinel), encoding="utf-8")
            pc.prepare(root / "case.json", root / "task.md", root, work, output)
            self.assertEqual(json.loads((output / "result.json").read_text()), sentinel)

    def test_delivery_verifier_catches_missing_evidence(self):
        with tempfile.TemporaryDirectory() as td:
            source = Path(td) / "input.csv"
            pd.DataFrame({"x": [1.0, 2.1, 3.0, 4.2, 5.0, 6.1, 7.0, 8.2],
                          "g": ["a"] * 4 + ["b"] * 4}).to_csv(source, index=False)
            out = Path(td) / "out"
            cfg = {"input": {"path": str(source)},
                   "task": {"type": "classification", "target": "g"},
                   "output_dir": str(out)}
            self.assertEqual(run_main_config(cfg), 0)
            draft = json.loads((out / "result_draft.json").read_text())
            draft["case_id"] = "synthetic"
            (out / "result.json").write_text(json.dumps(draft), encoding="utf-8")
            checked = vd.verify(out)
            self.assertTrue(checked["complete"], checked["issues"])
            (out / "report.md").unlink()
            checked = vd.verify(out)
            self.assertFalse(checked["complete"])
            self.assertTrue(any("report" in issue for issue in checked["issues"]))

    def test_repeated_summary_is_deterministic(self):
        with tempfile.TemporaryDirectory() as td:
            source = Path(td) / "data.csv"
            pd.DataFrame({"x": [1, 2, 3, 4, 5, 6, 7, 8],
                          "g": ["a"] * 4 + ["b"] * 4}).to_csv(source, index=False)
            out = Path(td) / "out"
            cfg = {"input": {"path": str(source)},
                   "task": {"type": "classification", "target": "g"},
                   "output_dir": str(out)}
            self.assertEqual(run_main_config(cfg), 0)
            first = (out / "analysis_summary.json").read_bytes()
            self.assertEqual(run_main_config(cfg), 0)
            self.assertEqual(first, (out / "analysis_summary.json").read_bytes())


class ValidatorTests(unittest.TestCase):

    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        root = Path(self.td.name)
        self.validator = ROOT / "scripts" / "validate_result.py"
        self.case = root / "case.json"
        self.result = root / "result.json"
        case = {
            "case_id": "demo",
            "output_contract": {
                "type": "object", "required": ["case_id", "status", "results", "inputs"],
                "properties": {
                    "case_id": {"type": "string"}, "status": {"type": "string"},
                    "results": {"type": "object", "required": ["p"],
                                "properties": {"p": {"type": "number"}}},
                    "inputs": {"type": "object", "required": ["shape"],
                               "properties": {"shape": {"type": "array"}}},
                },
            },
        }
        self.case.write_text(json.dumps(case), encoding="utf-8")
        self.good = {"case_id": "demo", "status": "ok", "results": {"p": 0.001},
                     "inputs": {"shape": [10, 2]}}

    def tearDown(self):
        self.td.cleanup()

    def run_validator(self, *extra):
        return subprocess.run([sys.executable, str(self.validator),
                               "--result", str(self.result), *extra],
                              capture_output=True, text=True)

    def test_nested_schema_and_real_case_id_pass(self):
        self.result.write_text(json.dumps(self.good), encoding="utf-8")
        run = self.run_validator("--case", str(self.case))
        self.assertEqual(run.returncode, 0, run.stdout)

    def test_wrong_id_and_missing_nested_field_fail(self):
        bad = {"case_id": "wrong", "status": "ok", "results": {}, "inputs": {}}
        self.result.write_text(json.dumps(bad), encoding="utf-8")
        run = self.run_validator("--case", str(self.case))
        self.assertEqual(run.returncode, 1)
        report = json.loads(run.stdout)
        self.assertIn("results.p", report["missing"])
        self.assertIn("inputs.shape", report["missing"])

    def test_no_contract_fails_closed(self):
        self.result.write_text(json.dumps(self.good), encoding="utf-8")
        run = self.run_validator()
        self.assertEqual(run.returncode, 1)
        self.assertFalse(json.loads(run.stdout)["complete"])

    def test_draft_placeholder_fails_even_with_contract(self):
        bad = dict(self.good, case_id="<FILL_FROM_CASE>")
        self.result.write_text(json.dumps(bad), encoding="utf-8")
        run = self.run_validator("--case", str(self.case))
        self.assertEqual(run.returncode, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
