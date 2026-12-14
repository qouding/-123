#!/usr/bin/env python3
"""Check that a result's evidence exists and basic execution claims reconcile.

This complements validate_result.py: contract completeness is checked there;
file existence, path containment, source hashes, cleaned-row counts, SQL row
counts, task/status alignment and regression R2 reporting are checked here.
"""

import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import shutil

PATH_KEYS = {"script", "analysis_summary", "report", "cleaned_data",
             "figures", "queries", "query_sql", "case_inventory", "preparation_script"}


def sha256_path(path):
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def csv_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return max(0, sum(1 for _ in csv.reader(fh)) - 1)


def fmt(value, digits=4):
    value = float(value)
    if abs(value) >= 1e5 or (abs(value) < 1e-4 and value != 0):
        return f"{value:.3e}"
    return f"{value:.{digits}f}"


def verify(output_dir, result_path=None):
    output = Path(output_dir).resolve()
    output.mkdir(parents=True, exist_ok=True)
    result_path = Path(result_path).resolve() if result_path else output / "result.json"
    issues = []
    try:
        result = json.loads(result_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001 - JSON report even for invalid delivery
        return {"result": str(result_path), "complete": False,
                "issues": [f"Cannot read result JSON: {exc}"], "checks": {}}

    def require(condition, message):
        if not condition:
            issues.append(message)

    evidence = result.get("evidence", {})
    require(isinstance(evidence, dict) and bool(evidence), "evidence must be a non-empty object")
    checked_paths = []

    def check_path(value, label):
        if not isinstance(value, str) or not value.strip():
            issues.append(f"Missing evidence path: {label}")
            return
        if value.startswith(("http://", "https://")):
            return
        candidate = (output / value).resolve()
        try:
            candidate.relative_to(output)
        except ValueError:
            issues.append(f"Evidence path escapes output directory: {label}={value}")
            return
        require(candidate.is_file(), f"Evidence file missing: {label}={value}")
        if candidate.is_file():
            checked_paths.append(str(candidate))

    def walk_evidence(node, prefix="evidence"):
        if not isinstance(node, dict):
            return
        for key, value in node.items():
            label = f"{prefix}.{key}"
            if key in PATH_KEYS:
                if isinstance(value, list):
                    for index, item in enumerate(value):
                        check_path(item, f"{label}[{index}]")
                else:
                    check_path(value, label)
            elif isinstance(value, dict):
                walk_evidence(value, label)

    if isinstance(evidence, dict):
        walk_evidence(evidence)

    summary = None
    summary_rel = evidence.get("analysis_summary") if isinstance(evidence, dict) else None
    if isinstance(summary_rel, str):
        summary_path = (output / summary_rel).resolve()
        if summary_path.is_file():
            try:
                summary = json.loads(summary_path.read_text(encoding="utf-8"))
            except Exception as exc:  # noqa: BLE001
                issues.append(f"analysis_summary is not valid JSON: {exc}")
    if summary:
        require(result.get("status") == summary.get("status"),
                "result.status differs from analysis_summary.status")
        summary_task = {"type": summary.get("task_type"), "target": summary.get("target")}
        require(result.get("task", summary_task) == summary_task,
                "result task target/type differ from analysis summary")
        shape = result.get("inputs", {}).get("shape")
        expected_shape = summary.get("shape")
        if isinstance(shape, list) and isinstance(expected_shape, dict):
            require(shape == [expected_shape.get("rows"), expected_shape.get("columns")],
                    "result.inputs.shape differs from analysis_summary.shape")

    source = result.get("inputs", {}).get("source")
    expected_hash = result.get("inputs", {}).get("sha256")
    if source and expected_hash:
        source_path = Path(source)
        require(source_path.is_file(), f"Source input is unavailable for hash check: {source}")
        if source_path.is_file():
            require(sha256_path(source_path) == expected_hash,
                    f"Source hash mismatch: {source}")

    cleaned_rel = evidence.get("cleaned_data") if isinstance(evidence, dict) else None
    if cleaned_rel and summary and summary.get("rows_after_cleaning") is not None:
        cleaned_path = (output / cleaned_rel).resolve()
        if cleaned_path.is_file():
            actual_rows = csv_rows(cleaned_path)
            require(actual_rows == summary["rows_after_cleaning"],
                    f"cleaned_data rows={actual_rows}, expected {summary['rows_after_cleaning']}")

    for index, query in enumerate(result.get("results", {}).get("queries", [])):
        if query.get("status") != "ok":
            continue
        query_result = query.get("result")
        if not query_result:
            issues.append(f"results.queries[{index}] has no result path")
            continue
        path = (output / query_result).resolve()
        if path.is_file():
            actual = csv_rows(path)
            require(actual == query.get("rows"),
                    f"{query.get('name')}: CSV rows={actual}, declared={query.get('rows')}")
        sql_file = query.get("sql_file")
        sql_path = (output / sql_file).resolve() if isinstance(sql_file, str) else None
        if sql_path and sql_path.is_file() and query.get("sql_sha256"):
            sql_text = sql_path.read_text(encoding="utf-8")
            if sql_text.endswith("\n"):
                sql_text = sql_text[:-1]
            actual_hash = hashlib.sha256(sql_text.encode("utf-8")).hexdigest()
            require(actual_hash == query["sql_sha256"],
                    f"{query.get('name')}: saved SQL differs from declared SQL")

    if summary:
        report_rel = evidence.get("report")
        report_path = (output / report_rel).resolve() if isinstance(report_rel, str) else None
        r2 = summary.get("statistics", {}).get("r2")
        if report_path and report_path.is_file() and isinstance(r2, (int, float)) and math.isfinite(r2):
            report_text = report_path.read_text(encoding="utf-8")
            require(f"R²={fmt(r2)}" in report_text,
                    "Report R2 does not match analysis_summary.statistics.r2")

    report = {"result": str(result_path), "complete": not issues,
              "issues": issues, "checks": {"evidence_files": len(checked_paths),
              "source_hash_checked": bool(source and expected_hash),
              "summary_reconciled": bool(summary)}}
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--result", default=None)
    parser.add_argument("--require-ok", action="store_true",
                        help="also fail if result.status is not exactly ok")
    args = parser.parse_args()
    report = verify(args.output_dir, args.result)
    if args.require_ok:
        try:
            status = json.loads(Path(args.result or Path(args.output_dir) / "result.json")
                                .read_text(encoding="utf-8")).get("status")
            if status != "ok":
                report["complete"] = False
                report["issues"].append(f"--require-ok: status is {status!r}")
        except Exception:  # original JSON error is already recorded
            pass
    output = Path(args.output_dir).resolve()
    output.mkdir(parents=True, exist_ok=True)
    script_target = output / "scripts" / "verify_delivery.py"
    script_target.parent.mkdir(parents=True, exist_ok=True)
    if Path(__file__).resolve() != script_target.resolve():
        shutil.copy2(__file__, script_target)
    (output / "evidence_check.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
