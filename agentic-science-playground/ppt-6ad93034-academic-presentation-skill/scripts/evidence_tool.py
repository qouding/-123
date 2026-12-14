#!/usr/bin/env python3
"""Extract PDF text, validate slide evidence, and check the original result contract."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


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


def normalize(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().casefold()


def numeric_tokens(text: Any) -> list[str]:
    pattern = r"(?<![\w.])[+-]?(?:\d+(?:,\d{3})*(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?%?"
    return re.findall(pattern, str(text or ""))


def manifest_shape_texts(shape: dict[str, Any]) -> list[str]:
    texts = [shape["text"]] if shape.get("text") else []
    for row in shape.get("table", []):
        texts.extend(str(cell) for cell in row if str(cell))
    for child in shape.get("children", []):
        texts.extend(manifest_shape_texts(child))
    return texts


def extract_pdf(args: argparse.Namespace) -> None:
    if shutil.which("pdftotext") is None:
        raise RuntimeError("pdftotext is unavailable; use the provided PDF text tool or OCR instead")
    pdf = Path(args.pdf).resolve()
    if not pdf.is_file():
        raise FileNotFoundError(pdf)
    process = subprocess.run(
        ["pdftotext", "-layout", "-enc", "UTF-8", str(pdf), "-"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if process.returncode != 0:
        raise RuntimeError(process.stderr.decode("utf-8", errors="replace"))
    text = process.stdout.decode("utf-8", errors="replace")
    raw_pages = text.split("\f")
    if raw_pages and not raw_pages[-1].strip():
        raw_pages.pop()
    pages = [
        {"page": number, "text": page.strip(), "character_count": len(page.strip())}
        for number, page in enumerate(raw_pages, 1)
    ]
    low_text_pages = [page["page"] for page in pages if page["character_count"] < int(args.min_page_chars)]
    result = {
        "source_id": args.source_id or pdf.stem,
        "source_path": str(pdf),
        "source_sha256": sha256_file(pdf),
        "extracted_at": now_utc(),
        "extraction_method": "pdftotext -layout -enc UTF-8",
        "page_count": len(pages),
        "pages": pages,
        "warnings": [
            f"Low text yield on pages: {low_text_pages}; inspect page images and use OCR where needed"
        ]
        if low_text_pages
        else [],
    }
    write_json(args.output, result)


def initialize_map(args: argparse.Namespace) -> None:
    storyboard_path = Path(args.storyboard).resolve()
    storyboard = read_json(storyboard_path)
    slides = []
    for number, slide in enumerate(storyboard.get("slides", []), 1):
        entries = copy.deepcopy(slide.get("evidence", []))
        for item in entries:
            asset = item.get("asset_path")
            if asset and not Path(asset).is_absolute():
                item["asset_path_original"] = asset
                item["asset_path"] = str((storyboard_path.parent / asset).resolve())
        slides.append(
            {
                "slide": number,
                "title": slide.get("title", ""),
                "narrative_role": slide.get("narrative_role", ""),
                "uncertainty": slide.get("uncertainty", ""),
                "declared_evidence_ids": [str(value) for value in slide.get("evidence_ids", [])],
                "evidence": entries,
                "no_source_reason": slide.get("no_source_reason", ""),
            }
        )
    write_json(
        args.output,
        {
            "case_id": storyboard.get("case_id", "UNKNOWN"),
            "created_at": now_utc(),
            "storyboard_sha256": sha256_file(storyboard_path),
            "slides": slides,
        },
    )


def validate_map(args: argparse.Namespace) -> None:
    evidence_path = Path(args.evidence).resolve()
    evidence = read_json(evidence_path)
    base = evidence_path.parent
    source_docs = [read_json(path) for path in args.sources]
    sources = {str(document["source_id"]): document for document in source_docs}
    manifest = read_json(args.manifest) if args.manifest else None
    manifest_slides = {
        int(slide["slide"]): slide for slide in (manifest or {}).get("slides", [])
    }
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    def issue(collection: list[dict[str, Any]], slide: Any, evidence_id: str, message: str) -> None:
        collection.append({"slide": slide, "evidence_id": evidence_id, "message": message})

    covered_slides = []
    seen_ids: dict[str, int] = {}
    seen_slide_numbers: set[int] = set()
    for slide in evidence.get("slides", []):
        number = int(slide["slide"])
        if number in seen_slide_numbers:
            issue(errors, number, "", "Duplicate slide entry in evidence map")
        seen_slide_numbers.add(number)
        entries = slide.get("evidence", [])
        actual_ids = [str(item.get("evidence_id", "")) for item in entries]
        if "declared_evidence_ids" in slide:
            declared_ids = [str(value) for value in slide.get("declared_evidence_ids", [])]
            if declared_ids != actual_ids:
                issue(
                    errors,
                    number,
                    "",
                    f"Declared evidence IDs {declared_ids} do not match ordered entry IDs {actual_ids}",
                )
        if entries:
            covered_slides.append(number)
        elif not slide.get("no_source_reason"):
            issue(errors, number, "", "No evidence entries and no explicit no_source_reason")
        visible_text = normalize(
            " ".join(
                text
                for shape in manifest_slides.get(number, {}).get("shapes", [])
                for text in manifest_shape_texts(shape)
            )
        )
        for item in entries:
            evidence_id = str(item.get("evidence_id", ""))
            if not evidence_id:
                issue(errors, number, evidence_id, "Missing evidence_id")
            elif evidence_id in seen_ids:
                issue(errors, number, evidence_id, f"Duplicate global evidence_id; first used on slide {seen_ids[evidence_id]}")
            else:
                seen_ids[evidence_id] = number
            claim = str(item.get("claim", "")).strip()
            if not claim:
                issue(errors, number, evidence_id, "Missing exact claim text")
            elif manifest is not None and normalize(claim) not in visible_text:
                issue(errors, number, evidence_id, "Claim is not present in the corresponding deck slide's visible text")
            status = item.get("status", "supported")
            if status not in {"supported", "uncertain", "not_applicable"}:
                issue(errors, number, evidence_id, f"Invalid status: {status}")
            if status == "uncertain" and not (item.get("uncertainty") or slide.get("uncertainty")):
                issue(errors, number, evidence_id, "Uncertain evidence requires an explicit uncertainty statement")
            if status == "not_applicable":
                if not slide.get("no_source_reason"):
                    issue(errors, number, evidence_id, "not_applicable evidence requires slide no_source_reason")
                continue
            checks = item.get("numeric_checks", [])
            check_values = [
                str(check if isinstance(check, str) else check.get("value", ""))
                for check in checks
            ]
            for token in numeric_tokens(claim):
                if not any(normalize(token) in normalize(value) for value in check_values):
                    issue(errors, number, evidence_id, f"Numeric token in claim lacks a numeric_checks entry: {token}")
            source_id = str(item.get("source_id", ""))
            if source_id not in sources:
                issue(errors, number, evidence_id, f"Unknown source_id: {source_id}")
                continue
            document = sources[source_id]
            pages = {int(page["page"]): page for page in document.get("pages", [])}
            try:
                page_number = int(item["page"])
            except (KeyError, TypeError, ValueError):
                issue(errors, number, evidence_id, "A valid one-based source page is required")
                continue
            if page_number not in pages:
                issue(errors, number, evidence_id, f"Page {page_number} not present in {source_id}")
                continue
            page_text = pages[page_number].get("text", "")
            support_kind = item.get("support_kind", "text")
            quote = str(item.get("verbatim_support", "")).strip()
            if support_kind == "text":
                if not quote:
                    issue(errors, number, evidence_id, "Text evidence requires verbatim_support")
                elif normalize(quote) not in normalize(page_text):
                    issue(errors, number, evidence_id, "verbatim_support is not an exact whitespace-normalized substring of the cited page")
            elif support_kind in {"figure", "table", "image"}:
                if not item.get("locator"):
                    issue(errors, number, evidence_id, "Visual/table evidence requires a figure, table or region locator")
                if quote and normalize(quote) not in normalize(page_text):
                    issue(warnings, number, evidence_id, "Caption/support text was not found on the cited PDF page; verify the original visual")
                asset = item.get("asset_path")
                if asset:
                    asset_path = Path(asset)
                    if not asset_path.is_absolute():
                        asset_path = base / asset_path
                    if not asset_path.is_file():
                        issue(errors, number, evidence_id, f"Evidence asset does not exist: {asset}")
                else:
                    issue(warnings, number, evidence_id, "No extracted asset_path; confirm that the cited visual is actually used or referenced")
                issue(warnings, number, evidence_id, "Visual evidence requires manual comparison with the source figure/table")
            elif support_kind in {"data", "metadata"}:
                if not item.get("locator") and not quote:
                    issue(errors, number, evidence_id, "data/metadata evidence requires a locator or verbatim_support")
                if quote and normalize(quote) not in normalize(page_text):
                    issue(errors, number, evidence_id, "data/metadata verbatim_support is not on the cited page")
            else:
                issue(errors, number, evidence_id, f"Unknown or disallowed support_kind: {support_kind}")
            for check in checks:
                if isinstance(check, str):
                    value, source_excerpt = check, ""
                else:
                    value = str(check.get("value", ""))
                    source_excerpt = str(check.get("source_text", ""))
                if not value:
                    issue(errors, number, evidence_id, "Empty numeric check")
                    continue
                haystack = source_excerpt or page_text
                if normalize(value) not in normalize(haystack):
                    issue(errors, number, evidence_id, f"Numeric/unit string not found in cited source: {value}")
                if source_excerpt and normalize(source_excerpt) not in normalize(page_text):
                    issue(errors, number, evidence_id, "numeric_checks.source_text is not on the cited page")
    if manifest is not None:
        deck_numbers = [int(slide["slide"]) for slide in manifest.get("slides", [])]
        missing = sorted(set(deck_numbers) - set(covered_slides))
        extra = sorted(set(covered_slides) - set(deck_numbers))
        for number in missing:
            if not any(int(slide["slide"]) == number and slide.get("no_source_reason") for slide in evidence.get("slides", [])):
                issue(errors, number, "", "Deck slide lacks evidence coverage")
        for number in extra:
            issue(errors, number, "", "Evidence map contains a slide absent from the deck manifest")
    result = {
        "case_id": evidence.get("case_id", "UNKNOWN"),
        "checked_at": now_utc(),
        "evidence_map": str(evidence_path),
        "evidence_map_sha256": sha256_file(evidence_path),
        "deck_sha256": (manifest or {}).get("deck_sha256"),
        "manifest_sha256": sha256_file(args.manifest) if args.manifest else None,
        "source_sha256": {source_id: document.get("source_sha256") for source_id, document in sources.items()},
        "slide_count_in_map": len(evidence.get("slides", [])),
        "slides_with_evidence": sorted(set(covered_slides)),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "status": "failed" if errors else ("pass_with_warnings" if warnings else "pass"),
        "scope": "Checks IDs, claim/deck binding, numeric coverage and literal support; scientific and visual accuracy still require source review.",
    }
    write_json(args.output, result)


def find_output_contract(case: dict[str, Any]) -> Any:
    for container in (case, case.get("task", {}), case.get("metadata", {})):
        if isinstance(container, dict) and "output_contract" in container:
            contract = container["output_contract"]
            if isinstance(contract, str):
                try:
                    return json.loads(contract)
                except json.JSONDecodeError:
                    return contract
            return contract
    return None


def contract_fields(contract: Any) -> dict[str, Any]:
    if isinstance(contract, list):
        fields = {}
        for item in contract:
            if isinstance(item, str):
                fields[item] = {}
            elif isinstance(item, dict):
                name = item.get("name") or item.get("field") or item.get("key")
                if name:
                    fields[str(name)] = item
        return fields
    if not isinstance(contract, dict):
        return {}
    if isinstance(contract.get("properties"), dict):
        return dict(contract["properties"])
    if isinstance(contract.get("fields"), dict):
        return dict(contract["fields"])
    if isinstance(contract.get("fields"), list):
        return contract_fields(contract["fields"])
    if isinstance(contract.get("required"), list) and all(isinstance(item, str) for item in contract["required"]):
        return {str(name): {} for name in contract["required"]}
    metadata_keys = {"description", "title", "version", "additionalProperties"}
    return {str(key): value for key, value in contract.items() if key not in metadata_keys}


def matches_type(value: Any, expected: Any) -> bool:
    if isinstance(expected, list):
        return any(matches_type(value, item) for item in expected)
    mapping = {
        "string": str,
        "object": dict,
        "array": list,
        "number": (int, float),
        "integer": int,
        "boolean": bool,
    }
    python_type = mapping.get(str(expected))
    if python_type is None:
        return True
    if expected in {"number", "integer"} and isinstance(value, bool):
        return False
    return isinstance(value, python_type)


def validate_result(args: argparse.Namespace) -> None:
    case = read_json(args.case)
    result = read_json(args.result)
    output_dir = Path(args.output_dir).resolve()
    errors: list[str] = []
    warnings: list[str] = []
    actual_case_id = case.get("case_id", case.get("id"))
    if actual_case_id is None:
        errors.append("case.json has no discoverable case_id or id")
    elif str(result.get("case_id")) != str(actual_case_id):
        errors.append(f"result case_id {result.get('case_id')!r} does not match case {actual_case_id!r}")
    contract = find_output_contract(case)
    fields = contract_fields(contract)
    if contract is None:
        warnings.append("No original output_contract found; only case_id and declared artifacts were checked")
    elif not fields:
        errors.append("Original output_contract was found but its fields could not be interpreted")
    for name, spec in fields.items():
        if name not in result:
            errors.append(f"Missing original output_contract field: {name}")
            continue
        expected_type = spec.get("type") if isinstance(spec, dict) else spec
        if expected_type and not matches_type(result[name], expected_type):
            errors.append(f"Field {name} does not match declared type {expected_type}")
    missing_artifacts = []

    def check_artifact(value: Any, path: str) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                check_artifact(child, f"{path}.{key}")
        elif isinstance(value, list):
            for index, child in enumerate(value):
                check_artifact(child, f"{path}[{index}]")
        elif isinstance(value, str) and value and not re.match(r"^https?://", value):
            artifact = Path(value)
            if not artifact.is_absolute():
                artifact = output_dir / artifact
            if not artifact.exists():
                missing_artifacts.append({"field": path, "path": value})

    if "artifacts" in result:
        check_artifact(result["artifacts"], "artifacts")
    else:
        errors.append("result.json has no artifacts object required by the runtime fallback/contract checks")
    errors.extend(f"Declared artifact does not exist: {item['field']} -> {item['path']}" for item in missing_artifacts)
    report = {
        "checked_at": now_utc(),
        "case_id": actual_case_id,
        "result_sha256": sha256_file(args.result),
        "contract_field_count": len(fields),
        "missing_artifacts": missing_artifacts,
        "errors": errors,
        "warnings": warnings,
        "error_count": len(errors),
        "status": "failed" if errors else ("pass_with_warnings" if warnings else "pass"),
    }
    write_json(args.output, report)
    print(json.dumps({"output": str(Path(args.output).resolve()), "status": report["status"]}, ensure_ascii=False))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    command = subparsers.add_parser("extract-pdf", help="Extract page-indexed text with pdftotext")
    command.add_argument("--pdf", required=True)
    command.add_argument("--source-id")
    command.add_argument("--min-page-chars", default=20)
    command.add_argument("--output", required=True)
    command.set_defaults(func=extract_pdf)

    command = subparsers.add_parser("init", help="Initialize an evidence map from a storyboard")
    command.add_argument("--storyboard", required=True)
    command.add_argument("--output", required=True)
    command.set_defaults(func=initialize_map)

    command = subparsers.add_parser("validate", help="Validate IDs, claims, locators, quotations and numeric/unit strings")
    command.add_argument("--evidence", required=True)
    command.add_argument("--sources", nargs="+", required=True)
    command.add_argument("--manifest")
    command.add_argument("--output", required=True)
    command.set_defaults(func=validate_map)

    command = subparsers.add_parser("validate-result", help="Check case_id, original output_contract fields/types and artifacts")
    command.add_argument("--case", required=True)
    command.add_argument("--result", required=True)
    command.add_argument("--output-dir", required=True)
    command.add_argument("--output", required=True)
    command.set_defaults(func=validate_result)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
