#!/usr/bin/env python3
"""Verify evidence quotes and numeric tokens against page-indexed source text."""

import argparse
import hashlib
import json
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

NUMBER = re.compile(r"(?<![\w.])[-+−–]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][-+]?\d+)?\s*%?")


def normalized(value):
    value = unicodedata.normalize("NFKC", str(value or ""))
    value = value.replace("−", "-").replace("–", "-").replace("—", "-")
    return re.sub(r"\s+", " ", value).strip()


def compact(value):
    return re.sub(r"\s+", "", normalized(value))


def numbers(value):
    found = []
    for match in NUMBER.finditer(normalized(value)):
        token = re.sub(r"\s+", "", match.group(0)).replace(",", "").replace("−", "-").replace("–", "-")
        if token not in {"+", "-"}:
            found.append(token)
    return found


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def visible_shape_text(shape):
    if getattr(shape, "has_text_frame", False):
        return shape.text_frame.text
    if getattr(shape, "has_table", False):
        return "\n".join(cell.text for row in shape.table.rows for cell in row.cells)
    if hasattr(shape, "shapes"):
        return "\n".join(visible_shape_text(child) for child in shape.shapes)
    return ""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", required=True)
    parser.add_argument("--index", action="append", required=True)
    parser.add_argument("--plan")
    parser.add_argument("--deck", help="Optional PPTX; audit visible numeric tokens against each slide's evidence pages")
    parser.add_argument("--review", help="Optional JSON dispositions for false-positive structural numbers; unsupported science still fails")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    if args.deck and not args.plan:
        parser.error("--deck requires --plan for slide/evidence links and exclusions")
    evidence = load(args.evidence)
    claims = evidence.get("claims", evidence.get("items", [])) if isinstance(evidence, dict) else evidence
    indexes = [load(path) for path in args.index]
    evidence_path = Path(args.evidence).expanduser().resolve()
    report = {
        "status": "failed",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "evidence": str(evidence_path),
        "plan": str(Path(args.plan).expanduser().resolve()) if args.plan else None,
        "plan_sha256": sha256(args.plan) if args.plan else None,
        "deck": str(Path(args.deck).expanduser().resolve()) if args.deck else None,
        "deck_sha256": sha256(args.deck) if args.deck else None,
        "claim_count": len(claims),
        "claims": [],
        "slide_coverage": [],
        "limitations": [
            "Quote and number matching checks traceability, not scientific interpretation or causal validity.",
            "A number found on the same page still requires human verification of its context and units.",
        ],
    }
    claim_pages = {}
    seen_claim_ids = set()
    for claim in claims:
        claim_id = claim.get("id")
        item = {
            "id": claim.get("id"),
            "slide": claim.get("slide"),
            "status": "failed",
            "problems": [],
            "unsupported_numbers": [],
        }
        if not normalized(claim_id):
            item["problems"].append("MISSING_EVIDENCE_ID")
        elif claim_id in seen_claim_ids:
            item["problems"].append("DUPLICATE_EVIDENCE_ID")
        else:
            seen_claim_ids.add(claim_id)
        kind = str(claim.get("kind", "")).casefold()
        if (kind in {"figure", "table", "visual", "original_figure"} or claim.get("transform") == "original_figure") and not normalized(claim.get("locator")):
            item["problems"].append("MISSING_VISUAL_LOCATOR")
        asset = claim.get("asset_path")
        if asset:
            asset_path = Path(asset).expanduser()
            if not asset_path.is_absolute():
                asset_path = evidence_path.parent / asset_path
            if not asset_path.is_file():
                item["problems"].append("EVIDENCE_ASSET_NOT_FOUND")
            else:
                item["asset_sha256"] = sha256(asset_path)
        source_ref = claim.get("source_file", claim.get("source_id", ""))
        page_number = claim.get("pdf_page", claim.get("page"))
        quote = claim.get("quote", "")
        if not source_ref:
            item["problems"].append("MISSING_SOURCE")
        if not isinstance(page_number, int) or page_number < 1:
            item["problems"].append("MISSING_OR_INVALID_PDF_PAGE")
        if not normalized(quote):
            item["problems"].append("MISSING_QUOTE")
        candidates = []
        for index in indexes:
            names = {index.get("source_file"), index.get("source_name"), index.get("sha256")}
            names.update({Path(str(index.get("source_file", ""))).stem, Path(str(index.get("source_file", ""))).name})
            if source_ref in names:
                candidates.append(index)
        if not candidates:
            item["problems"].append("SOURCE_NOT_INDEXED")
        elif len(candidates) > 1:
            item["problems"].append("AMBIGUOUS_SOURCE")
        else:
            index = candidates[0]
            item["source_sha256"] = index.get("sha256")
            pages = index.get("pages", [])
            if isinstance(page_number, int) and 1 <= page_number <= len(pages):
                page_text = pages[page_number - 1].get("text", "")
                quote_found = normalized(quote) in normalized(page_text) or compact(quote) in compact(page_text)
                item["quote_found"] = quote_found
                if not quote_found:
                    item["problems"].append("QUOTE_NOT_FOUND_ON_PAGE")
                page_numbers = set(numbers(page_text))
                claim_pages[claim.get("id")] = set(page_numbers)
                for token in numbers(claim.get("claim", claim.get("text", ""))):
                    if token not in page_numbers:
                        item["unsupported_numbers"].append(token)
                derivation = claim.get("derivation")
                if item["unsupported_numbers"] and claim.get("transform") == "derived" and isinstance(derivation, dict):
                    inputs_text = json.dumps(derivation.get("inputs", {}), ensure_ascii=False)
                    missing_inputs = [token for token in numbers(inputs_text) if token not in page_numbers]
                    item["derived_numbers_requiring_recalculation"] = item.pop("unsupported_numbers")
                    item["derivation_input_numbers_found"] = not missing_inputs
                    if missing_inputs:
                        item["problems"].append("DERIVATION_INPUT_NUMBER_NOT_FOUND_ON_PAGE")
                        item["missing_derivation_inputs"] = missing_inputs
                elif item["unsupported_numbers"]:
                    item["problems"].append("NUMBER_NOT_FOUND_ON_PAGE")
            else:
                item["problems"].append("PDF_PAGE_OUT_OF_RANGE")
        if claim.get("transform") == "derived":
            derivation = claim.get("derivation")
            if not isinstance(derivation, dict):
                item["problems"].append("DERIVATION_MISSING")
            elif not derivation.get("expression") or not derivation.get("inputs") or "rounding" not in derivation:
                item["problems"].append("DERIVATION_FIELDS_INCOMPLETE")
        if not item["problems"]:
            item["status"] = "traceable"
        report["claims"].append(item)

    if args.plan:
        plan = load(args.plan)
        linked = {c.get("slide") for c in claims}
        for position, slide in enumerate(plan.get("slides", []), 1):
            number = slide.get("slide", position)
            required = slide.get("evidence_required", True)
            ids = slide.get("evidence_ids", [])
            coverage = {"slide": number, "required": required, "evidence_ids": ids, "status": "passed"}
            if required and not ids and number not in linked:
                coverage["status"] = "missing_evidence"
            known_ids = {c.get("id") for c in claims}
            unknown = [value for value in ids if value not in known_ids]
            if unknown:
                coverage["status"] = "unknown_evidence_ids"
                coverage["unknown_ids"] = unknown
            mismatched = [
                value for value in ids
                if value in known_ids and next(c for c in claims if c.get("id") == value).get("slide") != number
            ]
            if mismatched:
                coverage["status"] = "evidence_slide_mismatch"
                coverage["mismatched_ids"] = mismatched
            report["slide_coverage"].append(coverage)

    if args.deck:
        from pptx import Presentation
        from pptx.enum.shapes import PP_PLACEHOLDER

        prs = Presentation(str(Path(args.deck).expanduser().resolve()))
        review_spec = load(args.review) if args.review else {}
        review_map = {}
        for review in review_spec.get("reviews", []):
            if review.get("classification") == "non_scientific" and normalized(review.get("reason")):
                review_map[(review.get("slide"), str(review.get("number")))] = review["reason"]
        coverage_by_slide = {item["slide"]: item for item in report["slide_coverage"]}
        excluded_types = {PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.SLIDE_NUMBER, PP_PLACEHOLDER.DATE}
        for position, slide_spec in enumerate(plan.get("slides", []), 1):
            number = slide_spec.get("slide", position)
            coverage = coverage_by_slide.get(number)
            if coverage is None or not slide_spec.get("evidence_required", True) or position > len(prs.slides):
                continue
            ids = slide_spec.get("evidence_ids", []) or [c.get("id") for c in claims if c.get("slide") == number]
            allowed = set()
            for evidence_id in ids:
                allowed.update(claim_pages.get(evidence_id, set()))
                linked = next((c for c in claims if c.get("id") == evidence_id), {})
                if linked.get("transform") == "derived":
                    allowed.update(numbers(linked.get("claim", linked.get("text", ""))))
            allowed.update(str(value) for value in slide_spec.get("numeric_exclusions", []))
            visible_numbers = set()
            for shape in prs.slides[position - 1].shapes:
                if shape.is_placeholder and shape.placeholder_format.type in excluded_types:
                    continue
                visible_numbers.update(numbers(visible_shape_text(shape)))
            unsupported = sorted(visible_numbers - allowed)
            reviewed = [
                {"number": token, "classification": "non_scientific", "reason": review_map[(number, token)]}
                for token in unsupported if (number, token) in review_map
            ]
            unresolved = [token for token in unsupported if (number, token) not in review_map]
            coverage["visible_numbers_checked"] = sorted(visible_numbers)
            coverage["unsupported_visible_numbers"] = unresolved
            coverage["reviewed_structural_numbers"] = reviewed
            if unresolved:
                coverage["status"] = "untraceable_visible_numbers"

    failed_claims = sum(c["status"] != "traceable" for c in report["claims"])
    failed_slides = sum(c["status"] != "passed" for c in report["slide_coverage"])
    report["failed_claims"] = failed_claims
    report["failed_slide_links"] = failed_slides
    report["reviewed_structural_numbers"] = sum(len(c.get("reviewed_structural_numbers", [])) for c in report["slide_coverage"])
    report["status"] = "passed" if claims and not failed_claims and not failed_slides else "failed"
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"out": str(out), "status": report["status"], "failed_claims": failed_claims, "failed_slide_links": failed_slides}, ensure_ascii=False))
    raise SystemExit(0 if report["status"] == "passed" else 1)


if __name__ == "__main__":
    main()
