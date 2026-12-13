#!/usr/bin/env python3
"""Inventory actual case files, contracts, PDFs, decks, tools, and fonts."""
from __future__ import annotations

import argparse
import importlib
import json
import os
import platform
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from deck_tools import dump_json, load_json, sha256_file

SUPPORTED_SUFFIXES = {".pdf", ".pptx", ".ppt", ".potx", ".txt", ".md", ".json", ".csv", ".tsv", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".svg", ".ttf", ".otf"}


def command_version(command: str, args: list[str] | None = None) -> str | None:
    executable = shutil.which(command)
    if not executable:
        return None
    try:
        result = subprocess.run([executable] + (args or ["--version"]), capture_output=True, text=True, timeout=12)
        output = (result.stdout or result.stderr).strip().splitlines()
        return output[0] if output else f"available: {executable}"
    except (OSError, subprocess.TimeoutExpired):
        return f"available: {executable}; version query failed"


def pptx_inventory(path: Path) -> dict[str, Any]:
    try:
        Presentation = importlib.import_module("pptx").Presentation
        prs = Presentation(path)
        layouts = [{"index": i, "name": layout.name, "placeholders": [
            {"index": ph.placeholder_format.idx, "name": ph.name, "type": str(ph.placeholder_format.type)}
            for ph in layout.placeholders
        ]} for i, layout in enumerate(prs.slide_layouts)]
        slides = []
        for index, slide in enumerate(prs.slides, 1):
            texts = []
            shapes = []
            for shape in slide.shapes:
                text = shape.text.strip() if getattr(shape, "has_text_frame", False) else ""
                if text:
                    texts.append(text[:500])
                shapes.append({"name": shape.name, "type": str(shape.shape_type), "placeholder": bool(shape.is_placeholder), "text_preview": text[:160]})
            notes = slide.notes_slide.notes_text_frame.text.strip()
            slides.append({"slide_number": index, "layout": slide.slide_layout.name, "text_preview": texts, "notes_characters": len(notes), "shapes": shapes})
        return {"slide_width_inches": prs.slide_width / 914400, "slide_height_inches": prs.slide_height / 914400, "slide_count": len(slides), "layouts": layouts, "slides": slides}
    except Exception as error:
        return {"error": f"{type(error).__name__}: {error}"}


def pdf_inventory(path: Path) -> dict[str, Any]:
    try:
        fitz = importlib.import_module("fitz")
        document = fitz.open(path)
        pages = []
        for index, page in enumerate(document):
            text = page.get_text("text")
            pages.append({"page": index + 1, "characters": len(text), "images": len(page.get_images(full=True)), "width_points": page.rect.width, "height_points": page.rect.height})
        result = {"page_count": len(document), "metadata": document.metadata, "needs_password": bool(document.needs_pass), "pages": pages}
        document.close()
        return result
    except Exception as error:
        return {"error": f"{type(error).__name__}: {error}"}


def find_case_id(case: dict[str, Any], input_dir: Path) -> str:
    for key in ("case_id", "id", "instance_id"):
        if case.get(key) is not None:
            return str(case[key])
    return input_dir.name


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="/input")
    parser.add_argument("--work", default="/app/work")
    parser.add_argument("--output", default="/app/output")
    args = parser.parse_args()
    input_dir, work, output = Path(args.input), Path(args.work), Path(args.output)
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case = load_json(case_path) if case_path.is_file() else {}
    case_id = find_case_id(case, input_dir)
    files = []
    for path in sorted(input_dir.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        record: dict[str, Any] = {
            "path": str(path),
            "relative_path": str(path.relative_to(input_dir)),
            "suffix": path.suffix.lower(),
            "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
        }
        if path.suffix.lower() in {".pptx", ".potx"}:
            record["presentation"] = pptx_inventory(path)
        elif path.suffix.lower() == ".pdf":
            record["pdf"] = pdf_inventory(path)
        elif path.suffix.lower() not in SUPPORTED_SUFFIXES:
            record["note"] = "Unrecognized suffix; inspect actual task references before use."
        files.append(record)
    modules = {}
    for name in ("pptx", "fitz", "PIL", "lxml"):
        try:
            module = importlib.import_module(name)
            modules[name] = getattr(module, "__version__", "available")
        except ImportError:
            modules[name] = None
    tools = {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "libreoffice": command_version("libreoffice"),
        "soffice": command_version("soffice"),
        "pdftotext": command_version("pdftotext", ["-v"]),
        "pdftoppm": command_version("pdftoppm", ["-v"]),
        "pdfinfo": command_version("pdfinfo", ["-v"]),
        "fc-list": command_version("fc-list", ["--version"]),
    }
    fonts = []
    if shutil.which("fc-list"):
        try:
            result = subprocess.run(["fc-list", ":", "family"], capture_output=True, text=True, timeout=15)
            fonts = sorted({line.strip() for line in result.stdout.splitlines() if line.strip()})
        except subprocess.TimeoutExpired:
            fonts = []
    contract = case.get("output_contract", {}) if isinstance(case, dict) else {}
    contract_fields = list(contract.get("properties", {}).keys()) if isinstance(contract, dict) and "properties" in contract else list(contract.keys()) if isinstance(contract, dict) else []
    inventory = {
        "case_id": case_id,
        "input_dir": str(input_dir),
        "case_json_present": case_path.is_file(),
        "task_md_present": task_path.is_file(),
        "case_top_level_keys": list(case.keys()) if isinstance(case, dict) else [],
        "output_contract_fields": contract_fields,
        "files": files,
        "python_modules": modules,
        "tools": tools,
        "font_families": fonts,
        "unrecognized_or_missing_inputs": [item["relative_path"] for item in files if "note" in item or "error" in item.get("pdf", {}) or "error" in item.get("presentation", {})],
    }
    dump_json(work / "input_inventory.json", inventory)
    run_record = {
        "case_id": case_id,
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "input_files": [{"relative_path": item["relative_path"], "sha256": item["sha256"]} for item in files],
        "output_contract_fields": contract_fields,
        "tools": tools,
        "python_modules": modules,
        "font_families": fonts,
        "constraints": {},
        "uncertainties": [],
        "change_records": [{"operation": "input_inventory", "detail": "Read actual input files and inventoried tools; no scientific content inferred from labels."}],
    }
    dump_json(output / "run_record.json", run_record)
    print(f"case_id={case_id}; files={len(files)}; output_contract_fields={contract_fields}")
    print(f"Wrote {work / 'input_inventory.json'} and {output / 'run_record.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
