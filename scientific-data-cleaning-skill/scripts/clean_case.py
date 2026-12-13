#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一键科研数据清洗流水线（配合 SKILL.md 使用）。

把清洗中所有机械步骤自动化，让 Agent 只需把"语义判断"写成 rules.json，
然后运行本脚本即可得到完整、可复核、可复跑的产物。这样在有限执行预算下，
Agent 不用手写 pandas 代码，也不会因预算耗尽而产出"半成品"。

用法:
  python3 clean_case.py --input /input --work /app/work --output /app/output \
      [--rules /app/work/rules.json]

流程:
  1. 读 /input/case.json：case_id、output_contract、材料路径、task.md 路径。
  2. 快照材料到 /app/work/raw/，记录 sha256。
  3. 识别主数据表（rules.table_file 指定，否则启发式）。
  4. 加载清洗计划 rules.json（若提供）。
  5. 五类清洗：编码嗅探/乱码修复 → 缺失分类（不填补）→ 异常标记 → 主键去重 →
     单位换算（可逆、留映射）→ 变更日志。
  6. 生成 cleaned_data.csv / change_log.csv / rules_applied.json /
     quality_report.md / raw_manifest.json / run.log。
  7. 生成 result.json（含 output_contract 全部字段 + case_id），并自检。

rules.json（清洗计划，由 Agent 依据数据字典与工单写出）:
{
  "case_id": "同 case.json",
  "table_file": "data.csv",            // 相对 /input/materials 或绝对路径
  "target_units": {"ALT": "μg/mL"},    // 字段 → 目标单位
  "qc_limits": {"ALT": {"lo": 0, "hi": 1000}},
  "primary_keys": ["subject_id", "timepoint"],
  "anomaly_action": "flag",            // flag | drop | winsorize（默认 flag，只标记）
  "missing_tokens": {                  // 可选，覆盖默认缺失哨兵
    "not_detected": ["未检出", "ND"],
    "below_limit": ["<LOD", "低于检出限"],
    "missing": ["-", "NA"]
  },
  "encoding_fixes": {"Ã¼": "ü"},       // 可选，追加乱码映射
  "drop_columns": [],                  // 可选，删除列
  "keep": "first"                      // 去重保留策略
}

依赖：pandas、numpy（科学 Python 环境默认安装）。同目录需有 sci_clean.py。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import traceback
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import sci_clean as sc  # noqa: E402

try:
    import numpy as np  # noqa: F401
except Exception:  # pragma: no cover
    np = None

import sqlite3  # noqa: E402

# 数据表候选扩展名
_TABLE_EXTS = {".csv", ".tsv", ".txt", ".xlsx", ".xls"}
# 数据库文件扩展名
_DB_EXTS = {".db", ".sqlite", ".sqlite3"}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read_json(path: str):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json(path: str, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    return path


def norm_name(s: str) -> str:
    """规范化名字用于 output_contract 与产物名的模糊匹配。"""
    return "".join(ch for ch in str(s).lower() if ch.isalnum())


def _cell_norm(v):
    """把单元格规范化为可比较的元组 (kind, canonical, unit)。

    数值比较用 Decimal 字符串，单位归一后比较；文本比较用去空白/全角/大小写后的形式。
    """
    if v is None:
        return ("none", "", "")
    s = sc.repair_mojibake(str(v))
    s = sc.fullwidth_to_halfwidth(s).strip()
    n = sc.normalize_number(s)
    if n and n["value"] is not None and not n["sign"]:
        unit = sc._norm_unit(n["unit"])
        return ("num", str(n["value"]), unit)
    return ("str", s.lower(), "")


def log(msg: str, log_path: str):
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(f"[{now_iso()}] {msg}\n")


class CaseRunner:
    def __init__(self, input_dir, work_dir, output_dir, rules_path=None):
        self.input_dir = input_dir
        self.work_dir = work_dir
        self.output_dir = output_dir
        self.rules_path = rules_path
        self.run_log = os.path.join(output_dir, "run.log")
        os.makedirs(work_dir, exist_ok=True)
        os.makedirs(output_dir, exist_ok=True)
        os.makedirs(os.path.join(work_dir, "raw"), exist_ok=True)
        if os.path.exists(self.run_log):
            os.remove(self.run_log)
        self.notes: list = []
        self.uncertainty: list = []
        self.changes: list = []
        self.change_records: list = []

    # -- 输入解析 ----------------------------------------------------------
    def load_case(self):
        p = os.path.join(self.input_dir, "case.json")
        if not os.path.exists(p):
            raise FileNotFoundError(f"未找到 /input/case.json: {p}")
        self.case = read_json(p)
        self.case_id = self.case.get("case_id", self.case.get("id", "UNKNOWN"))
        self.output_contract = self.case.get("output_contract", [])
        if isinstance(self.output_contract, dict):
            self.output_contract = list(self.output_contract.keys())
        if not isinstance(self.output_contract, list):
            self.output_contract = []
        self.materials = self._resolve_materials()
        self.task_md = self.case.get("task_md") or os.path.join(self.input_dir, "task.md")
        log(f"case_id={self.case_id}", self.run_log)
        log(f"output_contract={self.output_contract}", self.run_log)
        log(f"materials={self.materials}", self.run_log)

    def _resolve_materials(self):
        """从 case.json 提取材料文件绝对路径。"""
        out = []
        m = self.case.get("materials", {})
        if isinstance(m, dict):
            for v in m.values():
                if isinstance(v, str):
                    out.append(self._abs(v))
                elif isinstance(v, list):
                    out.extend(self._abs(x) for x in v if isinstance(x, str))
        elif isinstance(m, list):
            out.extend(self._abs(x) for x in m if isinstance(x, str))
        # 兜底：/input/materials 目录下所有文件
        md = os.path.join(self.input_dir, "materials")
        if os.path.isdir(md):
            for fn in sorted(os.listdir(md)):
                fp = os.path.join(md, fn)
                if os.path.isfile(fp) and fp not in out:
                    out.append(fp)
        # 去重、只保留存在的文件
        seen, res = set(), []
        for p in out:
            if p and p not in seen and os.path.exists(p):
                seen.add(p)
                res.append(p)
        return res

    def _abs(self, p):
        if os.path.isabs(p):
            return p
        for base in (self.input_dir, os.path.join(self.input_dir, "materials")):
            c = os.path.join(base, p)
            if os.path.exists(c):
                return c
        return os.path.join(self.input_dir, p)

    # -- 快照 --------------------------------------------------------------
    def snapshot(self):
        self.raw_manifest = {"files": {}, "created_at": now_iso()}
        for p in self.materials:
            dst = os.path.join(self.work_dir, "raw", os.path.basename(p))
            shutil.copy2(p, dst)
            self.raw_manifest["files"][os.path.basename(p)] = {
                "source": p, "sha256": sc.sha256_file(p), "copied_to": dst,
            }
        write_json(os.path.join(self.work_dir, "raw_manifest.json"), self.raw_manifest)
        log(f"snapshot: {len(self.materials)} files", self.run_log)

    # -- 规则 --------------------------------------------------------------
    def load_rules(self):
        self.rules = {}
        if self.rules_path and os.path.exists(self.rules_path):
            self.rules = read_json(self.rules_path)
            log(f"rules loaded: {self.rules_path}", self.run_log)
        else:
            self.notes.append("未提供 rules.json：未执行单位换算/去重/QC 越界判定等语义动作（保守模式）。")
            log("no rules.json -> conservative mode", self.run_log)
        # 追加缺失哨兵与乱码映射（若提供）
        if self.rules.get("missing_tokens"):
            for kind, toks in self.rules["missing_tokens"].items():
                if kind in sc._MISSING_TOKENS:
                    sc._MISSING_TOKENS[kind] = list(dict.fromkeys(
                        sc._MISSING_TOKENS[kind] + [str(t).lower() for t in toks]))
        if self.rules.get("encoding_fixes"):
            sc._MOJIBAKE_MAP.update(self.rules["encoding_fixes"])

    def find_table(self):
        """定位主数据表文件。"""
        t = self.rules.get("table_file")
        if t:
            p = self._abs(t)
            if os.path.exists(p):
                return p
            self.uncertainty.append(f"rules.table_file 未找到: {t}")
        cands = [p for p in self.materials if os.path.splitext(p)[1].lower() in _TABLE_EXTS]
        # 启发式：优先 csv/tsv，取字节数最大者
        if cands:
            cands.sort(key=lambda p: (os.path.splitext(p)[1].lower() not in (".csv", ".tsv"), -os.path.getsize(p)))
            chosen = cands[0]
            log(f"table file (heuristic): {chosen}", self.run_log)
            return chosen
        return None

    def read_table(self, path):
        ext = os.path.splitext(path)[1].lower()
        if ext in (".xlsx", ".xls"):
            if not sc._HAS_PANDAS:
                raise RuntimeError("pandas 不可用，无法读取 Excel。")
            import pandas as pd
            df = pd.read_excel(path)
            meta = {"encoding": None, "delimiter": None, "n_rows": int(len(df)),
                    "n_cols": int(df.shape[1]), "sha256": sc.sha256_file(path),
                    "raw_header": list(df.columns), "read_at": now_iso()}
            return df, meta
        return sc.read_table(path)

    # -- 清洗 --------------------------------------------------------------
    def clean(self, df):
        # 0) 乱码修复（含 rules.encoding_fixes 追加映射），逐格记录变更
        df0 = df.copy()
        df = sc.repair_mojibake_df(df)
        for col in df0.columns:
            if df0[col].dtype != object:
                continue
            for i in df0.index:
                orig, fixed = df0.at[i, col], df.at[i, col]
                if orig != fixed:
                    self.change_records.append(sc.change_record(
                        i, col, "R-enc", "repair_encoding", orig, fixed,
                        evidence="mojibake", reason="编码乱码修复"))
        # 1) 删除指定列
        for c in self.rules.get("drop_columns", []):
            if c in df.columns:
                df = df.drop(columns=[c])
        # 记录"数据列"（清洗后新增的 _anomaly/_missing_kind 标记列不算数据列）
        self.data_columns = list(df.columns)
        # 1.5) 源锚定：用原论文抽取的 source_table 逐格对照并修复注入错误
        df = self.apply_source_table(df)
        # 2) 缺失分类（不改值，只统计；flag 列在字段级处理里加）
        # 3) 单位换算（可逆，写变更日志）
        target_units = self.rules.get("target_units", {})
        for col, tu in target_units.items():
            if col not in df.columns:
                self.uncertainty.append(f"target_units 字段不存在: {col}")
                continue
            new_col = []
            for idx, v in df[col].items():
                n = sc.normalize_number(v)
                if n and n["value"] is not None and n["unit"] and not n["sign"]:
                    r = sc.convert_unit(n["value"], n["unit"], tu)
                    if r["ok"]:
                        out = float(r["converted"])
                        # 保留有效位：用 Decimal 字符串规范化
                        canon = r["canonical"]
                        new_col.append(canon)
                        self.change_records.append(sc.change_record(
                            idx, col, "R-unit", "convert_unit", v, canon,
                            evidence=f"unit {n['unit']}->{tu}", reason="按字典目标单位换算"))
                        continue
                new_col.append(v)
            df[col] = new_col
        # 4) 主键去重（放在加标记列之前，便于对"被删行"做干净快照）
        keys = [k for k in self.rules.get("primary_keys", []) if k in df.columns]
        if keys:
            keep = self.rules.get("keep", "first")
            before = df.copy()
            df, groups, kept, dropped = sc.find_duplicate_groups(df, keys, keep=keep)
            for g in groups:
                for i in g["members"]:
                    if i in dropped:
                        row = before.loc[i, self.data_columns].to_dict()
                        self.change_records.append(sc.change_record(
                            i, "_row", "R-dup", "drop_duplicate", row, None,
                            evidence=f"duplicate key {g['key']}", reason=f"主键重复，保留 {keep}"))
            log(f"dedup: {len(groups)} groups, {len(dropped)} dropped (keys={keys})", self.run_log)
        # 5) 异常标记/处置（flag 默认只标记；drop/winsorize 为显式动作）
        qc = self.rules.get("qc_limits", {})
        anomaly_action = self.rules.get("anomaly_action", "flag")
        drop_idx = set()
        for col, lim in qc.items():
            if col not in df.columns:
                self.uncertainty.append(f"qc_limits 字段不存在: {col}")
                continue
            lo, hi = lim.get("lo"), lim.get("hi")
            flags, new_vals = [], []
            for idx, v in df[col].items():
                n = sc.normalize_number(v)
                bad = False
                if n and n["value"] is not None and not n["sign"]:
                    if (lo is not None and n["value"] < lo) or (hi is not None and n["value"] > hi):
                        bad = True
                flags.append(bool(bad))
                out_v = v
                if bad:
                    if anomaly_action == "drop":
                        drop_idx.add(idx)
                        self.change_records.append(sc.change_record(
                            idx, col, "R-qc", "drop_anomaly", v, None,
                            evidence=f"qc [{lo},{hi}]", reason="越界异常剔除"))
                    elif anomaly_action == "winsorize":
                        nv = n["value"]
                        if hi is not None and nv > hi:
                            out_v = str(hi)
                        elif lo is not None and nv < lo:
                            out_v = str(lo)
                        self.change_records.append(sc.change_record(
                            idx, col, "R-qc", "winsorize", v, out_v,
                            evidence=f"qc [{lo},{hi}]", reason="越界异常盖帽"))
                    else:
                        self.change_records.append(sc.change_record(
                            idx, col, "R-qc", "flag_anomaly", v, v,
                            evidence=f"qc [{lo},{hi}]", reason="越界异常"))
                new_vals.append(out_v)
            if anomaly_action == "winsorize":
                df[col] = new_vals
            if anomaly_action in ("flag", "winsorize"):
                df[f"{col}_anomaly"] = flags
        if anomaly_action == "drop" and drop_idx:
            df = df.drop(index=sorted(drop_idx))
            log(f"anomaly drop: {len(drop_idx)} rows", self.run_log)
        # 6) 字段级缺失类别列（只对数据列；标记列本身不再二次标记）
        for col in self.data_columns:
            kinds = [sc.missing_kind(v) or "" for v in df[col]]
            if any(kinds):
                df[f"{col}_missing_kind"] = kinds
        self.df = df
        return df

    def apply_source_table(self, df):
        """源锚定：把转写表与 rules.source_table（从原论文抽取的金标准）逐格对照。

        - 用主键对齐行（无主键则按行序，行数不一致时警告）。
        - 单元格经 _cell_norm 规范化后比较；不一致即视为注入错误，改为源值，
          写变更日志并标注证据（source_table 行/列）。
        """
        src = self.rules.get("source_table")
        if not src:
            return df
        p = self._abs(src)
        if not os.path.exists(p):
            self.uncertainty.append(f"rules.source_table 未找到: {src}")
            return df
        sdf, _ = self.read_table(p)
        sdf = sc.repair_mojibake_df(sdf)
        keys = [k for k in self.rules.get("primary_keys", []) if k in df.columns and k in sdf.columns]
        compare_cols = [c for c in self.data_columns if c in sdf.columns and c not in keys]
        n_fixed = 0
        if keys:
            # 按主键对齐：归一化主键 → 源行索引
            src_index = {}
            for i, row in sdf.iterrows():
                ktup = tuple(sc.normalize_key(row[k]) for k in keys)
                src_index[ktup] = row
            for i, row in df.iterrows():
                ktup = tuple(sc.normalize_key(row[k]) for k in keys)
                srow = src_index.get(ktup)
                if srow is None:
                    self.uncertainty.append(f"源表无主键 {ktup}，行 {i} 未源核。")
                    continue
                for c in compare_cols:
                    if _cell_norm(row[c]) != _cell_norm(srow[c]):
                        orig, new = row[c], srow[c]
                        df.at[i, c] = new
                        self.change_records.append(sc.change_record(
                            i, c, "R-src", "source_fix", orig, new,
                            evidence=f"source_table row(keys={ktup}) col={c}", reason="原论文金标准值"))
                        n_fixed += 1
        else:
            if len(df) != len(sdf):
                self.uncertainty.append(f"source_table 行数({len(sdf)})与转写表({len(df)})不一致，按行序对齐前 min 行。")
            for i, (row, srow) in enumerate(zip(df.iterrows(), sdf.iterrows())):
                ri, rv = row
                si, sv = srow
                for c in compare_cols:
                    if _cell_norm(rv[c]) != _cell_norm(sv[c]):
                        df.at[ri, c] = sv[c]
                        self.change_records.append(sc.change_record(
                            ri, c, "R-src", "source_fix", rv[c], sv[c],
                            evidence=f"source_table row {i} col {c}", reason="原论文金标准值"))
                        n_fixed += 1
        if n_fixed:
            log(f"source_table cross-check: {n_fixed} cells fixed", self.run_log)
        else:
            self.uncertainty.append("已按 source_table 源核，未发现差异。")
        return df

    # -- 产物 --------------------------------------------------------------
    def emit(self):
        out = self.output_dir
        cleaned = os.path.join(out, "cleaned_data.csv")
        self.df.to_csv(cleaned, index=False, encoding="utf-8-sig")
        # 先跑结果产出模块（统计/图表/查询，可能追加变更记录），保证后续日志完整
        stat_path = self.descriptive_stats(out)
        chart_path = self.make_chart(out)
        query_path = self.query_database(out)
        # 变更日志（此刻已含清洗 + 源核 + 查询等全部变更）
        change_log = os.path.join(out, "change_log.csv")
        if self.change_records:
            sc.change_log_df(self.change_records).to_csv(change_log, index=False, encoding="utf-8-sig")
        else:
            with open(change_log, "w", encoding="utf-8") as f:
                f.write("record_id,field,rule_id,action,original,result,evidence,reason,timestamp\n")
        # 应用后的规则表（输出）
        write_json(os.path.join(out, "rules_applied.json"), {
            "schema_version": "1.0", "case_id": self.case_id,
            "generated_at": now_iso(), "input_plan": self.rules,
            "n_changes": len(self.change_records),
        })
        # 质量报告（由清洗表复算；只统计数据列，不含标记列）
        key_cols = self.rules.get("primary_keys", [])
        data_df = self.df[self.data_columns]
        qc_limits = self.rules.get("qc_limits", {})
        report = sc.field_report(data_df, change_records=self.change_records,
                                 key_cols=key_cols, qc_limits=qc_limits)
        ok, mismatches = sc.assert_report_consistent(report, data_df, key_cols=key_cols,
                                                     qc_limits=qc_limits)
        self.report_ok = ok
        self.report = report
        with open(os.path.join(out, "quality_report.md"), "w", encoding="utf-8") as f:
            f.write(self._quality_report(report, ok, mismatches))
        shutil.copy2(os.path.join(self.work_dir, "raw_manifest.json"), os.path.join(out, "raw_manifest.json"))
        log(f"emit done: cleaned={cleaned}, changes={len(self.change_records)}, report_ok={ok}", self.run_log)
        self.artifact_paths = {
            "cleaned_table": "cleaned_data.csv",
            "change_log": "change_log.csv",
            "rules": "rules_applied.json",
            "quality_report": "quality_report.md",
            "raw_manifest": "raw_manifest.json",
            "run_log": "run.log",
        }
        if stat_path:
            self.artifact_paths["statistics"] = os.path.basename(stat_path)
        if chart_path:
            self.artifact_paths["chart"] = chart_path
        if query_path:
            self.artifact_paths["query_result"] = query_path

    def descriptive_stats(self, out):
        """对数据列生成描述性统计（只描述样本，不做推断统计/总体推断）。

        数值列才统计；缺失/低于检出限/未检测不计入数值。写 statistics.json。
        """
        stats = {"case_id": self.case_id, "note": "descriptive only; no inferential statistics",
                 "generated_at": now_iso(), "columns": {}}
        for col in self.data_columns:
            vals = []
            for v in self.df[col]:
                n = sc.normalize_number(v)
                if n and n["value"] is not None and not n["sign"]:
                    vals.append(float(n["value"]))
            total = int(len(self.df))
            if not vals or np is None:
                stats["columns"][col] = {"numeric": False, "n_non_missing": total - int(self.df[col].isna().sum())}
                continue
            stats["columns"][col] = {
                "numeric": True,
                "n": len(vals),
                "n_missing": total - len(vals),
                "mean": float(np.mean(vals)),
                "median": float(np.median(vals)),
                "std": float(np.std(vals, ddof=1)) if len(vals) > 1 else None,
                "min": float(np.min(vals)),
                "max": float(np.max(vals)),
            }
        p = os.path.join(out, "statistics.json")
        write_json(p, stats)
        return p

    def make_chart(self, out):
        """按 rules.chart 生成一个简单图（histogram/bar），非出版级。返回 PNG 路径或 None。"""
        chart = self.rules.get("chart")
        if not chart:
            return None
        col = chart.get("column")
        if not col or col not in self.df.columns:
            self.uncertainty.append(f"chart.column 无效: {col}")
            return None
        kind = chart.get("kind", "histogram")
        try:
            import matplotlib
            matplotlib.use("Agg")
            import matplotlib.pyplot as plt
        except Exception:
            self.uncertainty.append("matplotlib 不可用，未生成图表。")
            return None
        figdir = os.path.join(out, "figures")
        os.makedirs(figdir, exist_ok=True)
        safe = re.sub(r"[^\w\-]", "_", str(col))
        path = os.path.join(figdir, f"{safe}_{kind}.png")
        try:
            plt.figure()
            if kind == "bar":
                self.df[col].astype(str).value_counts().plot(kind="bar")
            else:
                vals = []
                for v in self.df[col]:
                    n = sc.normalize_number(v)
                    if n and n["value"] is not None and not n["sign"]:
                        vals.append(float(n["value"]))
                plt.hist(vals, bins=int(chart.get("bins", 10)) if vals else 10)
            plt.title(f"{col} ({kind})")
            plt.xlabel(col)
            plt.tight_layout()
            plt.savefig(path, dpi=110)
            plt.close()
        except Exception as e:
            self.uncertainty.append(f"图表生成失败: {e}")
            return None
        return os.path.relpath(path, out)

    def query_database(self, out):
        """按 rules.sql 对材料里的 SQLite 库执行最小查询，写 CSV 并记录 SQL。

        仅当工单要求查询（rules.sql 提供）时才执行；只读查询。
        """
        sql = self.rules.get("sql")
        db_files = [p for p in self.materials if os.path.splitext(p)[1].lower() in _DB_EXTS]
        if not sql:
            if db_files:
                self.uncertainty.append(f"发现数据库文件 {[os.path.basename(p) for p in db_files]} 但工单未要求查询，未执行。")
            return None
        if not db_files:
            self.uncertainty.append("rules.sql 提供了查询，但未找到 .db/.sqlite 文件。")
            return None
        db = db_files[0]
        try:
            con = sqlite3.connect(db)
            dfq = None
            try:
                import pandas as pd
                dfq = pd.read_sql_query(sql, con)
            except Exception as e:
                con.close()
                self.uncertainty.append(f"SQL 执行失败: {e}")
                return None
            con.close()
        except Exception as e:
            self.uncertainty.append(f"数据库打开失败: {e}")
            return None
        p = os.path.join(out, "query_result.csv")
        dfq.to_csv(p, index=False, encoding="utf-8-sig")
        qlog = os.path.join(out, "query.sql")
        with open(qlog, "w", encoding="utf-8") as f:
            f.write(f"-- db: {db}\n" + sql + "\n")
        self.change_records.append(sc.change_record(
            "_query", "_query", "R-sql", "query", sql, f"{len(dfq)} rows", evidence=db, reason="工单要求的最小查询"))
        return os.path.basename(p)

    def _quality_report(self, report, ok, mismatches):
        L = []
        L.append(f"# 数据质量报告：{self.case_id}\n")
        L.append(f"- 状态：{'success' if ok else 'partial'}")
        L.append(f"- 生成时间：{now_iso()}")
        L.append(f"- 变更条数：{len(self.change_records)}\n")
        L.append("## 字段级问题清单\n")
        L.append("| 字段 | 缺失 | 未检测 | 低于检出限 | 越界异常 | 唯一值数 |")
        L.append("|-|-|-|-|-|-|")
        for col, f in report["fields"].items():
            L.append(f"| {col} | {f['missing']} | {f['not_detected']} | {f['below_limit']} | {f['out_of_range']} | {f['n_unique']} |")
        L.append("")
        if report["key_report"]:
            kr = report["key_report"]
            L.append(f"## 重复记录\n- 重复组数：{kr['n_duplicate_groups']}；剔除行数：{kr['n_rows_dropped']}；去重后主键唯一：{kr['key_unique_after']}\n")
        L.append("## 变更汇总\n")
        for a, n in report["change_summary"].items():
            L.append(f"- {a}: {n}")
        L.append("")
        L.append("## 自检\n")
        L.append(f"- 报告计数 vs 清洗表复算：{'一致' if ok else '不一致 ' + str(mismatches)}")
        if self.notes:
            L.append("\n## 说明\n" + "\n".join(f"- {x}" for x in self.notes))
        if self.uncertainty:
            L.append("\n## 不确定性/未决\n" + "\n".join(f"- {x}" for x in self.uncertainty))
        return "\n".join(L) + "\n"

    def result(self):
        summary = {
            "n_rows_raw": None, "n_rows_clean": int(len(self.df)),
            "n_cols": int(self.df.shape[1]),
            "n_changes": len(self.change_records),
            "n_duplicate_groups": (self.report.get("key_report") or {}).get("n_duplicate_groups"),
            "report_consistent": self.report_ok,
            "status": "success" if self.report_ok and not self.notes else "partial",
        }
        # 若 notes 只含"保守模式"说明，仍算 partial（诚实）
        res = {
            "case_id": self.case_id,
            "status": summary["status"],
            "input": {"case_json": os.path.join(self.input_dir, "case.json"),
                      "raw_manifest": "raw_manifest.json", "materials": self.materials},
            "output_contract": self.output_contract,
            "summary": summary,
            "results": {
                "n_rows_clean": int(len(self.df)),
                "fields": self.report.get("fields", {}),
                "change_summary": self.report.get("change_summary", {}),
                "report_consistent": self.report_ok,
            },
            "artifacts": self.artifact_paths,
            "uncertainty": self.uncertainty,
            "changes": [f"{c['action']}:{c['field']}" for c in self.change_records[:200]],
            "notes": self.notes,
        }
        # 逐字满足 output_contract 字段
        for field in self.output_contract:
            nf = norm_name(field)
            if nf in res or field in res:
                continue
            hit = None
            for aname, apath in self.artifact_paths.items():
                if nf == norm_name(aname) or nf in norm_name(aname) or norm_name(aname) in nf:
                    hit = apath
                    break
            res[field] = hit if hit is not None else summary
        write_json(os.path.join(self.output_dir, "result.json"), res)
        # 契约自检
        missing_fields = [f for f in self.output_contract if f not in res]
        missing_fields += [f for f in ("case_id",) if f not in res]
        if missing_fields:
            self.notes.append(f"result.json 缺少契约字段: {missing_fields}")
        self.result = res
        return res

    def run(self):
        self.load_case()
        self.snapshot()
        self.load_rules()
        table = self.find_table()
        if table is None:
            self.df = None
            self.report_ok = False
            self.report = {"fields": {}, "key_report": None, "change_summary": {}}
            self.notes.append("未找到可解析的数据表文件。")
            self._emit_failed()
            return
        df, meta = self.read_table(table)
        log(f"table read: {meta}", self.run_log)
        df = self.clean(df)
        self.emit()
        self.result()
        log(f"done. status={self.result['status']}", self.run_log)

    def _emit_failed(self):
        # 无表可清洗：写诚实的部分结果
        res = {"case_id": self.case_id, "status": "failed",
               "input": {"case_json": os.path.join(self.input_dir, "case.json"),
                         "raw_manifest": "raw_manifest.json", "materials": self.materials},
               "output_contract": self.output_contract, "summary": {},
               "artifacts": {}, "uncertainty": self.uncertainty, "changes": [], "notes": self.notes}
        for field in self.output_contract:
            res.setdefault(field, None)
        write_json(os.path.join(self.output_dir, "result.json"), res)
        with open(os.path.join(self.output_dir, "quality_report.md"), "w", encoding="utf-8") as f:
            f.write(f"# 数据质量报告：{self.case_id}\n\n- 状态：failed\n- 说明：{self.notes}\n")
        self.result = res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--rules", default=None)
    a = ap.parse_args()
    try:
        r = CaseRunner(a.input, a.work, a.output, a.rules)
        r.run()
        print(json.dumps({"case_id": r.case_id, "status": r.result.get("status"),
                          "report_consistent": getattr(r, "report_ok", None),
                          "n_changes": len(r.change_records)}, ensure_ascii=False))
        sys.exit(0 if r.result.get("status") != "failed" else 2)
    except Exception as e:
        # 失败也尽量写一份诚实结果，不静默
        try:
            out = a.output
            os.makedirs(out, exist_ok=True)
            err = {"case_id": "UNKNOWN", "status": "failed",
                   "notes": [f"pipeline exception: {e}"],
                   "traceback": traceback.format_exc()[-4000:],
                   "output_contract": []}
            write_json(os.path.join(out, "result.json"), err)
        except Exception:
            pass
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
