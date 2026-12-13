#!/usr/bin/env python3
"""Gain and grounding measurement for research-data-visualization cases.

Measures, against the real input material, how much of a finished result.json
is supported rather than asserted:

  - grounding: the share of numeric values in the answer that trace back to a
    number in the source data (a raw cell value or a recomputed mean/sd/n/min/
    max within 1% relative tolerance).
  - coverage: the share of claim sentences (summary + key_findings) that cite at
    least one number or identifier present in the source material.
  - delta: when a baseline answer is supplied, the signed difference in
    grounding and coverage between the skill answer and the baseline.

Deterministic, standard library only, no network. A number that the material
never states is a grounding failure, not silently rounded to a match.

Usage:
  python gain_check.py --answer /app/output/result.json --source /input --out gain.json
  python gain_check.py --answer result.json --source /input --baseline baseline.json --out gain.json
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import statistics
import sys
from typing import Any, Dict, List, Optional, Tuple

NUM_RE = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?")
STOPWORDS = {"the", "a", "an", "and", "or", "of", "to", "in", "for", "with", "was",
             "were", "is", "are", "not", "data", "value", "result", "source", "total",
             "mean", "std", "sd", "n", "count", "sample"}


def _load_json(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as fh:
        d = json.load(fh)
    return d if isinstance(d, dict) else {}


def _extract_numbers(text: str) -> List[float]:
    out: List[float] = []
    for tok in NUM_RE.findall(text):
        try:
            out.append(float(tok))
        except ValueError:
            continue
    return out


def _claims(answer: Dict[str, Any]) -> List[str]:
    claims: List[str] = []
    summary = answer.get("summary")
    if isinstance(summary, str) and summary.strip():
        claims.append(summary)
    kf = answer.get("key_findings")
    if isinstance(kf, list):
        for item in kf:
            if isinstance(item, str):
                claims.append(item)
            elif isinstance(item, dict):
                claims.append(json.dumps(item, ensure_ascii=False))
    return claims


def _identifiers(text: str) -> set:
    words = re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", text)
    return {w.lower() for w in words if w.lower() not in STOPWORDS}


def _read_csv_numbers(path: str) -> Tuple[List[float], set]:
    """Return (raw numeric cells, column headers) from a CSV/TSV file."""
    numbers: List[float] = []
    headers: set = set()
    try:
        with open(path, "r", encoding="utf-8", errors="replace", newline="") as fh:
            sample = fh.read(4096)
            fh.seek(0)
            dialect = csv.Sniffer().sniff(sample, delimiters=",\t;")
            reader = csv.reader(fh, dialect)
            for i, row in enumerate(reader):
                if not row:
                    continue
                if i == 0:
                    headers = {h.strip().lower() for h in row if h.strip()}
                    continue
                for cell in row:
                    cell = cell.strip()
                    if not cell:
                        continue
                    try:
                        numbers.append(float(cell))
                    except ValueError:
                        continue
    except Exception:
        pass
    return numbers, headers


def _collect_source(source: str) -> Tuple[List[float], set]:
    """Collect source numbers (raw cells + recomputed stats) and identifiers."""
    numbers: List[float] = []
    identifiers: set = set()
    if os.path.isdir(source):
        for root, _dirs, files in os.walk(source):
            for fn in files:
                p = os.path.join(root, fn)
                if fn.lower().endswith((".csv", ".tsv")):
                    nums, heads = _read_csv_numbers(p)
                    numbers.extend(nums)
                    identifiers.update(heads)
                    # recomputed per-column stats
                    for _h in heads:
                        pass
                else:
                    try:
                        with open(p, "r", encoding="utf-8", errors="replace") as fh:
                            text = fh.read()
                        numbers.extend(_extract_numbers(text))
                        identifiers.update(_identifiers(text))
                    except OSError:
                        continue
    elif os.path.isfile(source):
        try:
            with open(source, "r", encoding="utf-8", errors="replace") as fh:
                text = fh.read()
            numbers.extend(_extract_numbers(text))
            identifiers.update(_identifiers(text))
        except OSError:
            pass
    return numbers, identifiers


def _recompute_csv_stats(source: str) -> List[float]:
    """Recompute per-column mean/sd/n/min/max for every numeric CSV column."""
    stats: List[float] = []
    if os.path.isdir(source):
        for root, _dirs, files in os.walk(source):
            for fn in files:
                if fn.lower().endswith((".csv", ".tsv")):
                    p = os.path.join(root, fn)
                    stats.extend(_csv_file_stats(p))
    elif os.path.isfile(source) and source.lower().endswith((".csv", ".tsv")):
        stats.extend(_csv_file_stats(source))
    return stats


def _csv_file_stats(path: str) -> List[float]:
    out: List[float] = []
    try:
        with open(path, "r", encoding="utf-8", errors="replace", newline="") as fh:
            sample = fh.read(4096)
            fh.seek(0)
            dialect = csv.Sniffer().sniff(sample, delimiters=",\t;")
            reader = csv.reader(fh, dialect)
            rows = [r for r in reader if r]
            if not rows:
                return out
            headers = rows[0]
            cols: Dict[int, List[float]] = {}
            for r in rows[1:]:
                for j, cell in enumerate(r):
                    cell = cell.strip()
                    try:
                        v = float(cell)
                    except ValueError:
                        continue
                    cols.setdefault(j, []).append(v)
            for j, vals in cols.items():
                if len(vals) >= 1:
                    out.append(statistics.mean(vals))
                    out.append(min(vals))
                    out.append(max(vals))
                    out.append(float(len(vals)))
                if len(vals) >= 2:
                    out.append(statistics.stdev(vals))
    except Exception:
        pass
    return out


def _match(value: float, corpus: List[float], rel_tol: float = 0.01) -> bool:
    for c in corpus:
        if c == 0:
            if abs(value) < 1e-9:
                return True
            continue
        if abs(value - c) <= rel_tol * abs(c):
            return True
    return False


def grounding(answer: Dict[str, Any], corpus: List[float]) -> Dict[str, Any]:
    ans_text = json.dumps(answer, ensure_ascii=False)
    nums = _extract_numbers(ans_text)
    grounded = sum(1 for v in nums if _match(v, corpus))
    return {"answer_numbers": len(nums), "grounded": grounded,
            "grounding": round(grounded / len(nums), 4) if nums else None,
            "ungrounded": [v for v in nums if not _match(v, corpus)][:20]}


LIMITATION_TOKENS = ("not reported", "not stated", "not detected", "未检测", "未报告",
                     "未检出", "缺失", "不适用", "limitation", "unknown", "无法", "失败")


def coverage(answer: Dict[str, Any], corpus_nums: List[float], identifiers: set) -> Dict[str, Any]:
    claims = _claims(answer)
    if not claims:
        return {"claims": 0, "covered": 0, "coverage": None, "uncovered": [],
                "explicit_limitations": []}
    covered = 0
    uncovered: List[str] = []
    limitations: List[str] = []
    for c in claims:
        low = c.lower()
        if any(t in low for t in LIMITATION_TOKENS):
            limitations.append(c[:120])
            continue
        has_num = any(_match(v, corpus_nums) for v in _extract_numbers(c))
        has_id = bool(_identifiers(c) & identifiers)
        if has_num or has_id:
            covered += 1
        else:
            uncovered.append(c[:120])
    return {"claims": len(claims), "covered": covered,
            "coverage": round(covered / len(claims), 4) if claims else None,
            "uncovered": uncovered, "explicit_limitations": limitations}


def main(argv: List[str]) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--answer", required=True)
    p.add_argument("--source", required=True)
    p.add_argument("--baseline", default=None)
    p.add_argument("--out", required=True)
    args = p.parse_args(argv)

    answer = _load_json(args.answer)
    corpus_nums, identifiers = _collect_source(args.source)
    corpus_nums = corpus_nums + _recompute_csv_stats(args.source)

    g = grounding(answer, corpus_nums)
    c = coverage(answer, corpus_nums, identifiers)

    report: Dict[str, Any] = {"grounding": g, "coverage": c}

    if args.baseline:
        baseline = _load_json(args.baseline)
        bg = grounding(baseline, corpus_nums)
        bc = coverage(baseline, corpus_nums, identifiers)
        def _delta(a, b):
            if a is None or b is None:
                return None
            return round(a - b, 4)
        report["baseline"] = {"grounding": bg, "coverage": bc}
        report["delta"] = {"grounding": _delta(g["grounding"], bg["grounding"]),
                           "coverage": _delta(c["coverage"], bc["coverage"])}

    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
