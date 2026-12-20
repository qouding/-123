#!/usr/bin/env python3
"""Initialize and validate hash-bound, per-slide agent visual-review records.

The script cannot claim to see images for the agent. `init` only creates pending
entries. `validate` requires one reviewed record for every actual PNG and a
specific disposition for every current audit/render warning.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


CHECKS = ("no_clipping", "no_unintended_overlap", "text_legible", "figures_legible", "fonts_verified", "target_appearance_verified")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON top level must be an object: {path}")
    return value


def dump_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def load_record(pptx: Path, render_path: Path) -> dict[str, Any]:
    render = read_json(render_path)
    source = render.get("source", {})
    if not pptx.is_file() or source.get("sha256") != sha256_file(pptx):
        raise ValueError("Render report does not target the current PPTX")
    if not isinstance(source.get("slide_count"), int) or source["slide_count"] < 1:
        raise ValueError("Render report has no valid PPTX slide count")
    outputs = render.get("output", {})
    if not isinstance(outputs, dict):
        raise ValueError("Render report has no output object")
    pdf_value = outputs.get("pdf")
    pngs = outputs.get("pngs")
    if not isinstance(pdf_value, str) or not isinstance(pngs, list):
        raise ValueError("Render report lacks PDF or PNG records")
    pdf = Path(pdf_value)
    if not pdf.is_file() or outputs.get("pdf_sha256") != sha256_file(pdf):
        raise ValueError("Rendered PDF is missing or changed since rendering")
    if len(pngs) != source["slide_count"] or outputs.get("png_count") != len(pngs):
        raise ValueError("Rendered PNG count does not match the PPTX slide count")
    verified_pngs = []
    for index, record in enumerate(pngs, start=1):
        if not isinstance(record, dict) or record.get("slide") != index:
            raise ValueError(f"PNG record {index} is invalid or out of sequence")
        path = Path(record.get("path", ""))
        if not path.is_file() or record.get("sha256") != sha256_file(path):
            raise ValueError(f"Rendered PNG {index} is missing or changed: {path}")
        verified_pngs.append({"slide": index, "path": str(path.resolve()), "sha256": record["sha256"], "width": record.get("width"), "height": record.get("height")})
    return {"render": render, "source": source, "pdf": pdf, "pngs": verified_pngs}


def warning_key(item: dict[str, Any], origin: str) -> dict[str, Any]:
    return {"origin": origin, "code": str(item.get("code") or item.get("stage") or "unspecified_warning"), "slide": item.get("slide") if isinstance(item.get("slide"), int) else None}


def current_warnings(audit_path: Path | None, render: dict[str, Any]) -> list[dict[str, Any]]:
    warnings = []
    seen = set()
    if audit_path and audit_path.is_file():
        audit = read_json(audit_path)
        for item in audit.get("issues", []):
            if isinstance(item, dict) and item.get("severity") == "warning":
                key = warning_key(item, "audit")
                identity = json.dumps(key, sort_keys=True)
                if identity not in seen:
                    warnings.append(key)
                    seen.add(identity)
    for item in render.get("warnings", []):
        if isinstance(item, dict):
            key = warning_key(item, "render")
            identity = json.dumps(key, sort_keys=True)
            if identity not in seen:
                warnings.append(key)
                seen.add(identity)
    return warnings


def inspection_hints(evidence_path: Path | None, warnings: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    """Mark slides that need the full-resolution PNG: visuals or current warnings.

    Text-only slides without warnings may be judged from a legible contact sheet;
    the hint narrows the work but never marks a slide as reviewed.
    """
    hints: dict[int, dict[str, Any]] = {}
    visual_slides: dict[int, list[str]] = {}
    if evidence_path and evidence_path.is_file():
        try:
            evidence = read_json(evidence_path)
            for page in evidence.get("slides", []):
                if not isinstance(page, dict):
                    continue
                kinds = sorted({str(figure.get("kind", "figure")) for figure in page.get("figures", []) if isinstance(figure, dict)})
                if kinds:
                    position = page.get("position_at_build")
                    if isinstance(position, int):
                        visual_slides[position] = kinds
        except Exception:
            visual_slides = {}
    warned: dict[int, list[str]] = {}
    for warning in warnings:
        number = warning.get("slide")
        if isinstance(number, int):
            warned.setdefault(number, []).append(str(warning.get("code")))
    for number in sorted(set(visual_slides) | set(warned)):
        reasons = [f"visuals: {', '.join(visual_slides[number])}"] if number in visual_slides else []
        reasons += [f"warning: {code}" for code in warned.get(number, [])]
        hints[number] = {"inspection_hint": "full_png_required", "reasons": reasons}
    return hints


def init(args: argparse.Namespace) -> int:
    verified = load_record(args.pptx.resolve(), args.render_report.resolve())
    if args.manifest.exists() and not args.force:
        raise SystemExit(f"Review manifest already exists: {args.manifest}; use --force only for a new PPTX version")
    hints = inspection_hints(Path(args.evidence).resolve() if args.evidence else None, current_warnings(args.audit, verified["render"]))
    slides = []
    for record in verified["pngs"]:
        slides.append({
            **hints.get(record["slide"], {"inspection_hint": "contact_sheet_permitted_if_legible", "reasons": ["text-only slide without a current warning; open the full PNG if any text is not legible in the contact sheet"]}),
            "slide": record["slide"],
            "png_path": record["path"],
            "png_sha256": record["sha256"],
            "status": "pending",
            "reviewer": None,
            "reviewed_utc": None,
            "checks": {key: None for key in CHECKS},
            "observations": "",
            "issues": [],
            "release_recommendation": "partial",
        })
    document = {
        "schema_version": "1.0",
        "created_utc": utc_now(),
        "pptx": str(args.pptx.resolve()),
        "pptx_sha256": verified["source"]["sha256"],
        "render_report": str(args.render_report.resolve()),
        "pdf_sha256": verified["render"]["output"]["pdf_sha256"],
        "slides": slides,
        "warning_dispositions": [],
        "instructions": "The Agent must inspect each actual slide before setting status=reviewed: slides marked full_png_required (visuals or current warnings) need their own high-resolution PNG; other slides may be judged from a contact sheet only if every text item is legible there, otherwise open the full PNG. Use release_recommendation=release only for a fully clean reviewed page. Every false check or registered issue requires partial. Do not copy this template as proof of a review.",
    }
    dump_json(args.manifest, document)
    print(json.dumps({"manifest": str(args.manifest), "status": "pending", "slides": len(slides), "warnings_pending": len(current_warnings(args.audit, verified["render"]))}, ensure_ascii=False))
    return 0


def validate(args: argparse.Namespace) -> int:
    errors: list[dict[str, Any]] = []
    review_items: list[dict[str, Any]] = []
    try:
        verified = load_record(args.pptx.resolve(), args.render_report.resolve())
        manifest = read_json(args.manifest)
    except Exception as exc:
        report = {"schema_version": "1.0", "status": "fail", "success_gate": {"accepted": False}, "errors": [{"code": "review_input_error", "message": str(exc)}], "created_utc": utc_now()}
        dump_json(args.out, report)
        print(json.dumps({"status": "fail", "error": str(exc)}, ensure_ascii=False))
        return 2
    if manifest.get("pptx_sha256") != verified["source"]["sha256"]:
        errors.append({"code": "stale_review_pptx", "message": "Review manifest targets a different PPTX version"})
    if manifest.get("pdf_sha256") != verified["render"]["output"].get("pdf_sha256"):
        errors.append({"code": "stale_review_pdf", "message": "Review manifest targets a different PDF version"})
    records = manifest.get("slides")
    if not isinstance(records, list):
        records = []
        errors.append({"code": "slides_type", "message": "Review slides must be an array"})
    by_slide = {}
    for record in records:
        if isinstance(record, dict) and isinstance(record.get("slide"), int):
            by_slide[record["slide"]] = record
    for expected in verified["pngs"]:
        number = expected["slide"]
        record = by_slide.get(number)
        if record is None:
            errors.append({"code": "slide_review_missing", "slide": number})
            continue
        if record.get("png_sha256") != expected["sha256"] or Path(record.get("png_path", "")) != Path(expected["path"]):
            errors.append({"code": "slide_review_wrong_png", "slide": number})
        complete = record.get("status") == "reviewed" and record.get("reviewer") == "agent" and isinstance(record.get("reviewed_utc"), str) and bool(record.get("reviewed_utc"))
        checks = record.get("checks")
        if not isinstance(checks, dict):
            checks = {}
        values = {key: checks.get(key) for key in CHECKS}
        if not complete or any(not isinstance(value, bool) for value in values.values()):
            errors.append({"code": "slide_review_incomplete", "slide": number, "message": "Agent attestation, timestamp and every boolean visual check are required"})
        failed = [key for key, value in values.items() if value is False]
        issues = record.get("issues") if isinstance(record.get("issues"), list) else []
        release_recommendation = record.get("release_recommendation")
        if release_recommendation not in {"release", "partial"}:
            errors.append({"code": "release_recommendation_invalid", "slide": number, "allowed": ["release", "partial"]})
        if (failed or issues) and release_recommendation != "partial":
            errors.append({"code": "unacknowledged_visual_issue", "slide": number, "failed_checks": failed})
        if not failed and not issues and release_recommendation != "release" and record.get("status") == "reviewed":
            errors.append({"code": "clean_slide_must_explicitly_release", "slide": number, "message": "A reviewed slide without failed checks or issues must use release_recommendation=release"})
        if not str(record.get("observations", "")).strip():
            errors.append({"code": "visual_observation_missing", "slide": number})
        review_items.append({"slide": number, "status": record.get("status"), "failed_checks": failed, "registered_issues": len(issues), "release_recommendation": record.get("release_recommendation")})

    warnings = current_warnings(args.audit, verified["render"])
    dispositions = manifest.get("warning_dispositions") if isinstance(manifest.get("warning_dispositions"), list) else []
    keyed_dispositions = {}
    for disposal in dispositions:
        if not isinstance(disposal, dict):
            errors.append({"code": "warning_disposition_type"})
            continue
        # One disposition may cover the same warning code on several slides through "slides": [..];
        # each covered slide still needs its own reviewed record above.
        targets = disposal.get("slides") if isinstance(disposal.get("slides"), list) and disposal.get("slides") else [disposal.get("slide")]
        if not all(isinstance(number, int) or number is None for number in targets):  # None = warning not tied to one slide
            errors.append({"code": "warning_disposition_targets_invalid", "warning": disposal})
            continue
        for number in targets:
            key = {field: disposal.get(field) for field in ("origin", "code")}
            key["slide"] = number
            identity = json.dumps(key, sort_keys=True)
            if disposal.get("action") not in {"accepted_after_inspection", "residual_limitation"} or disposal.get("reviewer") != "agent" or not str(disposal.get("reason", "")).strip():
                errors.append({"code": "warning_disposition_incomplete", "warning": key})
            if disposal.get("visual_confirmation") is not True:
                errors.append({"code": "warning_visual_confirmation_required", "warning": key})
            keyed_dispositions[identity] = {**disposal, "slide": number}
    for warning in warnings:
        identity = json.dumps(warning, sort_keys=True)
        if identity not in keyed_dispositions:
            errors.append({"code": "warning_disposition_missing", "warning": warning})
    for identity, disposal in keyed_dispositions.items():
        if not any(json.dumps(warning, sort_keys=True) == identity for warning in warnings):
            errors.append({"code": "warning_disposition_targets_stale_issue", "warning": disposal})
    residual = [warning for warning in warnings if keyed_dispositions.get(json.dumps(warning, sort_keys=True), {}).get("action") == "residual_limitation"]
    has_partial_slide = any(record.get("release_recommendation") == "partial" for record in records if isinstance(record, dict))
    status = "fail" if errors else "review" if residual or has_partial_slide else "pass"
    report = {
        "schema_version": "1.0",
        "created_utc": utc_now(),
        "status": status,
        "pptx_sha256": verified["source"]["sha256"],
        "reviewed_png_count": sum(record.get("status") == "reviewed" for record in records if isinstance(record, dict)),
        "expected_png_count": len(verified["pngs"]),
        "reviews": review_items,
        "current_warnings": warnings,
        "residual_limitations": residual,
        "errors": errors,
        "success_gate": {"accepted": status == "pass", "rule": "All slides and current warnings visually reviewed with no residual issue; not an automatic judgment of scientific content"},
    }
    dump_json(args.out, report)
    print(json.dumps({"out": str(args.out), "status": status, "errors": len(errors), "warnings": len(warnings), "slides": len(verified["pngs"])}, ensure_ascii=False))
    return 2 if errors else 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    for name in ("init", "validate"):
        command = sub.add_parser(name)
        command.add_argument("--pptx", type=Path, required=True)
        command.add_argument("--render-report", type=Path, required=True)
        command.add_argument("--manifest", type=Path, required=True)
        command.add_argument("--audit", type=Path)
        if name == "init":
            command.add_argument("--evidence", type=Path, help="Evidence map used only to mark slides that need full-resolution inspection")
            command.add_argument("--force", action="store_true")
        else:
            command.add_argument("--out", type=Path, required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    return init(args) if args.mode == "init" else validate(args)


if __name__ == "__main__":
    raise SystemExit(main())
