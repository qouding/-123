#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从原论文 PDF 提取文本与页面图，供"源锚定清洗"使用。

原论文是事实依据：Agent 需从 PDF 里把发表聚合表抽出来，作为金标准与转写表逐格对照。

用法:
  python3 pdf_extract.py --pdf /path/paper.pdf --out /app/work/pdf

产出（--out 目录下）:
  - text_layout.txt : pdftotext -layout 输出（保留列对齐，最适合抽表）
  - text_raw.txt    : pdftotext -raw 输出（流式文本，适合段落）
  - pages/page-*.png: pdftoppm 渲染页面（供人工核对；扫描件用于 OCR）
  - manifest.json   : 记录文件哈希与执行信息

依赖系统命令 pdftotext / pdftoppm（沙箱已预装）。若 text_layout.txt 几乎为空
（扫描件 PDF），以 pages/*.png 走 OCR 工具识别。
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone

import sci_clean as sc  # 复用 sha256_file / now 逻辑（同目录）


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    pdf = a.pdf
    if not os.path.exists(pdf):
        print(f"ERROR: PDF not found: {pdf}", file=sys.stderr)
        sys.exit(2)
    os.makedirs(a.out, exist_ok=True)
    pages_dir = os.path.join(a.out, "pages")
    os.makedirs(pages_dir, exist_ok=True)

    manifest = {"pdf": pdf, "sha256": sc.sha256_file(pdf), "created_at": _now(), "steps": []}

    # 1) 文本提取
    layout = os.path.join(a.out, "text_layout.txt")
    raw = os.path.join(a.out, "text_raw.txt")
    r1 = run(["pdftotext", "-layout", pdf, layout])
    r2 = run(["pdftotext", "-raw", pdf, raw])
    manifest["steps"].append({"tool": "pdftotext -layout", "exit": r1.returncode, "out": "text_layout.txt"})
    manifest["steps"].append({"tool": "pdftotext -raw", "exit": r2.returncode, "out": "text_raw.txt"})

    # 2) 渲染页面（供核对/OCR）
    r3 = run(["pdftoppm", "-png", "-r", "150", pdf, os.path.join(pages_dir, "page")])
    page_files = sorted(os.listdir(pages_dir)) if os.path.isdir(pages_dir) else []
    manifest["steps"].append({"tool": "pdftoppm -png -r 150", "exit": r3.returncode,
                              "pages": page_files})

    # 3) 文本量估计（判断是否扫描件）
    text_len = 0
    if os.path.exists(layout):
        with open(layout, encoding="utf-8", errors="replace") as f:
            text_len = len(f.read().strip())
    manifest["text_chars_layout"] = text_len
    manifest["likely_scanned"] = text_len < 200

    with open(os.path.join(a.out, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    print(json.dumps({"pdf": pdf, "out": a.out, "text_chars_layout": text_len,
                      "pages": len(page_files), "likely_scanned": text_len < 200},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
