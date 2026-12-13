#!/usr/bin/env python3
"""Index a PDF into page-addressable text without adding an answer layer."""

import argparse
import hashlib
import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def run_text(command):
    return subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    pdf = Path(args.pdf).expanduser().resolve()
    out = Path(args.out).expanduser().resolve()
    record = {
        "source_file": str(pdf),
        "source_name": pdf.name,
        "status": "failed",
        "pages": [],
        "warnings": [],
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    if not pdf.is_file():
        record["error"] = "PDF_NOT_FOUND"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        raise SystemExit(2)
    record["sha256"] = sha256(pdf)
    record["bytes"] = pdf.stat().st_size
    executable = shutil.which("pdftotext")
    if not executable:
        record["error"] = "PDFTOTEXT_UNAVAILABLE"
        record["next_action"] = "Use the provided PDF text tool or OCR; do not infer page text."
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        raise SystemExit(3)

    command = [executable, "-layout", str(pdf), "-"]
    proc = run_text(command)
    if proc.returncode != 0:
        record["warnings"].append("layout extraction failed; raw extraction attempted")
        command = [executable, "-raw", str(pdf), "-"]
        proc = run_text(command)
    if proc.returncode != 0:
        record["error"] = "PDF_TEXT_EXTRACTION_FAILED"
        record["stderr"] = proc.stderr.decode("utf-8", errors="replace")[-4000:]
    else:
        text = proc.stdout.decode("utf-8", errors="replace")
        chunks = text.split("\f")
        if chunks and not chunks[-1].strip():
            chunks.pop()
        record["pages"] = [{"pdf_page": i, "text": chunk} for i, chunk in enumerate(chunks, 1)]
        record["page_count"] = len(chunks)
        empty = [p["pdf_page"] for p in record["pages"] if not p["text"].strip()]
        record["empty_text_pages"] = empty
        record["extraction_command"] = command[:-2] + ["PDF", "-"]
        if not chunks:
            record["status"] = "no_text"
            record["error"] = "NO_PAGE_TEXT"
        elif empty:
            record["status"] = "partial_text"
            record["warnings"].append("Empty pages may be scanned or figure-only; inspect rendered pages/OCR.")
        else:
            record["status"] = "indexed"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"out": str(out), "status": record["status"], "pages": len(record["pages"])}, ensure_ascii=False))
    raise SystemExit(0 if record["status"] in {"indexed", "partial_text"} else 4)


if __name__ == "__main__":
    main()
