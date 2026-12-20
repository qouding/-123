#!/usr/bin/env python3
"""Probe font glyph coverage for the exact characters a figure uses.

Detects the failure where a declared font lacks CJK/symbol glyphs and renders
them as tofu boxes even though the structural audit passes. Deterministic: reads
the font cmap via fontTools (no rendering needed). Optionally suggests an
environment font that covers every character.

Usage:
  python probe_glyphs.py --text "样本制备 采集 αβ 37℃" --font "DejaVu Sans" --suggest
  python probe_glyphs.py --text-file chars.txt --font "Noto Sans CJK SC"

Exit code 0 = all characters covered; 1 = some missing (or font unreadable).
Stdlib + fontTools only; uses fontconfig (fc-match/fc-list) to resolve fonts.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path


def fc_match(family: str) -> str:
    try:
        out = subprocess.run(["fc-match", "-f", "%{file}", family],
                             capture_output=True, text=True, timeout=20)
        return out.stdout.strip()
    except Exception:
        return ""


def fc_list_fonts() -> list[str]:
    try:
        out = subprocess.run(["fc-list", "-f", "%{file}\\n"],
                             capture_output=True, text=True, timeout=30)
        seen, files = set(), []
        for line in out.stdout.splitlines():
            p = line.strip()
            if p and p not in seen:
                seen.add(p)
                files.append(p)
        return files
    except Exception:
        return []


def cmap_of(path: str):
    from fontTools.ttLib import TTFont
    try:
        font = TTFont(path, fontNumber=0, lazy=True)
    except Exception:
        font = TTFont(path, lazy=True)
    try:
        return set(font.getBestCmap().keys())
    finally:
        font.close()


def needed_chars(text: str) -> set:
    return {ch for ch in text if not ch.isspace() and ord(ch) >= 32}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--text", help="literal characters used by the figure(s)")
    ap.add_argument("--text-file", type=Path, help="file containing the characters")
    ap.add_argument("--font", default="sans-serif", help="declared font family")
    ap.add_argument("--suggest", action="store_true", help="find a covering fallback")
    args = ap.parse_args()

    text = args.text or ""
    if args.text_file:
        text += args.text_file.read_text(encoding="utf-8")
    chars = needed_chars(text)
    report = {"font": args.font, "total_chars": len(chars), "missing_chars": [],
              "covered": True, "suggested_font": None, "suggested_file": None}
    if not chars:
        print(json.dumps(report, ensure_ascii=False))
        return 0

    path = fc_match(args.font)
    report["font_file"] = path
    try:
        cmap = cmap_of(path) if path else set()
    except Exception as e:
        report["error"] = f"cannot read font: {e}"
        report["covered"] = False
        print(json.dumps(report, ensure_ascii=False))
        return 1

    missing = sorted(ch for ch in chars if ord(ch) not in cmap)
    report["missing_chars"] = missing
    report["covered"] = not missing

    if missing and args.suggest:
        need = {ord(ch) for ch in chars}
        for f in fc_list_fonts():
            try:
                if need.issubset(cmap_of(f)):
                    report["suggested_file"] = f
                    try:
                        name = subprocess.run(["fc-scan", "--format", "%{family}", f],
                                              capture_output=True, text=True, timeout=20)
                        report["suggested_font"] = name.stdout.strip().split(",")[0]
                    except Exception:
                        report["suggested_font"] = Path(f).stem
                    break
            except Exception:
                continue

    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["covered"] else 1


if __name__ == "__main__":
    sys.exit(main())
