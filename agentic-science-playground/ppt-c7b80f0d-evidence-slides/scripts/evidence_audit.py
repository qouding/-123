#!/usr/bin/env python3
"""Audit slide quotes and visible numeric tokens against page-indexed sources."""
from __future__ import annotations

import argparse
import ast
import json
import math
import operator
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any

from pptx import Presentation
from pptx.enum.shapes import PP_PLACEHOLDER

from deck_tools import dump_json, load_json

NUMBER_RE = re.compile(r"(?<![\w.])[-+−–]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][-+]?\d+)?\s*%?")
NUMBER_UNIT_RE = re.compile(r"(?<![\w.])[-+−–]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][-+]?\d+)?\s*(?:%|(?:[A-Za-zμ°][A-Za-z0-9μ°/·^+\-−–]*))")
EXCLUDED_PLACEHOLDERS = {PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.SLIDE_NUMBER, PP_PLACEHOLDER.DATE}
OPERATORS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow, ast.USub: operator.neg, ast.UAdd: operator.pos}


def normalized(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value or ""))
    return re.sub(r"\s+", " ", text.replace("−", "-").replace("–", "-").replace("—", "-")).strip()


def compact(value: Any) -> str:
    return re.sub(r"\s+", "", normalized(value))


def normalized_quote(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).replace("\u00ad", "")
    text = re.sub(r"(?<=\w)[-‐‑]\s*\n\s*(?=\w)", "", text)
    text = text.replace("−", "-").replace("–", "-").replace("—", "-").replace("‐", "-").replace("‑", "-")
    text = re.sub(r"\s+[·•]\s+", " - ", text)
    return re.sub(r"\s+", " ", text).strip()


def compact_quote(value: Any) -> str:
    return re.sub(r"\s+", "", normalized_quote(value))


def numeric_tokens(value: Any) -> list[str]:
    tokens = []
    for match in NUMBER_RE.finditer(normalized(value)):
        token = re.sub(r"\s+", "", match.group(0)).replace(",", "")
        if token not in {"+", "-"}:
            tokens.append(token)
    return tokens


def number_unit_tokens(value: Any) -> list[str]:
    return [compact(match.group(0)) for match in NUMBER_UNIT_RE.finditer(normalized(value))]


def evaluate_expression(expression: str, inputs: dict[str, Any]) -> float:
    def evaluate(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return evaluate(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.Name) and node.id in inputs:
            return float(inputs[node.id])
        if isinstance(node, ast.UnaryOp) and type(node.op) in OPERATORS:
            return OPERATORS[type(node.op)](evaluate(node.operand))
        if isinstance(node, ast.BinOp) and type(node.op) in OPERATORS:
            return OPERATORS[type(node.op)](evaluate(node.left), evaluate(node.right))
        raise ValueError("Derivation expression permits only numbers, named inputs, parentheses, and + - * / ^")
    tree = ast.parse(expression.replace("^", "**"), mode="eval")
    return float(evaluate(tree))


def page_text(index: dict[str, Any], page_number: int, index_path: Path) -> tuple[str | None, str | None]:
    pages = index.get("pages", [])
    if not 1 <= page_number <= len(pages):
        return None, f"PDF page {page_number} outside 1..{len(pages)}"
    record = pages[page_number - 1]
    if "text" in record:
        return str(record["text"]), None
    relative = record.get("text_file")
    if not relative:
        return None, f"Page {page_number} has no text or text_file"
    path = index_path.parent / relative
    if not path.is_file():
        return None, f"Page text file missing: {path}"
    return path.read_text(encoding="utf-8", errors="replace"), None


def visible_slide_text(slide: Any) -> str:
    chunks = []
    for shape in slide.shapes:
        if shape.name.startswith("EG_EvidenceSource"):
            continue
        if shape.is_placeholder and shape.placeholder_format.type in EXCLUDED_PLACEHOLDERS:
            continue
        if getattr(shape, "has_text_frame", False):
            chunks.append(shape.text)
        elif getattr(shape, "has_table", False):
            chunks.extend(cell.text for row in shape.table.rows for cell in row.cells)
    return "\n".join(chunks)


def parse_indexes(values: list[str]) -> dict[str, tuple[Path, dict[str, Any]]]:
    indexes = {}
    for value in values:
        if "=" in value:
            source_id, raw_path = value.split("=", 1)
        else:
            raw_path = value
            source_id = ""
        path = Path(raw_path).resolve()
        index = load_json(path)
        key = source_id or str(index.get("source_id") or Path(str(index.get("source_pdf", path.stem))).stem)
        if key in indexes:
            raise ValueError(f"Duplicate source index: {key}")
        indexes[key] = (path, index)
    return indexes


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", required=True)
    parser.add_argument("--index", action="append", required=True, help="source_id=/path/source_index.json, or infer source_id")
    parser.add_argument("--deck", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    evidence = load_json(args.evidence)
    indexes = parse_indexes(args.index)
    prs = Presentation(args.deck)
    report: dict[str, Any] = {
        "status": "passed",
        "deck": str(Path(args.deck).resolve()),
        "slides": [],
        "errors": [],
        "warnings": [],
        "limitations": [
            "Quote/number matching establishes traceability, not scientific interpretation, causality, or completeness.",
            "A value found on a cited page still requires contextual verification of comparator, condition, and unit.",
            "Image-only numbers and OCR require rendered-source inspection; absent extracted text is not proof of absence.",
        ],
    }
    seen_ids: set[str] = set()
    for slide_record in evidence.get("slides", []):
        number = int(slide_record["slide_number"])
        slide_result: dict[str, Any] = {"slide_number": number, "slide_id": slide_record.get("slide_id"), "evidence": [], "visible_numeric_tokens": [], "unsupported_visible_numbers": [], "unsupported_visible_number_units": []}
        if not 1 <= number <= len(prs.slides):
            slide_result["error"] = "Mapped slide outside PPTX"
            report["errors"].append(f"Slide {number}: outside PPTX")
            report["slides"].append(slide_result)
            continue
        visible = visible_slide_text(prs.slides[number - 1])
        visible_numbers = set(numeric_tokens(visible))
        visible_units = set(number_unit_tokens(visible))
        exclusions = {normalized(item) for item in slide_record.get("numeric_exclusions", [])}
        visible_numbers -= exclusions
        allowed_numbers: set[str] = set()
        allowed_units: set[str] = set()
        derived_results: list[float] = []
        for item in slide_record.get("evidence", []):
            evidence_id = str(item.get("evidence_id", ""))
            entry: dict[str, Any] = {"evidence_id": evidence_id, "source_id": item.get("source_id"), "page": item.get("page"), "problems": [], "warnings": []}
            if evidence_id in seen_ids:
                entry["problems"].append("Duplicate evidence_id")
            seen_ids.add(evidence_id)
            source_id = str(item.get("source_id", ""))
            if source_id not in indexes:
                entry["problems"].append("Source ID has no supplied page index")
                slide_result["evidence"].append(entry)
                continue
            index_path, index = indexes[source_id]
            try:
                page_number = int(item.get("page"))
            except (TypeError, ValueError):
                entry["problems"].append("Invalid 1-based PDF page")
                slide_result["evidence"].append(entry)
                continue
            text, error = page_text(index, page_number, index_path)
            if error:
                entry["problems"].append(error)
                slide_result["evidence"].append(entry)
                continue
            assert text is not None
            page_numbers = set(numeric_tokens(text))
            page_units = set(number_unit_tokens(text))
            allowed_numbers.update(page_numbers)
            allowed_units.update(page_units)
            entry["page_numeric_token_count"] = len(page_numbers)
            quote = item.get("quote")
            if quote:
                found = normalized_quote(quote) in normalized_quote(text) or compact_quote(quote) in compact_quote(text)
                entry["quote_found_on_cited_page"] = found
                if not found:
                    entry["problems"].append("Quote not found on cited page; check page, extraction, or quotation fidelity")
            elif item.get("kind") in {"prose", "limitation", "conclusion"}:
                entry["warnings"].append("Prose/conclusion evidence has no exact quote for mechanical verification")
            derivation = item.get("derivation")
            if derivation:
                try:
                    inputs = derivation.get("inputs", {})
                    for token in numeric_tokens(json.dumps(inputs, ensure_ascii=False)):
                        if token not in page_numbers:
                            entry["problems"].append(f"Derivation input {token} not found on cited page")
                    value = evaluate_expression(str(derivation["expression"]), inputs)
                    derived_results.append(value)
                    entry["derived_value"] = value
                    if "result" in derivation and not math.isclose(value, float(derivation["result"]), rel_tol=1e-9, abs_tol=1e-12):
                        entry["problems"].append("Derivation expression does not match recorded result")
                    if not derivation.get("units") or "rounding" not in derivation:
                        entry["warnings"].append("Derivation should record units and rounding")
                except (KeyError, ValueError, TypeError, ZeroDivisionError, SyntaxError) as derivation_error:
                    entry["problems"].append(f"Invalid derivation: {derivation_error}")
            entry["status"] = "failed" if entry["problems"] else "traceable"
            slide_result["evidence"].append(entry)
            report["errors"].extend(f"Slide {number}, {evidence_id}: {problem}" for problem in entry["problems"])
            report["warnings"].extend(f"Slide {number}, {evidence_id}: {warning}" for warning in entry["warnings"])
        unsupported = sorted(visible_numbers - allowed_numbers)
        still_unsupported = []
        for token in unsupported:
            try:
                value = float(token.rstrip("%"))
                if any(math.isclose(value, result, rel_tol=1e-9, abs_tol=1e-12) or math.isclose(value, result * 100, rel_tol=1e-9, abs_tol=1e-12) for result in derived_results):
                    continue
            except ValueError:
                pass
            still_unsupported.append(token)
        unsupported_units = []
        for token in sorted(visible_units - allowed_units):
            token_numbers = numeric_tokens(token)
            derived_match = False
            for token_number in token_numbers:
                try:
                    value = float(token_number.rstrip("%"))
                    derived_match = any(math.isclose(value, result, rel_tol=1e-9, abs_tol=1e-12) or math.isclose(value, result * 100, rel_tol=1e-9, abs_tol=1e-12) for result in derived_results)
                except ValueError:
                    pass
            if not derived_match:
                unsupported_units.append(token)
        slide_result["visible_numeric_tokens"] = sorted(visible_numbers)
        slide_result["allowed_source_numeric_tokens"] = sorted(allowed_numbers)
        slide_result["unsupported_visible_numbers"] = still_unsupported
        slide_result["unsupported_visible_number_units"] = unsupported_units
        if still_unsupported:
            report["errors"].append(f"Slide {number}: visible numbers not found in cited pages or validated derivations: {still_unsupported}")
        if unsupported_units:
            report["errors"].append(f"Slide {number}: number/unit combinations requiring correction or explicit derivation: {unsupported_units}")
        report["slides"].append(slide_result)
    mapped_numbers = [int(item["slide_number"]) for item in evidence.get("slides", [])]
    if not mapped_numbers:
        report["errors"].append("Evidence map contains no slides")
    missing = sorted(set(range(1, len(prs.slides) + 1)) - set(mapped_numbers))
    duplicates = sorted({number for number in mapped_numbers if mapped_numbers.count(number) > 1})
    if missing:
        report["errors"].append(f"Final PPTX slides missing evidence records: {missing}")
    if duplicates:
        report["errors"].append(f"Duplicate slide evidence records: {duplicates}")
    report["summary"] = {"mapped_slides": len(report["slides"]), "errors": len(report["errors"]), "warnings": len(report["warnings"])}
    report["status"] = "failed" if report["errors"] else "passed"
    report["summary"] = {"mapped_slides": len(report["slides"]), "errors": len(report["errors"]), "warnings": len(report["warnings"])}
    dump_json(args.out, report)
    print(json.dumps({"status": report["status"], **report["summary"], "out": str(Path(args.out).resolve())}, ensure_ascii=False))
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(2)
