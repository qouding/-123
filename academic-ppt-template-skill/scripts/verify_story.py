#!/usr/bin/env python3
"""Validate research-story coverage and notes beats against the actual PPTX.

This checker validates structure, references and timing. Source quotations,
scientific entailment and visual quality remain separate Agent-reviewed gates.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from story_model import CORE_ROLES, beat_schema_errors, effective_slide_duration, finite_positive, slide_key


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_object(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise TypeError(f"Expected a JSON object: {path}")
    return value


def dump_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name("." + path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)


def normalized(text: str) -> str:
    return "".join(unicodedata.normalize("NFKC", text).casefold().split())


def is_synthetic_fixture(case: dict[str, Any]) -> bool:
    return case.get("synthetic_only") is True and isinstance(case.get("synthetic_label"), str) and bool(case.get("synthetic_label", "").strip())


def actual_notes(slide: Any) -> str:
    try:
        frame = slide.notes_slide.notes_text_frame
        return frame.text if frame is not None else ""
    except Exception:
        return ""


def string_array(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) and bool(item.strip()) for item in value)


class StoryValidator:
    def __init__(self, spec: dict[str, Any], evidence: dict[str, Any], case: dict[str, Any], deck: Any):
        self.spec = spec
        self.evidence = evidence
        self.case = case
        self.deck = deck
        self.fixture = is_synthetic_fixture(case)
        self.errors: list[dict[str, Any]] = []
        self.warnings: list[dict[str, Any]] = []
        self.role_records: list[dict[str, Any]] = []
        self.visual_bindings: list[dict[str, Any]] = []
        self.beat_count = 0
        self.planned_duration = 0.0

    def error(self, code: str, message: str, **context: Any) -> None:
        self.errors.append({"code": code, "message": message, **context})

    def warning(self, code: str, message: str, **context: Any) -> None:
        self.warnings.append({"code": code, "message": message, **context})

    def result(self, story_checked: bool) -> dict[str, Any]:
        status = "fail" if self.errors else "pass"
        return {
            "schema_version": "1.0",
            "created_utc": utc_now(),
            "status": status,
            "case_id": self.case.get("case_id", self.case.get("id")),
            "spec_case_id": self.spec.get("case_id"),
            "spec_sha256": self._spec_hash,
            "evidence_sha256": self._evidence_hash,
            "pptx_sha256": self._pptx_hash,
            "case_sha256": self._case_hash,
            "synthetic_fixture_only": self.fixture,
            "case_kind": getattr(self, "_case_kind", "research"),
            "research_story_checked": story_checked,
            "required_roles": self._required_roles,
            "role_coverage": self.role_records,
            "speaker_beats": {"count": self.beat_count, "planned_duration_sec": round(self.planned_duration, 6)},
            "visual_bindings": self.visual_bindings,
            "errors": self.errors,
            "warnings": self.warnings,
            "success_gate": {
                "accepted": not self.errors,
                "scope": "Story roles, explicit result dependencies, local evidence/visual references, beat timing and actual notes presence only",
            },
            "not_established": [
                "Scientific entailment and comparison direction require evidence_verification.json and Agent source reading.",
                "Visual quality requires current PDF/PNG inspection; story validation does not inspect slide images.",
                "Planned beat durations are not measured speaking time.",
            ],
        }

    def validate(self) -> dict[str, Any]:
        story = self.spec.get("story")
        if story is None:
            if self.fixture:
                self._required_roles = []
                self.warnings.append({"code": "mechanical_fixture_without_story", "message": "No research-story claim is made for this explicitly synthetic mechanical fixture"})
                return self.result(story_checked=False)
            self._required_roles = list(CORE_ROLES)
            self.error("story_required", "Academic cases require a case-specific story object; a generic slide outline is not a substitute")
            return self.result(story_checked=False)
        if not isinstance(story, dict):
            self._required_roles = list(CORE_ROLES)
            self.error("story_type", "story must be an object")
            return self.result(story_checked=False)
        if self.evidence.get("story") != story:
            self.error("stale_story_binding", "The evidence map does not contain the exact story object from the current specification")
        self._required_roles = story.get("required_roles", list(CORE_ROLES))
        if not string_array(self._required_roles) or len(self._required_roles) != len(set(self._required_roles)):
            self.error("required_roles_type", "story.required_roles must contain unique non-empty role names")
            self._required_roles = []
        # A template/formatting case whose own case description does not present a research study
        # may declare case_kind="non_research". The declaration must quote that description, so the
        # exception cannot exempt a paper-based case; every role that is still declared is fully validated.
        self._case_kind = story.get("case_kind", "research")
        if self._case_kind not in {"research", "non_research"}:
            self.error("story_case_kind", "story.case_kind must be 'research' or 'non_research'")
            self._case_kind = "research"
        if not self.fixture and self._case_kind == "non_research":
            justification = story.get("justification")
            quote = normalized(str(justification.get("quote", ""))) if isinstance(justification, dict) else ""
            case_text = normalized(json.dumps(self.case, ensure_ascii=False))
            if not quote or quote not in case_text:
                self.error("non_research_justification_unsourced", "A non_research story must quote the current case description that shows the task is not a research-paper narrative", quote=quote[:160])
            omitted = sorted(set(CORE_ROLES) - set(self._required_roles))
            if omitted:
                self.warnings.append({"code": "non_research_story_scope", "message": "Case declared non_research with a sourced justification; these research roles are not assigned", "omitted_roles": omitted})
        elif not self.fixture:
            missing_core = sorted(set(CORE_ROLES) - set(self._required_roles))
            if missing_core:
                self.error("core_story_roles_missing", "Academic cases must assign question, method, result, limitation and conclusion roles; roles may share slides when appropriate", missing_roles=missing_core)
        if not self._required_roles and not self.fixture:
            self.error("required_roles_empty", "At least the case-required research roles must be declared")
        if not isinstance(story.get("research_question"), str) or not story.get("research_question", "").strip():
            self.error("research_question_required", "story.research_question must state the case-specific question or explicit scope")

        raw_pages = self.spec.get("slides") if isinstance(self.spec.get("slides"), list) else []
        spec_pages: dict[str, dict[str, Any]] = {}
        for position, page in enumerate(raw_pages, start=1):
            if not isinstance(page, dict):
                self.error("spec_slide_type", "Specification slide must be an object", position=position)
                continue
            key = slide_key(page, position)
            if not key or key in spec_pages:
                self.error("slide_id_invalid", "Slide ids must be non-empty and unique", slide_id=key, position=position)
                continue
            spec_pages[key] = page
        evidence_pages = self.evidence.get("slides") if isinstance(self.evidence.get("slides"), list) else []
        evidence_by_id: dict[str, dict[str, Any]] = {}
        for position, page in enumerate(evidence_pages, start=1):
            if not isinstance(page, dict):
                self.error("evidence_slide_type", "Evidence slide must be an object", position=position)
                continue
            key = page.get("id")
            if not isinstance(key, str) or not key.strip():
                self.error("evidence_slide_id_missing", "Built evidence needs the stable slide id from the specification", position=position)
                continue
            if key in evidence_by_id:
                self.error("evidence_slide_id_duplicate", "Evidence repeats a slide id", slide_id=key)
            evidence_by_id[key] = page
        if len(self.deck.slides) != len(raw_pages) or len(evidence_pages) != len(raw_pages):
            self.error("story_slide_count_mismatch", "Story, evidence and actual PPTX must cover the same slide sequence", spec=len(raw_pages), evidence=len(evidence_pages), pptx=len(self.deck.slides))

        coverage = story.get("coverage")
        if not isinstance(coverage, list):
            self.error("story_coverage_type", "story.coverage must be an array")
            coverage = []
        coverage_by_role: dict[str, dict[str, Any]] = {}
        role_slide_ids: dict[str, set[str]] = {}
        role_claims: dict[str, set[str]] = {}
        for index, record in enumerate(coverage):
            if not isinstance(record, dict):
                self.error("coverage_record_type", "Coverage entry must be an object", coverage_index=index)
                continue
            role = record.get("role")
            if not isinstance(role, str) or not role.strip():
                self.error("coverage_role_required", "Coverage role must be a non-empty string", coverage_index=index)
                continue
            role = role.strip()
            if role in coverage_by_role:
                self.error("coverage_role_duplicate", "Each role needs one consolidated coverage entry", role=role)
                continue
            coverage_by_role[role] = record
            slide_ids = record.get("slide_ids")
            if not string_array(slide_ids) or not slide_ids or len(slide_ids) != len(set(slide_ids)):
                self.error("coverage_slides_invalid", "Coverage slide_ids must be a non-empty array of unique slide ids", role=role)
                slide_ids = []
            missing = sorted(set(slide_ids) - set(spec_pages))
            if missing:
                self.error("coverage_slide_dangling", "Coverage references unknown slides", role=role, slide_ids=missing)
            claims = record.get("claim_ids", [])
            if not string_array(claims) or len(claims) != len(set(claims)):
                self.error("coverage_claims_invalid", "Coverage claim_ids must contain unique non-empty strings", role=role)
                claims = []
            local_evidence: set[str] = set()
            local_uncertainties = 0
            for key in slide_ids:
                page = spec_pages.get(key, {})
                items = page.get("evidence") if isinstance(page.get("evidence"), list) else []
                local_evidence.update(item.get("claim_id") for item in items if isinstance(item, dict) and isinstance(item.get("claim_id"), str))
                uncertainties = page.get("uncertainties") if isinstance(page.get("uncertainties"), list) else []
                local_uncertainties += sum(isinstance(item, str) and bool(item.strip()) for item in uncertainties)
            unsupported = sorted(set(claims) - local_evidence)
            if unsupported:
                self.error("coverage_claim_not_on_role_slide", "A role claim must have evidence on one of that role's slides", role=role, claim_ids=unsupported)
            if role in {"question", "method", "result", "conclusion"} and not claims:
                self.error("coverage_claims_empty", f"The {role} role must name at least one sourced claim", role=role)
            if role == "limitation" and not claims and not local_uncertainties:
                self.error("limitation_not_owned", "The limitation role needs sourced claims or an explicit non-empty uncertainty on its assigned slide", role=role)
            role_slide_ids[role] = set(slide_ids)
            role_claims[role] = set(claims)
            dependencies = record.get("depends_on_roles", [])
            if not string_array(dependencies) or len(dependencies) != len(set(dependencies)):
                self.error("coverage_dependencies_invalid", "depends_on_roles must contain unique role names", role=role)
                dependencies = []
            self.role_records.append({"role": role, "slide_ids": slide_ids, "claim_ids": claims, "depends_on_roles": dependencies})
        for role in self._required_roles:
            if role not in coverage_by_role:
                self.error("required_role_uncovered", "A required research role has no coverage entry", role=role)
        for record in self.role_records:
            for dependency in record["depends_on_roles"]:
                if dependency == record["role"] or dependency not in coverage_by_role:
                    self.error("coverage_dependency_dangling", "A role dependency must reference another declared coverage role", role=record["role"], dependency=dependency)

        key_results = story.get("key_results")
        if not isinstance(key_results, list) or (not key_results and not self.fixture and "result" in self._required_roles):
            self.error("key_results_required", "Academic stories require at least one explicit key result reference")
            key_results = []
        parsed_key_results = self._result_references(key_results, "key_results", role_slide_ids.get("result", set()), role_claims.get("result", set()), spec_pages)
        conclusion = coverage_by_role.get("conclusion", {})
        if conclusion:
            required_dependencies = {"question", "result"} | ({"limitation"} if "limitation" in coverage_by_role else set())
            missing_dependencies = sorted(required_dependencies - set(conclusion.get("depends_on_roles", []) if isinstance(conclusion.get("depends_on_roles", []), list) else []))
            if missing_dependencies:
                self.error("conclusion_dependency_missing", "Conclusion must explicitly depend on the research question, results and declared limitations", missing_roles=missing_dependencies)
            uses_results = conclusion.get("uses_results", [])
            parsed_uses = self._result_references(uses_results, "conclusion.uses_results", role_slide_ids.get("result", set()), role_claims.get("result", set()), spec_pages)
            if not parsed_uses and not self.fixture:
                self.error("conclusion_results_empty", "Conclusion must reference at least one key result")
            missing_results = sorted(parsed_key_results - parsed_uses)
            if missing_results:
                self.error("conclusion_key_result_missing", "Conclusion does not account for every declared key result", missing_references=[list(item) for item in missing_results])

        seen_beat_ids: set[str] = set()
        for key, page in spec_pages.items():
            self._validate_page(key, page, evidence_by_id.get(key), seen_beat_ids)
        return self.result(story_checked=True)

    def _result_references(self, values: Any, field: str, result_slides: set[str], result_claims: set[str], pages: dict[str, dict[str, Any]]) -> set[tuple[str, str]]:
        if not isinstance(values, list):
            self.error("result_reference_type", f"{field} must be an array")
            return set()
        references: set[tuple[str, str]] = set()
        for index, value in enumerate(values):
            if not isinstance(value, dict) or not isinstance(value.get("slide_id"), str) or not isinstance(value.get("claim_id"), str):
                self.error("result_reference_invalid", "A result reference needs slide_id and claim_id strings", field=field, index=index)
                continue
            pair = (value["slide_id"], value["claim_id"])
            if pair in references:
                self.error("result_reference_duplicate", "A result reference is repeated", field=field, slide_id=pair[0], claim_id=pair[1])
            references.add(pair)
            local_evidence = {item.get("claim_id") for item in pages.get(pair[0], {}).get("evidence", []) if isinstance(item, dict)}
            if pair[0] not in result_slides or pair[1] not in result_claims or pair[1] not in local_evidence:
                self.error("result_reference_not_in_result_role", "Result dependencies must resolve to a sourced claim assigned to the result role", field=field, slide_id=pair[0], claim_id=pair[1])
        return references

    def _validate_page(self, key: str, page: dict[str, Any], evidence_page: dict[str, Any] | None, seen_beat_ids: set[str]) -> None:
        if evidence_page is None:
            self.error("story_evidence_page_missing", "No built evidence page matches this story slide", slide_id=key)
            return
        beats = page.get("notes_beats")
        if not isinstance(beats, list) or not beats:
            self.error("speaker_beats_missing", "Every story slide needs at least one speaker beat, including title/navigation pages", slide_id=key)
            beats = []
        for message in beat_schema_errors(page):
            self.error("speaker_beat_schema", message, slide_id=key)
        if evidence_page.get("notes_beats", []) != (page.get("notes_beats", []) or []):
            self.error("stale_notes_beats", "Evidence-map beats differ from the current specification", slide_id=key)
        duration = effective_slide_duration(page)
        if not finite_positive(duration):
            self.error("slide_duration_invalid", "A positive slide duration or valid beat-duration sum is required", slide_id=key)
        else:
            self.planned_duration += float(duration)
            evidence_duration = evidence_page.get("duration_sec")
            if not finite_positive(evidence_duration) or abs(float(evidence_duration) - float(duration)) > 0.01:
                self.error("evidence_duration_mismatch", "Built evidence does not preserve the slide's planned beat duration", slide_id=key, expected=duration, actual=evidence_duration)
        claims = {item.get("claim_id") for item in page.get("evidence", []) if isinstance(item, dict)} if isinstance(page.get("evidence"), list) else set()
        visuals: dict[str, dict[str, Any]] = {}
        for kind in ("figures", "tables", "charts"):
            values = page.get(kind, []) or []
            if not isinstance(values, list):
                continue
            for value in values:
                if isinstance(value, dict) and value.get("id") is not None:
                    visual_id = value.get("id")
                    if not isinstance(visual_id, str) or not visual_id.strip() or visual_id in visuals:
                        self.error("visual_id_invalid", "Declared visual ids must be unique non-empty strings within a slide", slide_id=key, visual_id=visual_id)
                    else:
                        visuals[visual_id] = {"kind": "figure" if kind == "figures" else kind[:-1], "declaration": value}
        actual_visuals: dict[str, dict[str, Any]] = {}
        evidence_figures = evidence_page.get("figures") if isinstance(evidence_page.get("figures"), list) else []
        for record in evidence_figures:
            if isinstance(record, dict) and isinstance(record.get("id"), str):
                actual_visuals[record["id"]] = record
        output_number = evidence_page.get("output_slide")
        actual_slide = self.deck.slides[output_number - 1] if isinstance(output_number, int) and not isinstance(output_number, bool) and 1 <= output_number <= len(self.deck.slides) else None
        if actual_slide is None:
            self.error("story_output_slide_invalid", "Evidence output_slide does not identify an actual PPTX slide", slide_id=key, output_slide=output_number)
        for visual_id, declaration in visuals.items():
            record = actual_visuals.get(visual_id)
            if record is None or record.get("kind") != declaration["kind"] or record.get("status") != "inserted":
                self.error("visual_binding_missing", "Declared visual id is not bound to an inserted evidence-map object", slide_id=key, visual_id=visual_id)
                continue
            actual_shape = next((shape for shape in actual_slide.shapes if shape.shape_id == record.get("shape_id")), None) if actual_slide is not None else None
            expected_kind = declaration["kind"]
            kind_matches = actual_shape is not None and (
                (expected_kind == "figure" and actual_shape.shape_type == MSO_SHAPE_TYPE.PICTURE)
                or (expected_kind == "table" and getattr(actual_shape, "has_table", False))
                or (expected_kind == "chart" and getattr(actual_shape, "has_chart", False))
            )
            if not kind_matches:
                self.error("visual_binding_wrong_actual_shape", "Visual id does not resolve to the declared object kind on the same actual slide", slide_id=key, visual_id=visual_id, shape_id=record.get("shape_id"))
            else:
                self.visual_bindings.append({"slide_id": key, "visual_id": visual_id, "kind": expected_kind, "shape_id": actual_shape.shape_id})
        for beat in beats:
            if not isinstance(beat, dict):
                continue
            self.beat_count += 1
            beat_id = beat.get("beat_id")
            if isinstance(beat_id, str) and beat_id.strip():
                beat_id = beat_id.strip()
                if beat_id in seen_beat_ids:
                    self.error("beat_id_global_duplicate", "Beat ids must be globally unique for traceable review", slide_id=key, beat_id=beat_id)
                seen_beat_ids.add(beat_id)
            beat_claims = beat.get("claim_ids", []) if isinstance(beat.get("claim_ids", []), list) else []
            unknown_claims = sorted({value for value in beat_claims if isinstance(value, str)} - claims)
            if unknown_claims:
                self.error("beat_claim_dangling", "Beat claim references must resolve to evidence on the same slide", slide_id=key, beat_id=beat_id, claim_ids=unknown_claims)
            beat_visuals = beat.get("visual_ids", []) if isinstance(beat.get("visual_ids", []), list) else []
            unknown_visuals = sorted({value for value in beat_visuals if isinstance(value, str)} - set(visuals))
            if unknown_visuals:
                self.error("beat_visual_cross_page_or_missing", "Beat visual references must resolve to an object declared on the same slide", slide_id=key, beat_id=beat_id, visual_ids=unknown_visuals)
        if actual_slide is not None:
            notes = actual_notes(actual_slide)
            notes_hash = hashlib.sha256(notes.encode("utf-8")).hexdigest()
            if evidence_page.get("actual_notes_sha256") != notes_hash:
                self.error("actual_notes_hash_mismatch", "Evidence-map notes hash does not match the reopened PPTX", slide_id=key)
            for beat in beats:
                if not isinstance(beat, dict) or not isinstance(beat.get("beat_id"), str):
                    continue
                beat_id = beat["beat_id"].strip()
                if f"[{beat_id} |" not in notes or normalized(str(beat.get("text", ""))) not in normalized(notes):
                    self.error("compiled_beat_missing", "A speaker beat or its exact text is absent from actual PPTX notes", slide_id=key, beat_id=beat_id)
                for field, label in (("claim_ids", "Claim refs:"), ("visual_ids", "Visual refs:")):
                    values = beat.get(field, []) if isinstance(beat.get(field, []), list) else []
                    if values and normalized(label + " " + ", ".join(str(value) for value in values)) not in normalized(notes):
                        self.error("compiled_beat_reference_missing", "A beat's declared references were not compiled into actual notes", slide_id=key, beat_id=beat_id, field=field)
                transition = beat.get("transition_to")
                if isinstance(transition, str) and transition.strip() and normalized("Transition to: " + transition.strip()) not in normalized(notes):
                    self.error("compiled_transition_missing", "A beat's transition target is absent from actual notes", slide_id=key, beat_id=beat_id)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--pptx", type=Path, required=True)
    parser.add_argument("--case", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    validator: StoryValidator | None = None
    try:
        spec = read_object(args.spec.resolve())
        evidence = read_object(args.evidence.resolve())
        case = read_object(args.case.resolve())
        deck = Presentation(str(args.pptx.resolve()))
        validator = StoryValidator(spec, evidence, case, deck)
        validator._spec_hash = sha256_file(args.spec.resolve())
        validator._evidence_hash = sha256_file(args.evidence.resolve())
        validator._pptx_hash = sha256_file(args.pptx.resolve())
        validator._case_hash = sha256_file(args.case.resolve())
        report = validator.validate()
    except Exception as exc:
        report = {
            "schema_version": "1.0", "created_utc": utc_now(), "status": "fail", "research_story_checked": False,
            "spec_sha256": sha256_file(args.spec) if args.spec.is_file() else None,
            "evidence_sha256": sha256_file(args.evidence) if args.evidence.is_file() else None,
            "pptx_sha256": sha256_file(args.pptx) if args.pptx.is_file() else None,
            "case_sha256": sha256_file(args.case) if args.case.is_file() else None,
            "errors": [{"code": "story_validation_input_error", "message": f"{type(exc).__name__}: {exc}"}],
            "success_gate": {"accepted": False},
        }
    dump_json(args.out.resolve(), report)
    print(json.dumps({"out": str(args.out.resolve()), "status": report["status"], "errors": len(report.get("errors", [])), "beats": report.get("speaker_beats", {}).get("count", 0)}, ensure_ascii=False))
    return 2 if report.get("errors") else 0


if __name__ == "__main__":
    raise SystemExit(main())
