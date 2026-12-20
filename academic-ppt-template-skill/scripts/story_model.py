#!/usr/bin/env python3
"""Shared, deterministic speaker-beat compilation for academic deck specifications.

Timing values are planned allocations, not measured speaking time. This module
performs no scientific inference and does not approve source support.
"""

from __future__ import annotations

import math
from typing import Any


CORE_ROLES = ("question", "method", "result", "limitation", "conclusion")


def slide_key(page: dict[str, Any], position: int) -> str:
    value = page.get("id", position)
    return str(value).strip()


def finite_positive(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0


def beat_duration_total(page: dict[str, Any]) -> float | None:
    beats = page.get("notes_beats")
    if not isinstance(beats, list) or not beats:
        return None
    durations = [beat.get("duration_sec") for beat in beats if isinstance(beat, dict)]
    if len(durations) != len(beats) or not all(finite_positive(value) for value in durations):
        return None
    return round(sum(float(value) for value in durations), 6)


def effective_slide_duration(page: dict[str, Any]) -> float | None:
    if page.get("duration_sec") is not None:
        return float(page["duration_sec"]) if finite_positive(page.get("duration_sec")) else None
    return beat_duration_total(page)


def beat_schema_errors(page: dict[str, Any]) -> list[str]:
    """Validate fields needed to write notes without losing any declared beat."""

    beats = page.get("notes_beats")
    if beats is None:
        return []
    if not isinstance(beats, list) or not beats:
        return ["notes_beats must be a non-empty array when supplied"]
    errors: list[str] = []
    seen: set[str] = set()
    for index, beat in enumerate(beats, start=1):
        if not isinstance(beat, dict):
            errors.append(f"beat {index} must be an object")
            continue
        beat_id = beat.get("beat_id")
        text = beat.get("text")
        if not isinstance(beat_id, str) or not beat_id.strip():
            errors.append(f"beat {index} lacks a non-empty beat_id")
        elif beat_id.strip() in seen:
            errors.append(f"duplicate beat_id {beat_id.strip()!r}")
        else:
            seen.add(beat_id.strip())
        if not isinstance(text, str) or not text.strip():
            errors.append(f"beat {beat_id or index} lacks non-empty text")
        if not finite_positive(beat.get("duration_sec")):
            errors.append(f"beat {beat_id or index} needs a finite positive duration_sec")
        for field in ("claim_ids", "visual_ids"):
            values = beat.get(field, [])
            if not isinstance(values, list) or any(not isinstance(value, str) or not value.strip() for value in values):
                errors.append(f"beat {beat_id or index} {field} must be an array of non-empty strings")
            elif len(values) != len(set(values)):
                errors.append(f"beat {beat_id or index} repeats an entry in {field}")
        transition = beat.get("transition_to")
        if transition is not None and (not isinstance(transition, str) or not transition.strip()):
            errors.append(f"beat {beat_id or index} transition_to must be null or a non-empty slide id")
    total = beat_duration_total(page)
    explicit = page.get("duration_sec")
    if explicit is not None and not finite_positive(explicit):
        errors.append("duration_sec must be finite and positive")
    if total is not None and finite_positive(explicit) and abs(total - float(explicit)) > 0.01:
        errors.append(f"beat durations sum to {total:g}s, not duration_sec={float(explicit):g}s")
    return errors


def compile_speaker_notes(
    page: dict[str, Any],
    slide_titles: dict[str, str],
    previous_notes: str = "",
) -> tuple[str, float | None]:
    """Compile beats verbatim into notes; retain supplementary/source notes.

    The caller separately validates schema, claim references and visual targets.
    Invalid numeric fields remain visible in the output and in the build errors;
    they are never silently replaced with a plausible timing value.
    """

    duration = effective_slide_duration(page)
    sections: list[str] = []
    if duration is not None:
        sections.append(f"Planned duration: {duration:g} seconds")
    beats = page.get("notes_beats") if isinstance(page.get("notes_beats"), list) else []
    if beats:
        lines = ["Speaker beats (planned allocations; not measured speaking time):"]
        elapsed = 0.0
        for index, beat in enumerate(beats, start=1):
            if not isinstance(beat, dict):
                lines.append(f"- [invalid beat {index}] Non-object beat retained as a build error")
                continue
            beat_id = str(beat.get("beat_id") or f"beat-{index}").strip()
            value = beat.get("duration_sec")
            allocation = float(value) if finite_positive(value) else 0.0
            end = elapsed + allocation
            timing = f"{elapsed:g}–{end:g} s planned" if finite_positive(value) else "invalid duration"
            lines.append(f"- [{beat_id} | {timing}] {str(beat.get('text') or '').strip()}")
            claims = beat.get("claim_ids") if isinstance(beat.get("claim_ids"), list) else []
            visuals = beat.get("visual_ids") if isinstance(beat.get("visual_ids"), list) else []
            if claims:
                lines.append("  Claim refs: " + ", ".join(str(item) for item in claims))
            if visuals:
                lines.append("  Visual refs: " + ", ".join(str(item) for item in visuals))
            transition = beat.get("transition_to")
            if isinstance(transition, str) and transition.strip():
                target = transition.strip()
                title = slide_titles.get(target, "")
                lines.append(f"  Transition to: {target}" + (f" — {title}" if title else ""))
            elapsed = end
        sections.append("\n".join(lines))
    notes = page.get("notes", "")
    if isinstance(notes, str) and notes.strip():
        sections.append(notes.strip())
    if previous_notes and page.get("preserve_source_notes", True):
        sections.append("Original source-deck notes (retained for review):\n" + previous_notes)
    evidence = page.get("evidence", []) or []
    if isinstance(evidence, list) and evidence:
        labels = [str(item.get("claim_id", "unlabelled")) for item in evidence if isinstance(item, dict)]
        if labels:
            sections.append("Evidence: " + "; ".join(labels))
    uncertainties = page.get("uncertainties", []) or []
    if isinstance(uncertainties, list) and uncertainties:
        sections.append("Uncertainty: " + " | ".join(str(item) for item in uncertainties))
    return "\n\n".join(sections), duration
