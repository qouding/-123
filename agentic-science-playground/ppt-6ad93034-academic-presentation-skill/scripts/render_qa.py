#!/usr/bin/env python3
"""Render PPTX to PDF/PNG, run conservative layout checks, and record visual review."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pptx import Presentation


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_json(path: str | Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path: str | Path, value: Any) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def run_command(command: list[str], timeout: int) -> dict[str, Any]:
    try:
        process = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            errors="replace",
            timeout=timeout,
            check=False,
        )
        return {
            "command": command,
            "returncode": process.returncode,
            "stdout": process.stdout[-8000:],
            "stderr": process.stderr[-8000:],
            "timed_out": False,
        }
    except subprocess.TimeoutExpired as error:
        def clean(value: Any) -> str:
            if isinstance(value, bytes):
                return value.decode("utf-8", errors="replace")
            return str(value or "")

        return {
            "command": command,
            "returncode": 124,
            "stdout": clean(error.stdout)[-8000:],
            "stderr": clean(error.stderr)[-8000:],
            "timed_out": True,
            "error": f"Command exceeded {timeout} seconds",
        }
    except OSError as error:
        return {
            "command": command,
            "returncode": 127,
            "stdout": "",
            "stderr": str(error),
            "timed_out": False,
            "error": str(error),
        }


def installed_fonts() -> set[str]:
    if shutil.which("fc-list") is None:
        return set()
    process = subprocess.run(["fc-list", ":", "family"], stdout=subprocess.PIPE, text=True, check=False)
    if process.returncode != 0:
        return set()
    names = set()
    for line in process.stdout.splitlines():
        for family in line.split(","):
            value = family.strip().casefold()
            if value:
                names.add(value)
    return names


def static_deck_checks(
    deck: Path, expected_slides: int | None, baseline_manifest: str | None = None
) -> tuple[dict[str, Any], list[str], list[str]]:
    prs = Presentation(str(deck))
    baseline = read_json(baseline_manifest) if baseline_manifest else {}
    baseline_slides = {int(slide["slide"]): slide for slide in baseline.get("slides", [])}
    errors: list[str] = []
    warnings: list[str] = []
    fonts_used = set()
    slide_reports = []
    width, height = prs.slide_width, prs.slide_height
    if expected_slides is not None and len(prs.slides) != expected_slides:
        errors.append(f"Slide count {len(prs.slides)} does not match required {expected_slides}")
    for number, slide in enumerate(prs.slides, 1):
        slide_errors: list[str] = []
        slide_warnings: list[str] = []
        text_characters = 0
        try:
            notes = slide.notes_slide.notes_text_frame.text.strip()
        except (AttributeError, ValueError):
            notes = ""
        if not notes:
            slide_errors.append("Speaker notes are empty")
        current_xml_hashes = [hashlib.sha256(shape._element.xml.encode("utf-8")).hexdigest() for shape in slide.shapes]
        baseline_slide = baseline_slides.get(number, {})
        baseline_xml_hashes = [shape.get("xml_sha256") for shape in baseline_slide.get("shapes", [])]
        unchanged_from_baseline = bool(
            baseline_slide
            and current_xml_hashes == baseline_xml_hashes
            and notes == str(baseline_slide.get("notes", "")).strip()
        )
        for shape in slide.shapes:
            label = f"shape {shape.shape_id} ({shape.name})"
            tolerance = 18288  # 0.02 inch
            if shape.left < -tolerance or shape.top < -tolerance or shape.left + shape.width > width + tolerance or shape.top + shape.height > height + tolerance:
                slide_errors.append(f"{label} extends beyond the slide canvas")
            if getattr(shape, "has_text_frame", False):
                text_characters += len(shape.text)
                for paragraph in shape.text_frame.paragraphs:
                    for run in paragraph.runs:
                        if run.font.name:
                            fonts_used.add(run.font.name)
                        if run.font.size is not None and run.font.size.pt < 9:
                            slide_warnings.append(f"{label} contains explicit text below 9 pt")
        if text_characters > 850:
            slide_warnings.append(f"High text density: {text_characters} characters; inspect and simplify")
        if not slide.shapes:
            slide_warnings.append("Slide has no shapes")
        if unchanged_from_baseline and slide_errors:
            slide_warnings.extend(f"Pre-existing issue on unchanged baseline slide: {message}" for message in slide_errors)
            slide_errors = []
        slide_reports.append(
            {
                "slide": number,
                "text_characters": text_characters,
                "notes_characters": len(notes),
                "unchanged_from_baseline": unchanged_from_baseline,
                "errors": slide_errors,
                "warnings": slide_warnings,
            }
        )
        errors.extend(f"Slide {number}: {message}" for message in slide_errors)
        warnings.extend(f"Slide {number}: {message}" for message in slide_warnings)
    available = installed_fonts()
    missing_fonts = sorted(font for font in fonts_used if available and font.casefold() not in available)
    for font in missing_fonts:
        warnings.append(f"Explicit font is not installed and may be substituted: {font}")
    details = {
        "slide_count": len(prs.slides),
        "slide_width_inches": round(width / 914400, 4),
        "slide_height_inches": round(height / 914400, 4),
        "baseline_deck_sha256": baseline.get("deck_sha256"),
        "explicit_fonts": sorted(fonts_used),
        "missing_explicit_fonts": missing_fonts,
        "slides": slide_reports,
        "scope": "Geometry, notes, density and explicit-font checks only; text overflow and visual fidelity require rendered-page review.",
    }
    return details, errors, warnings


def make_contact_sheet(images: list[Path], output: Path, columns: int = 3) -> str | None:
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return "Pillow unavailable; contact sheet not created"
    if not images:
        return "No page images; contact sheet not created"
    thumb_width = 480
    label_height = 28
    thumbnails = []
    for number, path in enumerate(images, 1):
        with Image.open(path) as source:
            image = source.convert("RGB")
            ratio = thumb_width / image.width
            image = image.resize((thumb_width, max(1, int(image.height * ratio))))
            thumbnails.append((number, image))
    cell_height = max(image.height for _, image in thumbnails) + label_height
    rows = (len(thumbnails) + columns - 1) // columns
    sheet = Image.new("RGB", (columns * thumb_width, rows * cell_height), "white")
    draw = ImageDraw.Draw(sheet)
    for index, (number, image) in enumerate(thumbnails):
        x = (index % columns) * thumb_width
        y = (index // columns) * cell_height
        draw.text((x + 8, y + 6), f"Slide {number}", fill="black")
        sheet.paste(image, (x, y + label_height))
    sheet.save(output)
    return None


def render(args: argparse.Namespace) -> None:
    deck = Path(args.deck).resolve()
    outdir = Path(args.outdir).resolve()
    report_path = Path(args.report).resolve()
    errors: list[str] = []
    warnings: list[str] = []
    commands = []
    if not deck.is_file():
        write_json(report_path, {"deck": str(deck), "created_at": now_utc(), "status": "failed", "errors": ["Deck file does not exist"]})
        raise FileNotFoundError(deck)
    outdir.mkdir(parents=True, exist_ok=True)
    if any(outdir.iterdir()):
        raise ValueError("Render outdir must be empty to prevent stale PDF/PNG artifacts from being reported as new")
    deck_hash = sha256_file(deck)
    try:
        static, static_errors, static_warnings = static_deck_checks(
            deck, args.expected_slides, args.baseline_manifest
        )
    except Exception as error:
        write_json(
            report_path,
            {"deck": str(deck), "deck_sha256": deck_hash, "created_at": now_utc(), "status": "failed", "errors": [f"PPTX inspection failed: {error}"]},
        )
        raise
    errors.extend(static_errors)
    warnings.extend(static_warnings)
    deck_manifest = read_json(args.deck_manifest) if args.deck_manifest else None
    if deck_manifest is not None:
        if deck_manifest.get("deck_sha256") != deck_hash:
            errors.append("Deck manifest hash does not match the deck being rendered")
        warnings.extend(f"Build manifest: {message}" for message in deck_manifest.get("warnings", []))
    pdf = outdir / f"{deck.stem}.pdf"
    if shutil.which("soffice") is None:
        export = {
            "command": ["soffice"],
            "returncode": 127,
            "stdout": "",
            "stderr": "soffice executable not found",
            "timed_out": False,
        }
    else:
        with tempfile.TemporaryDirectory(prefix="ppt-render-profile-") as profile:
            profile_uri = Path(profile).resolve().as_uri()
            export = run_command(
                [
                    "soffice",
                    "--headless",
                    f"-env:UserInstallation={profile_uri}",
                    "--convert-to",
                    "pdf:impress_pdf_Export",
                    "--outdir",
                    str(outdir),
                    str(deck),
                ],
                args.timeout,
            )
    commands.append(export)
    if export["returncode"] != 0 or not pdf.is_file():
        if export.get("timed_out"):
            errors.append("LibreOffice export timed out")
        errors.append("LibreOffice did not produce the expected PDF")
        report = {
            "deck": str(deck),
            "deck_sha256": deck_hash,
            "created_at": now_utc(),
            "status": "failed",
            "errors": errors,
            "warnings": warnings,
            "commands": commands,
            "static_checks": static,
            "visual_review_required": True,
        }
        write_json(report_path, report)
        raise RuntimeError(f"Rendering failed; see {report_path}")
    if shutil.which("pdfinfo") is None:
        warnings.append("pdfinfo unavailable; PDF page count was not independently checked")
        pdf_pages = None
    else:
        info = run_command(["pdfinfo", str(pdf)], args.timeout)
        commands.append(info)
        pdf_pages = None
        for line in info["stdout"].splitlines():
            if line.startswith("Pages:"):
                try:
                    pdf_pages = int(line.split(":", 1)[1].strip())
                except ValueError:
                    pass
        if info["returncode"] != 0 or pdf_pages is None:
            errors.append("Could not read PDF page count")
        elif pdf_pages != static["slide_count"]:
            errors.append(f"PDF page count {pdf_pages} differs from PPTX slide count {static['slide_count']}")
    if shutil.which("pdftoppm") is None:
        errors.append("pdftoppm unavailable; no rendered PNG previews created")
        images: list[Path] = []
    else:
        raster = run_command(
            ["pdftoppm", "-png", "-r", str(args.dpi), str(pdf), str(outdir / "slide")],
            args.timeout,
        )
        commands.append(raster)
        if raster["returncode"] != 0:
            errors.append("pdftoppm timed out" if raster.get("timed_out") else "pdftoppm failed")
        images = sorted(outdir.glob("slide-*.png"), key=lambda path: int(path.stem.split("-")[-1]))
        if pdf_pages is not None and len(images) != pdf_pages:
            errors.append(f"PNG count {len(images)} differs from PDF page count {pdf_pages}")
    contact_sheet = outdir / "contact_sheet.png"
    try:
        contact_warning = make_contact_sheet(images, contact_sheet)
    except (OSError, ValueError) as error:
        contact_warning = f"Contact sheet failed: {error}"
    if contact_warning:
        warnings.append(contact_warning)
    automated_status = "failed" if errors else ("pass_with_warnings" if warnings else "pass")
    report = {
        "deck": str(deck),
        "deck_sha256": deck_hash,
        "deck_manifest_sha256": sha256_file(args.deck_manifest) if args.deck_manifest else None,
        "pdf": str(pdf),
        "pdf_sha256": sha256_file(pdf),
        "created_at": now_utc(),
        "status": "failed" if errors else "needs_visual_review",
        "automated_status": automated_status,
        "errors": errors,
        "warnings": warnings,
        "commands": commands,
        "static_checks": static,
        "pdf_page_count": pdf_pages,
        "png_pages": [str(path) for path in images],
        "contact_sheet": str(contact_sheet) if contact_sheet.is_file() else None,
        "visual_review_required": True,
    }
    write_json(report_path, report)
    print(json.dumps({"report": str(report_path), "pdf": str(pdf), "png_pages": len(images), "status": report["status"]}, ensure_ascii=False))


def finalize(args: argparse.Namespace) -> None:
    render_report = read_json(args.report)
    visual = read_json(args.visual_review)
    page_count = int(render_report.get("pdf_page_count") or render_report.get("static_checks", {}).get("slide_count") or 0)
    reviews = {int(item["slide"]): item for item in visual.get("slides", [])}
    missing = [number for number in range(1, page_count + 1) if number not in reviews]
    not_passed = [number for number, item in sorted(reviews.items()) if item.get("status") != "pass"]
    errors = list(render_report.get("errors", []))
    deck_hash = render_report.get("deck_sha256")
    if not deck_hash or visual.get("deck_sha256") != deck_hash:
        errors.append("Visual review deck_sha256 is missing or does not match the rendered deck")
    if missing:
        errors.append(f"Visual review missing for slides: {missing}")
    if not_passed:
        errors.append(f"Visual review did not pass for slides: {not_passed}")
    if visual.get("source_comparison_completed") is not True:
        errors.append("Source figure/text comparison was not explicitly completed")
    evidence_status = None
    evidence_hash = None
    if not args.evidence_report:
        errors.append("An evidence report bound to the final deck is required")
    else:
        evidence = read_json(args.evidence_report)
        evidence_status = evidence.get("status")
        evidence_hash = evidence.get("deck_sha256")
        if evidence.get("error_count", 1):
            errors.append("Evidence validation still contains errors")
        if not evidence_hash or evidence_hash != deck_hash:
            errors.append("Evidence report deck_sha256 is missing or does not match the rendered deck")
    result = {
        "created_at": now_utc(),
        "deck_sha256": render_report.get("deck_sha256"),
        "render_report": str(Path(args.report).resolve()),
        "visual_review": visual,
        "evidence_report_status": evidence_status,
        "evidence_report_deck_sha256": evidence_hash,
        "errors": errors,
        "warnings": render_report.get("warnings", []),
        "status": "ready" if not errors else "changes_requested",
        "scope": "Release status covers recorded automated, visual and evidence checks; it is not a benchmark score.",
    }
    write_json(args.output, result)
    print(json.dumps({"output": str(Path(args.output).resolve()), "status": result["status"]}, ensure_ascii=False))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    command = subparsers.add_parser("render", help="Export PDF/PNG and run automated checks")
    command.add_argument("--deck", required=True)
    command.add_argument("--outdir", required=True)
    command.add_argument("--report", required=True)
    command.add_argument("--expected-slides", type=int)
    command.add_argument("--baseline-manifest", help="Starting-deck manifest; unchanged baseline layout/notes issues become warnings")
    command.add_argument("--deck-manifest", help="Manifest for this exact deck; binds build warnings and hash")
    command.add_argument("--dpi", type=int, default=120)
    command.add_argument("--timeout", type=int, default=120)
    command.set_defaults(func=render)

    command = subparsers.add_parser("finalize", help="Combine automated, visual and evidence review into a release report")
    command.add_argument("--report", required=True)
    command.add_argument("--visual-review", required=True)
    command.add_argument("--evidence-report", required=True)
    command.add_argument("--output", required=True)
    command.set_defaults(func=finalize)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
