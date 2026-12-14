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
        artifacts = result.setdefault("artifacts", {})
        if isinstance(artifacts, dict):
            for key, relative in {
                "pptx": "presentation.pptx",
                "pdf": "rendered/presentation.pdf",
                "png_dir": "rendered/slides",
                "evidence_map": "build/evidence_map.json",
                "audit": "build/audit.json",
                "evidence_verification": "build/evidence_verification.json",
                "render_report": "rendered/render_report.json",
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
            render = self.read(self.output / "rendered" / "render_report.json")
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
        if not inventory.is_file():
            ok, detail = self.run("inventory_inputs", "inventory_inputs.py", ["--input-dir", self.input_dir, "--out", inventory, "--text-dir", self.work / "source_text"])
            if not ok:
                return self.finish("information", detail)
        if self.result_path.is_file() and self.read(self.result_path).get("status") == "success":
            message = "Existing success is retained; full rebuild was not started. Use a distinct work/output directory for a new case version."
            self.checkpoint("completed_result_preserved", "success", message)
            print(json.dumps({"status": "success", "reused_existing_success": True, "result": str(self.result_path)}, ensure_ascii=False))
            return 0
        fingerprint = self.mechanical_fingerprint()
        reused = self.reusable_mechanical(fingerprint)
        if reused is not None:
            self.checkpoint("mechanical_cache", "success", f"Reusing mechanically validated PPTX/PDF/PNGs for unchanged case, inputs, spec, template, requirements and scripts: {reused['pptx_sha256']}")
            self.append_change("Reused existing mechanically validated outputs for an unchanged content fingerprint; no rebuild, re-render or reset of existing visual observations was performed.")
            if not (self.output / "review" / "slide_reviews.json").is_file():
                ok, detail = self.run("review_initialization", "review_slides.py", ["init", "--pptx", self.output / "presentation.pptx", "--render-report", self.output / "rendered" / "render_report.json", "--audit", self.output / "build" / "audit.json", "--manifest", self.output / "review" / "slide_reviews.json"], reserve=35)
                if not ok:
                    return self.finish("review_initialization", detail)
            self.checkpoint("render_and_visual_review", "review_required", "Unchanged mechanical artifacts reused; actual visual review/final contract checks remain mandatory")
            print(json.dumps({"status": "partial", "mechanical_reuse": True, "stages_skipped": ["inventory", "build", "audit", "evidence_verification", "render"], "elapsed_seconds": round(time.monotonic() - self.started_monotonic, 3), "next": "Actual visual review and --resume-after-review are still required"}, ensure_ascii=False))
            return 0
        builder = "migrate_deck.py" if self.args.starting_deck and self.args.template else "build_deck.py"
        build_arguments: list[str | Path] = ["--spec", self.args.spec, "--output", self.output / "presentation.pptx", "--report-dir", self.output / "build"]
        if self.args.template:
            build_arguments.extend(["--template", self.args.template])
        if self.args.starting_deck:
            build_arguments.extend(["--starting-deck", self.args.starting_deck])
        ok, detail = self.run("build", builder, build_arguments, reserve=100)
        if not ok:
            return self.finish("build", detail)
        self.append_change("Editable PPTX built from the registered template/source; delivery remains partial pending independent audits.")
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
        ok, detail = self.run("render", "render_deck.py", ["--pptx", self.output / "presentation.pptx", "--outdir", self.output / "rendered", "--timeout", max(1, min(180, int(self.remaining() - 65)))])
        if not ok:
            return self.finish("render", detail)
        ok, detail = self.run("review_initialization", "review_slides.py", ["init", "--pptx", self.output / "presentation.pptx", "--render-report", self.output / "rendered" / "render_report.json", "--audit", self.output / "build" / "audit.json", "--manifest", self.output / "review" / "slide_reviews.json", "--force"])
        if not ok:
            return self.finish("review_initialization", detail)
        self.dump(self.work / "mechanical_cache.json", {
            "schema_version": "1.0",
            "created_utc": utc_now(),
            "stage": "mechanical_complete",
            "fingerprint": fingerprint,
            "artifact_hashes": {
                "pptx": sha256_file(self.output / "presentation.pptx"),
                "evidence": sha256_file(self.output / "build" / "evidence_map.json"),
                "pdf": sha256_file(self.output / "rendered" / "presentation.pdf"),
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
        original_status = result.get("status", "partial")
        result["status"] = "success"
        artifacts = result.setdefault("artifacts", {})
        if isinstance(artifacts, dict):
            artifacts["visual_review_validation"] = str(self.output / "review" / "review_validation.json")
            if (self.output / "build" / "evidence_verification.json").is_file():
                artifacts["evidence_verification"] = str(self.output / "build" / "evidence_verification.json")
        if isinstance(result.get("changes"), list):
            from prepare_run import add_runtime_message
            add_runtime_message(result, "changes", "Final success candidate submitted to contract, target-template, evidence, render and visual-review gates.", self.contract_schema, self.factory)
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
