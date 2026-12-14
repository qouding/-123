#!/usr/bin/env python3
"""Execute a complete visualization case from a small, explicit plan.

The agent supplies case_plan.json; this orchestrator performs deterministic
execution and artifact bookkeeping. It initializes result.json as partial,
audits every source, renders all planned figures, writes summary tables and
read-only SQLite query results, independently verifies source-to-figure mapping,
and only marks ok after contract checks and an explicit visual review.

No prepared answers, network access, or hidden test data.

Usage:
  python run_case.py --case /input/case.json --plan /app/work/case_plan.json \
      --output /app/output --work /app/work
  # After inspecting the actual PNGs, set visual_review.passed=true in the plan:
  python run_case.py --case /input/case.json --plan /app/work/case_plan.json \
      --output /app/output --work /app/work --verify-only
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd

import contract
import data_audit
import render_figure
import verify_case
from stats_helper import describe


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def safe_output_path(output: Path, relative: str) -> Path:
    if not relative or os.path.isabs(relative):
        raise ValueError(f"output name must be a non-empty relative path: {relative!r}")
    target = (output / relative).resolve()
    root = output.resolve()
    if target != root and root not in target.parents:
        raise ValueError(f"output path escapes output directory: {relative}")
    return target


def resolve_input(value: str, plan_dir: Path, case_dir: Path, work: Path) -> str:
    candidate = Path(value)
    candidates = [candidate] if candidate.is_absolute() else [plan_dir / candidate, case_dir / candidate, work / candidate]
    for item in candidates:
        if item.is_file():
            return str(item.resolve())
    raise FileNotFoundError(f"input data not found: {value}; tried {[str(p) for p in candidates]}")


def result_write(path: Path, result: Dict[str, Any]) -> None:
    contract._write_json(str(path), result)


def add_limitation(result: Dict[str, Any], message: str) -> None:
    limitations = result.setdefault("limitations", [])
    if message not in limitations:
        limitations.append(message)


def make_figure_args(spec: Dict[str, Any], output: Path) -> argparse.Namespace:
    argv = ["--data", spec["data"], "--kind", spec["kind"], "--out", str(safe_output_path(output, spec["name"]))]
    for key in ("table", "column", "x", "y", "group", "columns", "method", "error",
                "x_label", "y_label", "x_unit", "y_unit", "source_label"):
        if spec.get(key) is not None:
            argv += ["--" + key.replace("_", "-"), str(spec[key])]
    for key in ("width_cm", "height_ratio", "dpi", "max_categories", "seed"):
        if spec.get(key) is not None:
            argv += ["--" + key.replace("_", "-"), str(spec[key])]
    if spec.get("regression"):
        argv.append("--regression")
    argv.append("--show-points" if spec.get("show_points", True) else "--no-show-points")
    return render_figure.parse_args(argv)


def audit_sources(plan: Dict[str, Any], output: Path, work: Path,
                  plan_dir: Path, case_dir: Path) -> Tuple[Dict[str, str], List[Dict[str, Any]], List[str]]:
    """Audit each figure/table source once; default analysis retains all rows."""
    mapping: Dict[str, str] = {}
    execution_sources: List[Dict[str, Any]] = []
    errors: List[str] = []
    specs = list(plan.get("figures", [])) + list(plan.get("tables", []))
    cache: Dict[Tuple[str, Any, bool], str] = {}
    for index, spec in enumerate(specs, 1):
        try:
            original = resolve_input(spec["data"], plan_dir, case_dir, work)
            deduplicate = bool(spec.get("deduplicate", False))
            if deduplicate and not spec.get("duplicate_authorization"):
                raise ValueError("deduplicate=true requires duplicate_authorization citing the task/data-dictionary rule")
            key = (original, spec.get("table"), deduplicate)
            if key not in cache:
                serial = len(cache) + 1
                audit_path = output / "evidence" / f"audit_{serial:02d}.json"
                log_path = output / "evidence" / f"change-log_{serial:02d}.csv"
                analysis_path = work / f"analysis_{serial:02d}.csv"
                argv = ["--input", original, "--out", str(audit_path),
                        "--cleaned", str(analysis_path), "--changelog", str(log_path)]
                if spec.get("table"):
                    argv += ["--table", str(spec["table"])]
                if deduplicate:
                    argv.append("--deduplicate")
                rc = data_audit.main(argv)
                if rc != 0:
                    raise RuntimeError(f"data_audit exited {rc}")
                audit = json.loads(audit_path.read_text(encoding="utf-8"))
                audit["duplicate_authorization"] = spec.get("duplicate_authorization")
                audit_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                cache[key] = str(analysis_path)
                execution_sources.append({"original_data": original, "analysis_data": str(analysis_path),
                                          "table": spec.get("table"), "deduplicate": deduplicate,
                                          "audit": str(audit_path), "change_log": str(log_path)})
            mapping[spec["data"]] = cache[key]
            spec["original_data"] = original
            spec["data"] = cache[key]
        except Exception as exc:
            errors.append(f"source audit failed for {spec.get('name', spec.get('data'))}: {exc}")
    return mapping, execution_sources, errors


def write_group_summary(spec: Dict[str, Any], target: Path) -> None:
    frame = pd.read_csv(spec["data"])
    for column in (spec.get("group"), spec.get("value")):
        if column not in frame.columns:
            raise ValueError(f"group_summary column {column!r} not found")
    work = frame[frame[spec["group"]].notna()].copy()
    work[spec["value"]] = pd.to_numeric(work[spec["value"]], errors="coerce")
    work = work[np.isfinite(work[spec["value"]])]
    rows = []
    for name, part in work.groupby(spec["group"], sort=True):
        summary = describe(part[spec["value"]].astype(float).tolist())
        rows.append({spec["group"]: name, "n": summary["n"], "mean": summary["mean"],
                     "sd": summary["sd"], "sem": summary["sem"],
                     "ci95_low": summary["ci95"][0] if summary.get("ci95") else None,
                     "ci95_high": summary["ci95"][1] if summary.get("ci95") else None,
                     "min": summary.get("min"), "max": summary.get("max")})
    target.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(target, index=False)


def execute_query(spec: Dict[str, Any], target: Path, plan_dir: Path, case_dir: Path, work: Path) -> None:
    source = resolve_input(spec["data"], plan_dir, case_dir, work)
    sql = spec.get("sql", "").strip().rstrip(";")
    if not re.match(r"^(select|with)\b", sql, re.IGNORECASE):
        raise ValueError("only SELECT/WITH queries are allowed")
    if re.search(r"\b(insert|update|delete|drop|alter|create|attach|detach|pragma|vacuum)\b", sql, re.IGNORECASE):
        raise ValueError("query contains a forbidden non-read-only operation")
    uri = Path(source).as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as con:
        frame = pd.read_sql_query(sql, con)
    target.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(target, index=False)
    evidence_sql = target.parent / "evidence" / (target.name + ".sql")
    evidence_sql.parent.mkdir(parents=True, exist_ok=True)
    evidence_sql.write_text(sql + ";\n", encoding="utf-8")


def merged_result(case: Dict[str, Any], plan: Dict[str, Any]) -> Dict[str, Any]:
    if plan.get("case_id") not in (None, case.get("case_id")):
        raise ValueError("plan case_id differs from the original case_id")
    result = contract.initial_result(case)
    supplied = plan.get("result", {})
    if not isinstance(supplied, dict):
        raise ValueError("plan.result must be an object")
    result.update(copy.deepcopy(supplied))
    result["case_id"] = case.get("case_id")
    result["status"] = "partial"
    result["sources"] = plan.get("sources", result.get("sources", []))
    result["uncertainty"] = plan.get("uncertainty", [])
    result["change_records"] = plan.get("change_records", [])
    result["completed_artifacts"] = []
    result["failed_steps"] = []
    return result


def run(args: argparse.Namespace) -> Dict[str, Any]:
    started = time.monotonic()
    output, work = Path(args.output), Path(args.work)
    output.mkdir(parents=True, exist_ok=True)
    (output / "evidence").mkdir(exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    case_path, plan_path = Path(args.case), Path(args.plan)
    case = json.loads(case_path.read_text(encoding="utf-8"))
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    execution_path = output / "evidence" / "execution_plan.json"

    if args.verify_only:
        if not execution_path.is_file():
            raise FileNotFoundError("verify-only requires a previous execution_plan.json")
        execution = json.loads(execution_path.read_text(encoding="utf-8"))
        execution["visual_review"] = plan.get("visual_review", execution.get("visual_review", {}))
        execution["result"] = plan.get("result", execution.get("result", {}))
        execution["uncertainty"] = plan.get("uncertainty", execution.get("uncertainty", []))
        execution["change_records"] = plan.get("change_records", execution.get("change_records", []))
    else:
        execution = copy.deepcopy(plan)
        execution["figures"] = copy.deepcopy(plan.get("figures", []))
        execution["tables"] = copy.deepcopy(plan.get("tables", []))
        execution["queries"] = copy.deepcopy(plan.get("queries", []))

    result = merged_result(case, execution)
    result_path = output / "result.json"
    if args.verify_only:
        if not result_path.is_file():
            raise FileNotFoundError("verify-only requires the previous result.json")
        previous = json.loads(result_path.read_text(encoding="utf-8"))
        supplied_limitations = list(result.get("limitations", []) or [])
        # A verification pass must never erase previous failures or completed work.
        for key in ("completed_artifacts", "failed_steps"):
            result[key] = copy.deepcopy(previous.get(key, []) or [])
        result["limitations"] = copy.deepcopy(previous.get("limitations", []) or [])
        previous_contract_path = output / "evidence" / "contract_verification.json"
        if previous_contract_path.is_file():
            previous_contract = json.loads(previous_contract_path.read_text(encoding="utf-8"))
            resolved = set(previous_contract.get("failures", []))
            result["limitations"] = [m for m in result["limitations"] if m not in resolved]
        for message in supplied_limitations:
            add_limitation(result, message)
        if not execution.get("sources"):
            result["sources"] = copy.deepcopy(previous.get("sources", []) or [])
    result_write(result_path, result)

    metrics: Dict[str, Any] = {"started_at": utc_now(), "mode": "verify_only" if args.verify_only else "execute",
                               "figures_attempted": 0, "figures_succeeded": 0,
                               "tables_succeeded": 0, "queries_succeeded": 0,
                               "required_deliverables": case.get("deliverables", [])}

    if not args.verify_only:
        _mapping, sources, source_errors = audit_sources(execution, output, work,
                                                         plan_path.parent, case_path.parent)
        execution["audited_sources"] = sources
        if not result["sources"]:
            result["sources"] = [s["original_data"] for s in sources]
            execution["sources"] = list(result["sources"])
        for error in source_errors:
            result["failed_steps"].append(error)
            add_limitation(result, error)
        result_write(result_path, result)

        for spec in execution.get("figures", []):
            metrics["figures_attempted"] += 1
            try:
                if spec.get("data") not in [s["analysis_data"] for s in sources]:
                    # Map by original declaration after source auditing.
                    original = spec.get("original_data")
                    match = next((s for s in sources if s["original_data"] == original and
                                  s.get("table") == spec.get("table") and
                                  s["deduplicate"] == bool(spec.get("deduplicate", False))), None)
                    if match is None:
                        raise ValueError("source was not audited successfully")
                    spec["data"] = match["analysis_data"]
                figure_args = make_figure_args(spec, output)
                summary = render_figure.render(figure_args)
                if not summary["qa"]["ok"]:
                    raise RuntimeError(f"export QA failed: {summary['qa']['failures']}")
                metrics["figures_succeeded"] += 1
                result["completed_artifacts"].append({"type": "figure", "name": spec["name"],
                                                      "qa": summary["qa"]["ok"]})
            except (Exception, SystemExit) as exc:
                message = f"figure {spec.get('name')}: {exc}"
                result["failed_steps"].append(message)
                add_limitation(result, message)
            result_write(result_path, result)

        for spec in execution.get("tables", []):
            try:
                target = safe_output_path(output, spec["name"])
                operation = spec.get("operation", "group_summary")
                if operation == "group_summary":
                    write_group_summary(spec, target)
                elif operation == "copy_table":
                    target.parent.mkdir(parents=True, exist_ok=True)
                    pd.read_csv(spec["data"]).to_csv(target, index=False)
                else:
                    raise ValueError(f"unsupported table operation: {operation}")
                metrics["tables_succeeded"] += 1
                result["completed_artifacts"].append({"type": "table", "name": spec["name"]})
            except Exception as exc:
                message = f"table {spec.get('name')}: {exc}"
                result["failed_steps"].append(message)
                add_limitation(result, message)
            result_write(result_path, result)

        for spec in execution.get("queries", []):
            try:
                target = safe_output_path(output, spec["name"])
                execute_query(spec, target, plan_path.parent, case_path.parent, work)
                metrics["queries_succeeded"] += 1
                result["completed_artifacts"].append({"type": "query", "name": spec["name"]})
            except Exception as exc:
                message = f"query {spec.get('name')}: {exc}"
                result["failed_steps"].append(message)
                add_limitation(result, message)
            result_write(result_path, result)
        execution_path.write_text(json.dumps(execution, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Independent data/figure verification runs in both execution and verify-only modes.
    try:
        figure_report = verify_case.verify_plan(execution, str(output))
    except Exception as exc:
        figure_report = {"ok": False, "failures": [str(exc)], "figures": []}
    (output / "evidence" / "figure_verification.json").write_text(
        json.dumps(figure_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # Replace stale verification messages with the current independent result.
    result["limitations"] = [m for m in result.get("limitations", [])
                             if not str(m).startswith("independent figure verification: ")]
    for failure in figure_report.get("failures", []):
        add_limitation(result, "independent figure verification: " + failure)

    contract_failures = contract.verify(case, result, str(output))

    visual = execution.get("visual_review", {})
    visual_passed = bool(visual.get("passed", False))
    visual_pending = "visual review at target physical size has not been recorded as passed"
    if visual_passed:
        result["limitations"] = [m for m in result.get("limitations", []) if m != visual_pending]
    else:
        add_limitation(result, visual_pending)
    if result.get("failed_steps"):
        for step in result["failed_steps"]:
            add_limitation(result, step)

    expected_steps = ([("figure", s["name"]) for s in execution.get("figures", [])] +
                      [("table", s["name"]) for s in execution.get("tables", [])] +
                      [("query", s["name"]) for s in execution.get("queries", [])])
    completed_steps = {(item.get("type"), item.get("name")) for item in result.get("completed_artifacts", [])}
    missing_steps = [f"{kind} {name}" for kind, name in expected_steps if (kind, name) not in completed_steps]
    for step in missing_steps:
        add_limitation(result, "planned step not completed: " + step)

    eligible = (not contract_failures and figure_report.get("ok", False) and
                visual_passed and not result.get("failed_steps") and not missing_steps)
    result["status"] = "ok" if eligible else "partial"
    result["visual_review"] = visual
    # Re-run and persist contract verification after the final status transition.
    final_failures = contract.verify(case, result, str(output))
    if final_failures:
        result["status"] = "partial"
        for failure in final_failures:
            add_limitation(result, failure)
    final_contract_report = {"ok": not final_failures, "failures": final_failures,
                             "status_checked": result["status"]}
    (output / "evidence" / "contract_verification.json").write_text(
        json.dumps(final_contract_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    result_write(result_path, result)

    if args.verify_only:
        metrics["figures_attempted"] = len(execution.get("figures", []))
        metrics["figures_succeeded"] = sum(1 for item in result.get("completed_artifacts", []) if item.get("type") == "figure")
        metrics["tables_succeeded"] = sum(1 for item in result.get("completed_artifacts", []) if item.get("type") == "table")
        metrics["queries_succeeded"] = sum(1 for item in result.get("completed_artifacts", []) if item.get("type") == "query")

    metrics.update({"finished_at": utc_now(), "duration_seconds": round(time.monotonic() - started, 3),
                    "contract_ok": not final_failures,
                    "independent_figure_verification_ok": figure_report.get("ok", False),
                    "visual_review_passed": visual_passed,
                    "status": result["status"]})
    (output / "evidence" / "run_metrics.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"status": result["status"], "result": str(result_path),
            "contract_failures": final_failures,
            "figure_verification_ok": figure_report.get("ok", False),
            "visual_review_passed": visual_passed, "metrics": metrics}


def main(argv: List[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args(argv)
    try:
        report = run(args)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
