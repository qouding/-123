#!/usr/bin/env python3
"""Inventory real case files and extract PDF text without interpreting science."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def command_output(command: list[str], timeout: int = 60) -> dict[str, Any]:
    try:
        completed = subprocess.run(
            command, capture_output=True, text=True, timeout=timeout, check=False
        )
        return {
            "command": command,
            "returncode": completed.returncode,
            "stdout": completed.stdout[-10000:],
            "stderr": completed.stderr[-10000:],
        }
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"command": command, "returncode": None, "error": str(exc)}


def pdf_page_count(path: Path) -> tuple[int | None, dict[str, Any] | None]:
    if not shutil.which("pdfinfo"):
        return None, {"error": "pdfinfo not available"}
    result = command_output(["pdfinfo", str(path)])
    count = None
    if result.get("returncode") == 0:
        for line in result.get("stdout", "").splitlines():
            if line.startswith("Pages:"):
                try:
                    count = int(line.split(":", 1)[1].strip())
                except ValueError:
                    pass
    return count, result


def extract_pdf(path: Path, text_dir: Path, relative: Path) -> dict[str, Any]:
    record: dict[str, Any] = {}
    pages, page_info = pdf_page_count(path)
    record["page_count"] = pages
    record["page_count_check"] = page_info
    executable = shutil.which("pdftotext")
    if not executable:
        record["text_extraction"] = {"status": "unavailable", "error": "pdftotext not available"}
        return record
    text_dir.mkdir(parents=True, exist_ok=True)
    safe_stem = hashlib.sha256(str(relative).encode("utf-8")).hexdigest()[:12] + "-" + path.stem
    output = text_dir / f"{safe_stem}.txt"
    result = command_output([executable, "-layout", str(path), str(output)], timeout=120)
    result["status"] = "success" if result.get("returncode") == 0 and output.exists() else "failed"
    if result["status"] == "success":
        text = output.read_text(encoding="utf-8", errors="replace")
        page_texts = text.split("\f")
        if page_texts and not page_texts[-1].strip():
            page_texts.pop()
        result.update(
            {
                "text_path": str(output),
                "characters": len(text),
                "non_whitespace_characters": sum(not char.isspace() for char in text),
                "text_pages": len(page_texts),
                "characters_by_page": [len(page.strip()) for page in page_texts],
                "page_separator": "form-feed (\\f); original PDF page order",
            }
        )
        if sum(not char.isspace() for char in text) < 100:
            result["warning"] = "Very little extracted text; inspect rendered pages and consider OCR."
    record["text_extraction"] = result
    return record


def image_metadata(path: Path) -> dict[str, Any]:
    try:
        from PIL import Image

        with Image.open(path) as image:
            return {
                "format": image.format,
                "width_px": image.width,
                "height_px": image.height,
                "mode": image.mode,
                "dpi": image.info.get("dpi"),
            }
    except Exception as exc:  # Inventory must continue past a damaged figure.
        return {"error": f"{type(exc).__name__}: {exc}"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--text-dir", type=Path)
    parser.add_argument(
        "--no-pdf-text", action="store_true", help="Inventory PDFs without running pdftotext."
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    root = args.input_dir.resolve()
    if not root.is_dir():
        raise SystemExit(f"Input directory does not exist: {root}")
    records: list[dict[str, Any]] = []
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            records.append({"path": str(path), "type": "symlink", "warning": "Not followed"})
            continue
        if not path.is_file():
            continue
        relative = path.relative_to(root)
        suffix = path.suffix.lower()
        record: dict[str, Any] = {
            "path": str(path),
            "relative_path": relative.as_posix(),
            "name": path.name,
            "suffix": suffix,
            "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
        }
        try:
            if suffix == ".pdf":
                record["type"] = "pdf"
                if not args.no_pdf_text and args.text_dir:
                    record.update(extract_pdf(path, args.text_dir, relative))
                else:
                    record["page_count"], record["page_count_check"] = pdf_page_count(path)
            elif suffix in {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".gif", ".webp"}:
                record["type"] = "image"
                record.update(image_metadata(path))
            elif suffix in {".pptx", ".pptm"}:
                record["type"] = "presentation"
                record["next_step"] = "Inspect with scripts/pptx_inventory.py"
            elif suffix == ".json":
                record["type"] = "json"
                try:
                    parsed = json.loads(path.read_text(encoding="utf-8"))
                    if path.name == "case.json" and isinstance(parsed, dict):
                        record["case_id"] = parsed.get("case_id", parsed.get("id"))
                        record["has_output_contract"] = "output_contract" in parsed
                except Exception as exc:
                    record["error"] = f"Invalid JSON: {exc}"
            else:
                record["type"] = "other"
        except Exception as exc:
            record["processing_error"] = f"{type(exc).__name__}: {exc}"
        records.append(record)

    inventory = {
        "schema_version": "1.0",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "input_dir": str(root),
        "python": sys.version,
        "platform": platform.platform(),
        "file_count": sum(record.get("type") not in {None, "symlink"} for record in records),
        "files": records,
        "notes": [
            "Hashes identify the exact input versions; extraction does not validate scientific content.",
            "Consult rendered source pages when PDF text is sparse or figure content is required.",
        ],
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(inventory, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"out": str(args.out), "file_count": inventory["file_count"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
