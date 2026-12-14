#!/usr/bin/env python3
"""Migrate specified source-deck content into a different real PPTX template.

This is a spec-driven rebuild, not an unsupported cross-package XML copy. Every
source shape must be explicitly reviewed as rebuilt or omitted. Source pictures
can be exported losslessly by shape id; native SmartArt/OLE needs an explicit
editable-equivalent decision in the slide specification.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pptx import Presentation


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def dump_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def notes_text(slide: Any) -> str:
    try:
        return slide.notes_slide.notes_text_frame.text
    except Exception:
        return ""


def source_shape_review(page: dict[str, Any], slide: Any, output_slide: int, errors: list[str]) -> dict[str, Any]:
    review = page.get("source_review")
    if not isinstance(review, dict) or review.get("status") != "reviewed":
        errors.append(f"Spec slide {output_slide}: migration requires source_review.status='reviewed'")
        return {"status": "missing_or_invalid"}
    entries = review.get("objects")
    if not isinstance(entries, list):
        errors.append(f"Spec slide {output_slide}: source_review.objects must be an array")
        return {"status": "invalid"}
    actual = {shape.shape_id: shape for shape in slide.shapes}
    seen: set[int] = set()
    normalized = []
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("shape_id"), int):
            errors.append(f"Spec slide {output_slide}: invalid source_review object entry")
            continue
        shape_id = entry["shape_id"]
        if shape_id in seen:
            errors.append(f"Spec slide {output_slide}: source shape {shape_id} reviewed more than once")
            continue
        seen.add(shape_id)
        if shape_id not in actual:
            errors.append(f"Spec slide {output_slide}: source shape {shape_id} not found")
            continue
        action = entry.get("action")
        target = str(entry.get("target", "")).strip()
        reason = str(entry.get("reason", "")).strip()
        if action not in {"rebuild", "retain_text", "preserve_notes", "omit"}:
            errors.append(f"Spec slide {output_slide} shape {shape_id}: unsupported action {action!r}")
        if action == "omit" and not reason:
            errors.append(f"Spec slide {output_slide} shape {shape_id}: omission requires a specific reason")
        if action in {"rebuild", "retain_text"} and not target:
            errors.append(f"Spec slide {output_slide} shape {shape_id}: rebuilt content requires a target claim/object")
        normalized.append({
            "shape_id": shape_id,
            "source_shape_name": actual[shape_id].name,
            "source_shape_type": str(actual[shape_id].shape_type),
            "action": action,
            "target": target or None,
            "reason": reason or None,
        })
    for shape_id, shape in actual.items():
        if shape_id not in seen:
            errors.append(f"Spec slide {output_slide}: source shape {shape_id} ({shape.name}) lacks a migration decision")
    return {
        "status": "reviewed" if not errors else "incomplete",
        "reviewer": review.get("reviewer", "agent"),
        "summary": review.get("summary"),
        "objects": normalized,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--template", type=Path, required=True)
    parser.add_argument("--starting-deck", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--report-dir", type=Path, required=True)
    parser.add_argument("--allow-slide-count-mismatch", action="store_true")
    parser.add_argument("--timeout", type=int, default=240)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    started = datetime.now(timezone.utc).isoformat()
    template = args.template.resolve()
    source = args.starting_deck.resolve()
    output = args.output.resolve()
    report_dir = args.report_dir.resolve()
    report_dir.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    migration_pages: list[dict[str, Any]] = []
    if not template.is_file() or not source.is_file():
        dump_json(report_dir / "migration_report.json", {"status": "failed", "errors": ["Template or starting deck is missing"], "started_utc": started})
        print("Template or starting deck is missing", file=sys.stderr)
        return 2
    if output in {template, source}:
        raise SystemExit("Output must not overwrite either immutable input deck")
    spec_path = args.spec.resolve()
    try:
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        if not isinstance(spec, dict) or not isinstance(spec.get("slides"), list) or spec.get("example_only"):
            raise ValueError("Spec must be an actual case object with a slides array")
        source_prs = Presentation(str(source))
        target_prs = Presentation(str(template))
    except Exception as exc:
        dump_json(report_dir / "migration_report.json", {"status": "failed", "errors": [f"Input opening failed: {exc}"], "started_utc": started})
        print(f"Input opening failed: {exc}", file=sys.stderr)
        return 2

    resolved = {key: value for key, value in spec.items() if key != "slides"}
    resolved["slides"] = []
    assets_dir = report_dir / "migrated_assets"
    for output_number, page_value in enumerate(spec["slides"], start=1):
        if not isinstance(page_value, dict):
            errors.append(f"Spec slide {output_number} is not an object")
            continue
        page = dict(page_value)
        source_number = page.get("source_slide")
        if source_number is None:
            page.setdefault("action", "append")
            resolved["slides"].append(page)
            migration_pages.append({"output_slide": output_number, "source_slide": None, "mode": "new_target_slide"})
            continue
        if not isinstance(source_number, int) or not 1 <= source_number <= len(source_prs.slides):
            errors.append(f"Spec slide {output_number}: invalid source_slide {source_number!r}")
            continue
        source_slide = source_prs.slides[source_number - 1]
        page.pop("source_slide")
        page["action"] = "append"
        page.setdefault("layout", source_slide.slide_layout.name)
        reviewed = source_shape_review(page_value, source_slide, output_number, errors)
        if page.get("preserve_source_notes", True) and not str(page.get("notes", "")).strip():
            page["notes"] = notes_text(source_slide)
        for figure in page.get("figures", []) or []:
            if not isinstance(figure, dict) or "source_shape_id" not in figure:
                continue
            shape_id = figure.get("source_shape_id")
            candidates = [shape for shape in source_slide.shapes if shape.shape_id == shape_id and shape.shape_type == 13]
            if not candidates:
                errors.append(f"Spec slide {output_number}: source picture shape {shape_id!r} not found")
                continue
            picture = candidates[0]
            try:
                blob = picture.image.blob
                extension = picture.image.ext or "png"
                assets_dir.mkdir(parents=True, exist_ok=True)
                asset = assets_dir / f"source-s{source_number:03d}-shape{shape_id}.{extension}"
                asset.write_bytes(blob)
                figure["path"] = str(asset)
                figure["sha256"] = sha256_bytes(blob)
                figure["source_slide"] = source_number
                figure.setdefault("source", {})
                if isinstance(figure["source"], dict):
                    figure["source"].setdefault("source_file", source.name)
                    figure["source"].setdefault("page", source_number)
                    figure["source"].setdefault("source_kind", "pptx_slide_image")
            except Exception as exc:
                errors.append(f"Spec slide {output_number}: picture export failed for shape {shape_id}: {exc}")
        resolved["slides"].append(page)
        migration_pages.append({
            "output_slide": output_number,
            "source_slide": source_number,
            "source_slide_id": source_slide.slide_id,
            "source_layout": source_slide.slide_layout.name,
            "requested_target_layout": page.get("layout"),
            "source_review": reviewed,
            "notes_preserved": page.get("preserve_source_notes", True),
        })

    if len(target_prs.slides) and not resolved.get("preserve_template_slides", False):
        # build_deck removes only template example pages, never the new target pages.
        pass
    resolved["preserve_template_slides"] = bool(resolved.get("preserve_template_slides", False))
    resolved_spec_path = report_dir / "migration_spec.resolved.json"
    dump_json(resolved_spec_path, resolved)
    base_command = [
        sys.executable,
        str(Path(__file__).with_name("build_deck.py")),
        "--spec", str(resolved_spec_path),
        "--template", str(template),
        "--output", str(output),
        "--report-dir", str(report_dir),
    ]
    if args.allow_slide_count_mismatch:
        base_command.append("--allow-slide-count-mismatch")
    if errors:
        # Do not silently build a claim of complete migration with unreviewed content.
        report = {
            "schema_version": "1.0", "status": "failed", "started_utc": started,
            "finished_utc": datetime.now(timezone.utc).isoformat(),
            "source_deck": {"path": str(source), "sha256": sha256_file(source)},
            "target_template": {"path": str(template), "sha256": sha256_file(template)},
            "errors": errors, "warnings": [], "slides": migration_pages,
            "mode": "new_pages_on_target_template_with_explicit_object_decisions",
        }
        dump_json(report_dir / "migration_report.json", report)
        print(json.dumps({"status": "failed", "errors": len(errors), "output": None}, ensure_ascii=False))
        return 2

    environment = dict(os.environ)
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    try:
        completed = subprocess.run(base_command, capture_output=True, text=True, errors="replace", timeout=max(1, args.timeout), env=environment, check=False)
        returncode = completed.returncode
        build_stdout, build_stderr = completed.stdout[-12000:], completed.stderr[-12000:]
    except subprocess.TimeoutExpired as exc:
        returncode = 2
        build_stdout = (exc.stdout or "")[-12000:] if isinstance(exc.stdout, str) else ""
        build_stderr = f"Builder exceeded {args.timeout} seconds"
    except OSError as exc:
        returncode = 2
        build_stdout, build_stderr = "", str(exc)

    status = "failed"
    build_report_path = report_dir / "build_report.json"
    evidence_path = report_dir / "evidence_map.json"
    if build_report_path.is_file():
        try:
            build_report = json.loads(build_report_path.read_text(encoding="utf-8"))
            build_report["starting_deck"] = {"path": str(source), "sha256": sha256_file(source)}
            build_report["target_template"] = {"path": str(template), "sha256": sha256_file(template)}
            build_report["migration_mode"] = "spec_driven_rebuild_on_target_template"
            build_report["migration_report"] = str(report_dir / "migration_report.json")
            dump_json(build_report_path, build_report)
            status = "partial" if returncode else "success"
        except Exception as exc:
            errors.append(f"Could not update build report: {exc}")
            returncode = 2
    else:
        errors.append("Builder did not create build_report.json")
        returncode = 2
    if evidence_path.is_file():
        try:
            evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
            page_by_output = {page["output_slide"]: page for page in migration_pages}
            for slide in evidence.get("slides", []):
                mapping = page_by_output.get(slide.get("output_slide"))
                if mapping:
                    slide["source_slide"] = mapping.get("source_slide")
                    slide["source_review"] = mapping.get("source_review")
            evidence["starting_deck"] = {"path": str(source), "sha256": sha256_file(source)}
            evidence["target_template"] = {"path": str(template), "sha256": sha256_file(template)}
            evidence["migration"] = {"mode": "new_target_pages_only", "unreviewed_source_objects_retained": False}
            dump_json(evidence_path, evidence)
        except Exception as exc:
            errors.append(f"Could not update evidence map: {exc}")
            returncode = 2
            status = "failed"
    report = {
        "schema_version": "1.0",
        "status": status if returncode == 0 else "partial" if output.is_file() else "failed",
        "started_utc": started,
        "finished_utc": datetime.now(timezone.utc).isoformat(),
        "mode": "new_pages_on_target_template_with_explicit_object_decisions",
        "starting_deck": {"path": str(source), "sha256": sha256_file(source), "slide_count": len(source_prs.slides)},
        "target_template": {"path": str(template), "sha256": sha256_file(template)},
        "output": str(output) if output.is_file() else None,
        "builder": {"command": base_command, "returncode": returncode, "stdout": build_stdout, "stderr": build_stderr, "timeout_sec": args.timeout},
        "resolved_spec": str(resolved_spec_path),
        "slides": migration_pages,
        "errors": errors,
        "warnings": ["Specification semantics still require source/evidence and rendered review; object review is not automated scientific validation."],
    }
    dump_json(report_dir / "migration_report.json", report)
    print(json.dumps({"status": report["status"], "output": report["output"], "errors": len(errors), "builder_returncode": returncode}, ensure_ascii=False))
    return returncode if errors or returncode else 0


if __name__ == "__main__":
    raise SystemExit(main())
