#!/usr/bin/env python3
"""Render PPTX to PDF and page PNGs with an isolated LibreOffice profile."""

import argparse
import hashlib
import json
import math
import re
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageDraw


SUCCESS_STATUS = "rendered_requires_visual_inspection"


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def output_text(value, limit=4000):
    if value is None:
        return ""
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    return str(value)[-limit:]


def run(command, timeout=180):
    """Return an observed command result, including launch failures and timeouts."""
    try:
        proc = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout,
            check=False,
        )
        return {
            "command": command,
            "returncode": proc.returncode,
            "stdout": output_text(proc.stdout),
            "stderr": output_text(proc.stderr),
        }
    except subprocess.TimeoutExpired as exc:
        return {
            "command": command,
            "returncode": 124,
            "stdout": output_text(exc.stdout, 1000),
            "stderr": output_text(exc.stderr, 1000),
            "timed_out": True,
            "timeout_seconds": timeout,
            "error": "TIMEOUT",
        }
    except Exception as exc:
        return {
            "command": command,
            "returncode": 1,
            "stdout": "",
            "stderr": output_text(str(exc), 1000),
            "invocation_error": True,
            "error": f"{type(exc).__name__}: {exc}",
        }


def contact_sheet(images, output, columns=3):
    if not images:
        return
    thumb_w, thumb_h, label_h = 480, 270, 28
    rows = math.ceil(len(images) / columns)
    sheet = Image.new("RGB", (columns * thumb_w, rows * (thumb_h + label_h)), "#d9dde3")
    draw = ImageDraw.Draw(sheet)
    for index, path in enumerate(images):
        with Image.open(path) as source:
            image = source.convert("RGB")
            image.thumbnail((thumb_w - 12, thumb_h - 12))
        x = (index % columns) * thumb_w
        y = (index // columns) * (thumb_h + label_h)
        sheet.paste(image, (x + (thumb_w - image.width) // 2, y + (thumb_h - image.height) // 2))
        draw.text((x + 8, y + thumb_h + 5), f"Slide {index + 1}", fill="#111827")
    sheet.save(output)


def command_error(prefix, result):
    if result.get("timed_out"):
        return f"{prefix}_TIMEOUT"
    if result.get("invocation_error"):
        return f"{prefix}_INVOCATION_FAILED"
    return f"{prefix}_FAILED"


def remove_stale_outputs(final_pdf, slides_dir, sheet):
    """Remove only this renderer's known outputs, never require out-dir to be empty."""
    for target in [final_pdf, sheet, *slides_dir.glob("slide-*.png"), *slides_dir.glob("page-*.png")]:
        if target.is_file() or target.is_symlink():
            target.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deck", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--work-dir", required=True)
    parser.add_argument("--pdf-name", default="presentation.pdf", help="Output PDF basename; defaults to presentation.pdf")
    parser.add_argument("--dpi", type=int, default=144)
    parser.add_argument("--timeout", type=float, default=180, help="Timeout in seconds for each external command; defaults to 180")
    args = parser.parse_args()
    if Path(args.pdf_name).name != args.pdf_name or not args.pdf_name.lower().endswith(".pdf"):
        parser.error("--pdf-name must be a simple .pdf basename")
    if args.timeout <= 0:
        parser.error("--timeout must be greater than zero")
    if args.dpi <= 0:
        parser.error("--dpi must be greater than zero")

    deck = Path(args.deck).expanduser().resolve()
    out_dir = Path(args.out_dir).expanduser().resolve()
    work = Path(args.work_dir).expanduser().resolve()
    slides_dir = out_dir / "slides"
    final_pdf = out_dir / args.pdf_name
    sheet = out_dir / "contact_sheet.png"
    out_dir.mkdir(parents=True, exist_ok=True)
    slides_dir.mkdir(parents=True, exist_ok=True)
    report = {
        "deck": str(deck),
        "deck_sha256": None,
        "status": "failed",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "timeout_seconds": args.timeout,
        "commands": [],
        "pdf": None,
        "pdf_page_count": None,
        "previews": [],
        "contact_sheet": None,
        "visual_inspection": "not_performed_by_this_script",
    }

    try:
        # Stale files must not survive a failed run and masquerade as its output.
        remove_stale_outputs(final_pdf, slides_dir, sheet)
        if deck.is_file():
            report["deck_sha256"] = sha256(deck)

        office = shutil.which("libreoffice") or shutil.which("soffice")
        rasterizer = shutil.which("pdftoppm")
        pdfinfo = shutil.which("pdfinfo")
        if not deck.is_file():
            report["error"] = "DECK_NOT_FOUND"
        elif not office:
            report["error"] = "LIBREOFFICE_UNAVAILABLE"
        elif not rasterizer:
            report["error"] = "PDFTOPPM_UNAVAILABLE"
        else:
            # A unique conversion directory makes an old deck.stem.pdf impossible to reuse.
            work.mkdir(parents=True, exist_ok=True)
            run_work = Path(tempfile.mkdtemp(prefix="render-", dir=str(work)))
            report["work_dir"] = str(run_work)
            profile = run_work / "libreoffice-profile"
            command = [
                office,
                "--headless",
                f"-env:UserInstallation={profile.as_uri()}",
                "--convert-to",
                "pdf",
                "--outdir",
                str(run_work),
                str(deck),
            ]
            conversion = run(command, args.timeout)
            report["commands"].append(conversion)
            converted = run_work / f"{deck.stem}.pdf"
            if conversion["returncode"] != 0 or not converted.is_file() or converted.stat().st_size == 0:
                report["error"] = command_error("PDF_EXPORT", conversion)
            else:
                shutil.copy2(converted, final_pdf)
                report["pdf"] = {"path": str(final_pdf), "sha256": sha256(final_pdf), "bytes": final_pdf.stat().st_size}

                # pdfinfo is an independent page-count observation, not a restatement of PNG count.
                if pdfinfo:
                    info = run([pdfinfo, str(final_pdf)], args.timeout)
                    report["commands"].append(info)
                    match = re.search(r"^Pages:\s+(\d+)\s*$", info.get("stdout", ""), re.MULTILINE)
                    if info["returncode"] != 0:
                        report["error"] = command_error("PDFINFO", info)
                    elif not match:
                        report["error"] = "PDFINFO_PAGE_COUNT_UNAVAILABLE"
                    else:
                        report["pdf_page_count"] = int(match.group(1))

                if "error" not in report:
                    prefix = slides_dir / "page"
                    raster = run([rasterizer, "-png", "-r", str(args.dpi), str(final_pdf), str(prefix)], args.timeout)
                    report["commands"].append(raster)
                    generated = list(slides_dir.glob("page-*.png"))
                    generated.sort(key=lambda p: int(re.search(r"-(\d+)\.png$", p.name).group(1)))
                    previews = []
                    for index, source in enumerate(generated, 1):
                        target = slides_dir / f"slide-{index:03d}.png"
                        source.replace(target)
                        with Image.open(target) as image:
                            dimensions = list(image.size)
                        previews.append({"slide": index, "path": str(target), "pixels": dimensions, "sha256": sha256(target)})
                    report["previews"] = previews
                    report["page_count"] = len(previews)
                    if raster["returncode"] != 0 or not previews:
                        report["error"] = command_error("PNG_RENDER", raster)
                    elif report["pdf_page_count"] is not None and report["pdf_page_count"] != len(previews):
                        report["error"] = "PDF_PAGE_COUNT_MISMATCH"
                    else:
                        contact_sheet([Path(item["path"]) for item in previews], sheet)
                        report["contact_sheet"] = str(sheet)
                        report["status"] = SUCCESS_STATUS

                # Detect an input replaced while external commands were running.
                final_deck_hash = sha256(deck)
                if final_deck_hash != report["deck_sha256"]:
                    report["deck_sha256"] = final_deck_hash
                    report["status"] = "failed"
                    report["error"] = "DECK_CHANGED_DURING_RENDER"
    except Exception as exc:
        report["status"] = "failed"
        report["error"] = f"RENDER_{type(exc).__name__}: {exc}"

    report["finished_at"] = datetime.now(timezone.utc).isoformat()
    report_path = out_dir / "render_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"out": str(report_path), "status": report["status"], "pages": len(report["previews"])}, ensure_ascii=False))
    raise SystemExit(0 if report["status"] == SUCCESS_STATUS else 1)


if __name__ == "__main__":
    main()
