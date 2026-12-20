#!/usr/bin/env python3
"""Run the mechanical presentation pipeline with deadlines and safe partials.

The agent supplies an evidence-rich deck_spec.json after source analysis. This
controller creates/resumes an early partial, builds, audits, verifies evidence,
renders, and then stops for real slide review. `--resume-after-review` alone
updates no scientific content; it validates the agent's review and result.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def contract_message_text(value: Any, field: str = "uncertainties") -> str | None:
    """Read only the message shapes emitted by prepare_run.add_runtime_message."""
    if isinstance(value, str):
        return value
    if isinstance(value, list) and len(value) == 1 and isinstance(value[0], str):
        return value[0]
    if isinstance(value, dict):
        for key in (field.rstrip("s"), "message", "description", "text", "reason", "summary"):
            if isinstance(value.get(key), str):
                return value[key]
    return None


def clear_operational_uncertainties(result: dict[str, Any], messages: list[str]) -> int:
    """Remove recorded controller placeholders/errors, never scientific prose.

    Operational messages are logged verbatim when the controller creates them.
    Matching only that closed set avoids deleting a scientist's limitation merely
    because it happens to contain words such as "failed" or "partial".
    """
    operational = {message for message in messages if isinstance(message, str) and message}
    uncertainties = result.get("uncertainties")
    if not operational or not isinstance(uncertainties, list):
        return 0
    retained = [value for value in uncertainties if contract_message_text(value) not in operational]
    removed = len(uncertainties) - len(retained)
    if removed:
        result["uncertainties"] = retained
    return removed


class Pipeline:
    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.case = args.case.resolve()
        self.input_dir = args.input_dir.resolve()
        self.output = args.output_dir.resolve()
        self.work = args.work_dir.resolve()
        self.scripts = Path(__file__).resolve().parent
        self.output.mkdir(parents=True, exist_ok=True)
        self.work.mkdir(parents=True, exist_ok=True)
        self.result_path = self.output / "result.json"
        self.state_path = self.work / "run_state.json"
        self.deadline = args.deadline_epoch or (time.time() + args.budget_seconds)
        self.started_monotonic = time.monotonic()
        self.commands: list[dict[str, Any]] = []
        self.reuse_events: list[dict[str, Any]] = []
        self.current_fingerprint: dict[str, Any] | None = None
        from prepare_run import PlaceholderFactory, contract_to_schema
        case_document = self.read(self.case)
        self.contract_schema = contract_to_schema(case_document.get("output_contract"))
        self.factory = PlaceholderFactory(self.contract_schema)

    def read(self, path: Path) -> dict[str, Any]:
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError(f"Expected JSON object: {path}")
        return value

    def dump(self, path: Path, value: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name("." + path.name + ".pipeline-tmp")
        temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, path)

    def remaining(self) -> float:
        return self.deadline - time.time()

    def checkpoint(self, stage: str, status: str, detail: str = "") -> None:
        state = self.read(self.state_path) if self.state_path.is_file() else {"schema_version": "1.0", "stages": {}, "status": "partial"}
        state["current_stage"] = stage
        state["status"] = "partial" if status != "success" else status
        state.setdefault("stages", {})[stage] = {"status": status, "completed": status in {"success", "review_required"}, "updated_utc": utc_now(), "detail": detail}
        state["deadline_epoch"] = self.deadline
        state["deadline"] = {"epoch": self.deadline, "utc": datetime.fromtimestamp(self.deadline, timezone.utc).isoformat(), "remaining_seconds_at_checkpoint": self.remaining(), "expired_at_checkpoint": self.remaining() <= 0}
        state["pipeline_commands"] = self.commands
        if self.result_path.is_file():
            state["result_sha256"] = sha256_file(self.result_path)
        self.dump(self.state_path, state)
        self.emit_metrics(stage)

    def emit_metrics(self, current_stage: str) -> None:
        """Record measured controller/stage facts without inventing model telemetry."""

        state = self.read(self.state_path) if self.state_path.is_file() else {}
        spec_path = self.args.spec.resolve()
        pptx_path = self.output / "presentation.pptx"
        executed = [record for record in self.commands if isinstance(record.get("duration_sec"), (int, float))]
        metrics = {
            "schema_version": "1.0",
            "updated_utc": utc_now(),
            "current_stage": current_stage,
            "case_id": self.read(self.case).get("case_id"),
            "spec_sha256": sha256_file(spec_path) if spec_path.is_file() else None,
            "pptx_sha256": sha256_file(pptx_path) if pptx_path.is_file() else None,
            "controller_elapsed_sec": round(time.monotonic() - self.started_monotonic, 3),
            "remaining_budget_sec": round(self.remaining(), 3),
            "current_invocation": {
                "executed_stages": executed,
                "executed_stage_count": len(executed),
                "child_stage_duration_sum_sec": round(sum(record["duration_sec"] for record in executed), 3),
                "cache_events": self.reuse_events,
            },
            "persisted_stage_history": state.get("stages", {}),
            "fingerprint_sha256": hashlib.sha256(json.dumps(self.current_fingerprint, sort_keys=True).encode("utf-8")).hexdigest() if self.current_fingerprint is not None else None,
            "request_count": None,
            "request_count_status": "not_supplied_by_this_controller; use Harness telemetry when available",
            "baseline_agent_comparison": None,
            "scope": "Measured local mechanical execution only; no model latency, scientific quality, baseline gain or official score is inferred",
        }
        self.dump(self.output / "build" / "run_metrics.json", metrics)

    def append_change(self, message: str, error: bool = False, target_status: str = "partial") -> None:
        if not self.result_path.is_file():
            return
        result = self.read(self.result_path)
        result["status"] = target_status
        from prepare_run import add_runtime_message
        if isinstance(result.get("changes"), list):
            add_runtime_message(result, "changes", message, self.contract_schema, self.factory)
        if error and isinstance(result.get("uncertainties"), list):
            add_runtime_message(result, "uncertainties", message, self.contract_schema, self.factory)
            self.record_operational_uncertainty(message)
        artifacts = result.setdefault("artifacts", {})
        if isinstance(artifacts, dict):
            for key, relative in {
                "pptx": "presentation.pptx",
                "pdf": "rendered/presentation.pdf",
                "png_dir": "rendered/slides",
                "evidence_map": "build/evidence_map.json",
                "audit": "build/audit.json",
                "evidence_verification": "build/evidence_verification.json",
                "story_validation": "build/story_validation.json",
                "render_report": "rendered/render_report.json",
                "render_fidelity": "rendered/render_fidelity.json",
                "run_metrics": "build/run_metrics.json",
                "visual_review_manifest": "review/slide_reviews.json",
                "visual_review_validation": "review/review_validation.json",
            }.items():
                candidate = self.output / relative
                if candidate.exists():
                    artifacts[key] = str(candidate)
        for key, relative in (("primary_output", "presentation.pptx"), ("evidence", "build/evidence_map.json")):
            candidate = self.output / relative
            if key in result and not result.get(key) and candidate.exists():
                result[key] = str(candidate)
        self.dump(self.result_path, result)

    def record_operational_uncertainty(self, message: str) -> None:
        path = self.work / "operational_uncertainties.json"
        records: list[str] = []
        if path.is_file():
            try:
                existing = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(existing, list):
                    records = [value for value in existing if isinstance(value, str)]
            except (OSError, ValueError, TypeError, json.JSONDecodeError):
                records = []
        if message not in records:
            records.append(message)
        self.dump(path, records)

    def run(self, stage: str, script: str, arguments: list[str | Path], reserve: int = 75) -> tuple[bool, str]:
        remaining = self.remaining()
        if remaining <= reserve:
            message = f"Deadline left only {remaining:.1f}s; stage {stage} skipped to preserve partial outputs"
            self.append_change(message, error=True)
            self.checkpoint(stage, "failed", message)
            return False, message
        command = [sys.executable, str(self.scripts / script), *map(str, arguments)]
        started = time.monotonic()
        timeout = min(max(1.0, remaining - reserve), 900.0)
        environment = dict(os.environ)
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        try:
            completed = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=timeout, env=environment, check=False)
            code, stdout, stderr = completed.returncode, completed.stdout[-6000:], completed.stderr[-6000:]
            detail = stdout.strip().splitlines()[-1] if stdout.strip() else stderr.strip().splitlines()[-1] if stderr.strip() else f"returncode={code}"
        except (subprocess.TimeoutExpired, OSError) as exc:
            code, stdout, stderr = 2, "", f"{type(exc).__name__}: {exc}"
            detail = f"{stage} exceeded its deadline or failed to start: {exc}"
        record = {"stage": stage, "command": command, "timeout_sec": round(timeout, 3), "duration_sec": round(time.monotonic() - started, 3), "returncode": code, "stdout": stdout, "stderr": stderr}
        self.commands.append(record)
        self.checkpoint(stage, "success" if code == 0 else "failed", detail)
        if code != 0:
            self.append_change(f"{stage} failed: {detail}", error=True)
        return code == 0, detail

    def mechanical_fingerprint(self) -> dict[str, Any]:
        """Bind reuse to all actual inputs and executable scripts, not a cache timestamp."""
        def hash_optional(path: Path | None) -> str | None:
            return sha256_file(path.resolve()) if path is not None and path.is_file() else None
        inputs = {}
        for path in sorted(self.input_dir.rglob("*")):
            if path.is_file() and not path.is_symlink():
                inputs[path.relative_to(self.input_dir).as_posix()] = sha256_file(path)
        scripts = {
            path.name: sha256_file(path)
            for path in sorted(self.scripts.glob("*.py"))
        }
        return {
            "case": hash_optional(self.case),
            "spec": hash_optional(self.args.spec),
            "requirements": hash_optional(self.args.requirements),
            "template": hash_optional(self.args.template),
            "starting_deck": hash_optional(self.args.starting_deck),
            "inputs": inputs,
            "scripts": scripts,
        }

    def build_fingerprint(self) -> dict[str, Any]:
        current = self.mechanical_fingerprint()
        build_scripts = {name: current["scripts"].get(name) for name in ("build_deck.py", "migrate_deck.py", "story_model.py")}
        return {
            "case": current["case"], "spec": current["spec"], "requirements": current["requirements"],
            "template": current["template"], "starting_deck": current["starting_deck"], "inputs": current["inputs"],
            "build_scripts": build_scripts,
            "mode": "cross_template" if self.args.template and self.args.starting_deck else "in_place" if self.args.starting_deck else "template",
            "output_pptx": str((self.output / "presentation.pptx").resolve()),
        }

    def reusable_build(self, fingerprint: dict[str, Any]) -> dict[str, Any] | None:
        if self.args.no_reuse:
            return None
        path = self.work / "build_stage_cache.json"
        if not path.is_file():
            return None
        try:
            cache = self.read(path)
            if cache.get("stage") != "build_complete" or cache.get("fingerprint") != fingerprint:
                return None
            build_path = self.output / "build" / "build_report.json"
            build = self.read(build_path)
            paths = {"pptx": self.output / "presentation.pptx", "evidence": self.output / "build" / "evidence_map.json", "build_report": build_path}
            if build.get("migration_mode"):
                paths["migration_report"] = self.output / "build" / "migration_report.json"
            if any(not item.is_file() or item.is_symlink() for item in paths.values()):
                return None
            hashes = {name: sha256_file(item) for name, item in paths.items()}
            if hashes != cache.get("artifact_hashes") or build.get("status") != "success" or build.get("output_sha256") != hashes["pptx"]:
                return None
            evidence = self.read(paths["evidence"])
            if evidence.get("output_deck", {}).get("sha256") != hashes["pptx"]:
                return None
            if "migration_report" in paths:
                migration = self.read(paths["migration_report"])
                if migration.get("status") != "success" or migration.get("builder", {}).get("returncode") != 0:
                    return None
            return {"build": build, "cache": cache, "pptx_sha256": hashes["pptx"]}
        except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
            return None

    def store_build_cache(self, fingerprint: dict[str, Any]) -> None:
        build_path = self.output / "build" / "build_report.json"
        build = self.read(build_path)
        paths = {"pptx": self.output / "presentation.pptx", "evidence": self.output / "build" / "evidence_map.json", "build_report": build_path}
        if build.get("migration_mode"):
            paths["migration_report"] = self.output / "build" / "migration_report.json"
        self.dump(self.work / "build_stage_cache.json", {
            "schema_version": "1.0", "created_utc": utc_now(), "stage": "build_complete",
            "fingerprint": fingerprint,
            "artifact_hashes": {name: sha256_file(path) for name, path in paths.items()},
            "reuse_rule": "Reuse only the editable build with identical construction inputs/scripts and unchanged actual artifacts; all independent audits, source/story checks and rendering still rerun",
        })

    def reusable_mechanical(self, fingerprint: dict[str, Any]) -> dict[str, Any] | None:
        if self.args.no_reuse:
            return None
        cache_path = self.work / "mechanical_cache.json"
        if not cache_path.is_file():
            return None
        try:
            cache = self.read(cache_path)
            if cache.get("fingerprint") != fingerprint or cache.get("stage") != "mechanical_complete":
                return None
            build = self.read(self.output / "build" / "build_report.json")
            audit = self.read(self.output / "build" / "audit.json")
            verification = self.read(self.output / "build" / "evidence_verification.json")
            story = self.read(self.output / "build" / "story_validation.json")
            render = self.read(self.output / "rendered" / "render_report.json")
            fidelity = self.read(self.output / "rendered" / "render_fidelity.json")
            report_paths = {
                "build": self.output / "build" / "build_report.json",
                "audit": self.output / "build" / "audit.json",
                "verification": self.output / "build" / "evidence_verification.json",
                "story": self.output / "build" / "story_validation.json",
                "render": self.output / "rendered" / "render_report.json",
                "fidelity": self.output / "rendered" / "render_fidelity.json",
            }
            if {name: sha256_file(path) for name, path in report_paths.items()} != cache.get("report_hashes"):
                return None
            paths = {
                "pptx": self.output / "presentation.pptx",
                "evidence": self.output / "build" / "evidence_map.json",
                "pdf": self.output / "rendered" / "presentation.pdf",
            }
            if any(not path.is_file() or path.is_symlink() for path in paths.values()):
                return None
            hashes = {key: sha256_file(path) for key, path in paths.items()}
            if hashes != cache.get("artifact_hashes"):
                return None
            if build.get("output_sha256") != hashes["pptx"] or audit.get("sha256") != hashes["pptx"]:
                return None
            if verification.get("status") != "pass" or verification.get("success_gate", {}).get("accepted") is not True or verification.get("pptx_actual_sha256") != hashes["pptx"]:
                return None
            if story.get("status") != "pass" or story.get("success_gate", {}).get("accepted") is not True or story.get("pptx_sha256") != hashes["pptx"] or story.get("evidence_sha256") != hashes["evidence"]:
                return None
            if fidelity.get("status") not in {"pass", "review"} or fidelity.get("source", {}).get("pptx_sha256") != hashes["pptx"] or fidelity.get("source", {}).get("pdf_sha256") != hashes["pdf"] or render.get("render_fidelity", {}).get("sha256") != sha256_file(self.output / "rendered" / "render_fidelity.json"):
                return None
            if audit.get("target_template_check", {}).get("accepted") is not True or render.get("source", {}).get("sha256") != hashes["pptx"]:
                return None
            if build.get("status") != "success" or audit.get("status") not in {"pass", "review"} or render.get("status") not in {"rendered", "rendered_with_warnings"}:
                return None
            if build.get("migration_mode") and (not (self.output / "build" / "migration_report.json").is_file() or self.read(self.output / "build" / "migration_report.json").get("status") != "success"):
                return None
            if render.get("output", {}).get("pdf_sha256") != hashes["pdf"]:
                return None
            pngs = render.get("output", {}).get("pngs")
            if not isinstance(pngs, list) or len(pngs) != render.get("source", {}).get("slide_count"):
                return None
            for index, record in enumerate(pngs, start=1):
                path = Path(record.get("path", ""))
                if record.get("slide") != index or not path.is_file() or path.is_symlink() or sha256_file(path) != record.get("sha256"):
                    return None
            return {"cache": cache, "verification": verification, "pptx_sha256": hashes["pptx"], "pdf_sha256": hashes["pdf"]}
        except (ValueError, TypeError, KeyError, OSError, json.JSONDecodeError):
            return None

    def initialize(self) -> tuple[bool, str]:
        if not self.state_path.is_file() or not self.result_path.is_file():
            if self.result_path.is_file() and self.read(self.result_path).get("status") == "success":
                message = "Existing success has no run state; refusing to overwrite or rebuild it during recovery"
                print(json.dumps({"status": "partial_recovery_refused", "detail": message}, ensure_ascii=False))
                return False, message
            arguments: list[str | Path] = [
                "--case", self.case, "--input-dir", self.input_dir, "--output-dir", self.output, "--work-dir", self.work,
                "--requirements", self.args.requirements, "--deadline-epoch", self.deadline,
            ]
            if self.result_path.is_file():
                arguments.append("--overwrite-partial")
            return self.run("prepare_run", "prepare_run.py", arguments)
        self.checkpoint("resume", "success", "Existing partial and run state retained")
        return True, "resumed"

    def full_run(self) -> int:
        ok, detail = self.initialize()
        if not ok:
            print(json.dumps({"status": "partial", "stage": "prepare_run", "detail": detail}, ensure_ascii=False))
            return 2
        inventory = self.work / "input_inventory.json"
        if self.result_path.is_file() and self.read(self.result_path).get("status") == "success":
            message = "Existing success is retained; full rebuild was not started. Use a distinct work/output directory for a new case version."
            self.checkpoint("completed_result_preserved", "success", message)
            print(json.dumps({"status": "success", "reused_existing_success": True, "result": str(self.result_path)}, ensure_ascii=False))
            return 0
        fingerprint = self.mechanical_fingerprint()
        self.current_fingerprint = fingerprint
        reused = self.reusable_mechanical(fingerprint)
        if reused is not None:
            self.reuse_events.append({"stage": "mechanical_complete", "cache_hit": True, "pptx_sha256": reused["pptx_sha256"], "pdf_sha256": reused["pdf_sha256"]})
            self.checkpoint("mechanical_cache", "success", f"Reusing mechanically validated PPTX/PDF/PNGs for unchanged case, inputs, spec, template, requirements and scripts: {reused['pptx_sha256']}")
            self.append_change("Reused existing mechanically validated outputs for an unchanged content fingerprint; no rebuild, re-render or reset of existing visual observations was performed.")
            if not (self.output / "review" / "slide_reviews.json").is_file():
                ok, detail = self.run("review_initialization", "review_slides.py", ["init", "--pptx", self.output / "presentation.pptx", "--render-report", self.output / "rendered" / "render_report.json", "--audit", self.output / "build" / "audit.json", "--evidence", self.output / "build" / "evidence_map.json", "--manifest", self.output / "review" / "slide_reviews.json"], reserve=35)
                if not ok:
                    return self.finish("review_initialization", detail)
            self.checkpoint("render_and_visual_review", "review_required", "Unchanged mechanical artifacts reused; actual visual review/final contract checks remain mandatory")
            print(json.dumps({"status": "partial", "mechanical_reuse": True, "stages_skipped": ["inventory", "build", "audit", "evidence_verification", "story_validation", "render", "render_fidelity"], "elapsed_seconds": round(time.monotonic() - self.started_monotonic, 3), "next": "Actual visual review and --resume-after-review are still required"}, ensure_ascii=False))
            return 0
        # A changed source file must refresh page text and hashes even if an old
        # inventory exists. The full validated cache above remains the fast path.
        ok, detail = self.run("inventory_inputs", "inventory_inputs.py", ["--input-dir", self.input_dir, "--out", inventory, "--text-dir", self.work / "source_text"])
        if not ok:
            return self.finish("information", detail)
        builder = "migrate_deck.py" if self.args.starting_deck and self.args.template else "build_deck.py"
        build_arguments: list[str | Path] = ["--spec", self.args.spec, "--output", self.output / "presentation.pptx", "--report-dir", self.output / "build"]
        if self.args.template:
            build_arguments.extend(["--template", self.args.template])
        if self.args.starting_deck:
            build_arguments.extend(["--starting-deck", self.args.starting_deck])
        construction_fingerprint = self.build_fingerprint()
        reused_build = self.reusable_build(construction_fingerprint)
        if reused_build is not None:
            self.reuse_events.append({"stage": "build", "cache_hit": True, "pptx_sha256": reused_build["pptx_sha256"]})
            detail = f"Reused hash-validated editable build {reused_build['pptx_sha256']}; independent audits and rendering still run"
            self.checkpoint("build_cache", "success", detail)
        else:
            ok, detail = self.run("build", builder, build_arguments, reserve=100)
            if not ok:
                return self.finish("build", detail)
            self.store_build_cache(construction_fingerprint)
            self.append_change("Editable PPTX built from the registered template/source; delivery remains partial pending independent audits.")
        if reused_build is not None:
            self.append_change("Reused only the hash-validated editable build; template, evidence, story, render and fidelity checks were rerun.")
        audit_arguments: list[str | Path] = ["--pptx", self.output / "presentation.pptx", "--evidence", self.output / "build" / "evidence_map.json", "--requirements", self.args.requirements, "--out", self.output / "build" / "audit.json"]
        if self.args.template:
            audit_arguments.extend(["--template", self.args.template])
        ok, detail = self.run("audit", "audit_deck.py", audit_arguments)
        if not ok:
            return self.finish("audit", detail)
        ok, detail = self.run("evidence_verification", "verify_evidence.py", ["--evidence", self.output / "build" / "evidence_map.json", "--input-dir", self.input_dir, "--pptx", self.output / "presentation.pptx", "--inventory", inventory, "--out", self.output / "build" / "evidence_verification.json"])
        verification = self.read(self.output / "build" / "evidence_verification.json") if (self.output / "build" / "evidence_verification.json").is_file() else {}
        if not ok:
            return self.finish("evidence_verification", detail)
        self.append_change("Mechanical source verification completed; status remains partial until semantic and slide-image reviews are accepted.")
        ok, detail = self.run("story_validation", "verify_story.py", ["--spec", self.args.spec, "--evidence", self.output / "build" / "evidence_map.json", "--pptx", self.output / "presentation.pptx", "--case", self.case, "--out", self.output / "build" / "story_validation.json"])
        if not ok:
            return self.finish("story_validation", detail)
        self.append_change("Research-role dependencies, same-slide references and actual speaker-note beats were checked; this is not automatic scientific entailment.")
        ok, detail = self.run("render", "render_deck.py", ["--pptx", self.output / "presentation.pptx", "--outdir", self.output / "rendered", "--timeout", max(1, min(180, int(self.remaining() - 65)))])
        if not ok:
            return self.finish("render", detail)
        ok, detail = self.run("render_fidelity", "render_fidelity.py", ["--pptx", self.output / "presentation.pptx", "--render-report", self.output / "rendered" / "render_report.json", "--out", self.output / "rendered" / "render_fidelity.json"], reserve=50)
        if not ok:
            return self.finish("render_fidelity", detail)
        self.append_change("Actual PDF text coverage, text bounds, requested/resolved fonts and rendered text metrics were recorded; warnings still require Agent PNG dispositions.")
        ok, detail = self.run("review_initialization", "review_slides.py", ["init", "--pptx", self.output / "presentation.pptx", "--render-report", self.output / "rendered" / "render_report.json", "--audit", self.output / "build" / "audit.json", "--evidence", self.output / "build" / "evidence_map.json", "--manifest", self.output / "review" / "slide_reviews.json", "--force"])
        if not ok:
            return self.finish("review_initialization", detail)
        self.dump(self.work / "mechanical_cache.json", {
            "schema_version": "2.0",
            "created_utc": utc_now(),
            "stage": "mechanical_complete",
            "fingerprint": fingerprint,
            "artifact_hashes": {
                "pptx": sha256_file(self.output / "presentation.pptx"),
                "evidence": sha256_file(self.output / "build" / "evidence_map.json"),
                "pdf": sha256_file(self.output / "rendered" / "presentation.pdf"),
            },
            "report_hashes": {
                label: sha256_file(path)
                for label, path in {
                    "build": self.output / "build" / "build_report.json",
                    "audit": self.output / "build" / "audit.json",
                    "verification": self.output / "build" / "evidence_verification.json",
                    "story": self.output / "build" / "story_validation.json",
                    "render": self.output / "rendered" / "render_report.json",
                    "fidelity": self.output / "rendered" / "render_fidelity.json",
                }.items()
            },
            "reuse_rule": "Only reuse while current inputs, spec, target, requirements, all scripts and all reports/artifacts remain valid and identical; Agent visual review is never skipped."
        })
        self.checkpoint("render_and_visual_review", "review_required", "Actual PNG review and semantic review disclosures required before success")
        message = "Mechanical pipeline complete. result.json remains partial pending actual per-slide review, warning dispositions and final contract fields."
        self.append_change(message)
        print(json.dumps({"status": "partial", "mechanical_reuse": False, "elapsed_seconds": round(time.monotonic() - self.started_monotonic, 3), "next": "Inspect the contact sheet and necessary detailed PNGs, complete review/slide_reviews.json, finalize original output_contract fields, then rerun with --resume-after-review", "remaining_seconds": round(self.remaining(), 3), "evidence_status": verification.get("status")}, ensure_ascii=False))
        return 0

    def resume_review(self) -> int:
        if not self.result_path.is_file() or not self.state_path.is_file():
            print("Run the full pipeline first", file=sys.stderr)
            return 2
        ok, detail = self.run("review_validation", "review_slides.py", ["validate", "--pptx", self.output / "presentation.pptx", "--render-report", self.output / "rendered" / "render_report.json", "--audit", self.output / "build" / "audit.json", "--manifest", self.output / "review" / "slide_reviews.json", "--out", self.output / "review" / "review_validation.json"])
        if not ok:
            return self.finish("review_validation", detail)
        result = self.read(self.result_path)
        from prepare_run import INITIAL_UNCERTAINTY
        state = self.read(self.state_path)
        operational_messages = [INITIAL_UNCERTAINTY]
        if isinstance(state.get("operational_uncertainties"), list):
            operational_messages.extend(value for value in state["operational_uncertainties"] if isinstance(value, str))
        log_path = self.work / "operational_uncertainties.json"
        if log_path.is_file():
            try:
                logged = json.loads(log_path.read_text(encoding="utf-8"))
                if isinstance(logged, list):
                    operational_messages.extend(value for value in logged if isinstance(value, str))
            except (OSError, ValueError, TypeError, json.JSONDecodeError):
                pass
        removed_operational = clear_operational_uncertainties(result, operational_messages)
        result["status"] = "success"
        artifacts = result.setdefault("artifacts", {})
        if isinstance(artifacts, dict):
            artifacts["visual_review_validation"] = str(self.output / "review" / "review_validation.json")
            if (self.output / "build" / "evidence_verification.json").is_file():
                artifacts["evidence_verification"] = str(self.output / "build" / "evidence_verification.json")
        if isinstance(result.get("changes"), list):
            from prepare_run import add_runtime_message
            if removed_operational:
                add_runtime_message(result, "changes", f"Removed {removed_operational} recorded initialization/resolved-controller message(s) from current uncertainties after all other gates passed; scientific limitations were retained verbatim.", self.contract_schema, self.factory)
            add_runtime_message(result, "changes", "Final success candidate submitted to contract, target-template, evidence, story, render-fidelity and visual-review gates.", self.contract_schema, self.factory)
        self.dump(self.result_path, result)
        ok, detail = self.run("final_validation", "check_result.py", ["--case", self.case, "--result", self.result_path, "--output-dir", self.output, "--out", self.output / "result_validation.json"], reserve=0)
        if not ok:
            restored = self.read(self.result_path)
            restored["status"] = "partial"
            self.dump(self.result_path, restored)
            return self.finish("final_validation", detail)
        self.checkpoint("final_validation", "success", "Success retained because every gate passed before this checkpoint")
        print(json.dumps({"status": "success", "result": str(self.result_path), "validation": str(self.output / "result_validation.json"), "remaining_seconds": round(self.remaining(), 3)}, ensure_ascii=False))
        return 0

    def finish(self, stage: str, detail: str) -> int:
        self.append_change(f"Run remains partial at {stage}: {detail}", error=True)
        valid, _ = self.run("partial_validation", "check_result.py", ["--case", self.case, "--result", self.result_path, "--output-dir", self.output, "--out", self.output / "result_validation.json"], reserve=0) if self.result_path.exists() else (False, "missing result")
        print(json.dumps({"status": "partial", "stage": stage, "detail": detail, "remaining_seconds": round(self.remaining(), 3)}, ensure_ascii=False))
        return 2


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, required=True)
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--template", type=Path)
    parser.add_argument("--starting-deck", type=Path)
    parser.add_argument("--requirements", type=Path, required=True)
    deadline = parser.add_mutually_exclusive_group()
    deadline.add_argument("--deadline-epoch", type=float)
    deadline.add_argument("--budget-seconds", type=float, default=780)
    parser.add_argument("--resume-after-review", action="store_true")
    parser.add_argument("--no-reuse", action="store_true", help="Force a fresh build/audit/render; never force-skip actual visual review")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.budget_seconds <= 0 or (args.deadline_epoch is not None and args.deadline_epoch <= time.time()):
        raise SystemExit("Deadline/budget must leave positive execution time")
    if not args.template and not args.starting_deck:
        raise SystemExit("At least --template or --starting-deck is required")
    pipeline = Pipeline(args)
    return pipeline.resume_review() if args.resume_after_review else pipeline.full_run()


if __name__ == "__main__":
    raise SystemExit(main())
