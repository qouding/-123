# -*- coding: utf-8 -*-
"""科研数据清洗工具库 (sci_clean)。

自包含、可导入的清洗原语，配合 SKILL.md 使用。设计目标：
- 缺失值先分类、不填补；
- 异常值只标记、不自动删除；
- 重复记录按真实主键 + 近似键归一化；
- 格式/单位转换可逆、保留精度、留映射；
- 编码乱码修复后可用数据字典验证；
- 质量报告数字可由清洗表复算。

依赖：pandas 与 numpy（科学 Python 环境默认安装）。编码修复、单位换算、缺失
分类等核心函数不依赖 pandas，可直接单测。
"""

from __future__ import annotations

import hashlib
import io
import math
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

try:  # 表格操作依赖 pandas；缺失时不加载表格函数
    import numpy as np
    import pandas as pd
    _HAS_PANDAS = True
except Exception:  # pragma: no cover
    np = None
    pd = None
    _HAS_PANDAS = False


# ---------------------------------------------------------------------------
# 1. 编码嗅探与文件读取
# ---------------------------------------------------------------------------

_ENCODINGS = ["utf-8-sig", "utf-8", "gb18030", "gbk", "latin-1", "cp1252"]


def sniff_encoding(raw: bytes) -> str:
    """在候选编码里选一个能"干净"解码的编码。

    优先 utf-8-sig（去 BOM）再 utf-8，再 gb18030/gbk（中文），最后 latin-1/cp1252。
    判定"干净"= 不抛 UnicodeDecodeError 且不出现替换符 U+FFFD。

    注意：文本里可能含有"已被上游误解码"的 mojibake（如 Î¼g），这些字符本身是合法
    UTF-8，应先在 UTF-8 下解码、再用 repair_mojibake() 做文本级修复；因此这里
    不因存在 mojibake 序列而拒绝 UTF-8。
    """
    for enc in _ENCODINGS:
        try:
            text = raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
        if "\ufffd" in text:
            continue
        return enc
    # 兜底：gb18030 几乎能解码任意字节序列；再兜底 latin-1（无损字节映射）
    for enc in ("gb18030", "latin-1"):
        try:
            return enc
        except LookupError:
            continue
    return "latin-1"


def sniff_delimiter(sample_text: str) -> str:
    """在常见分隔符里选出最一致的一个。返回分隔符字符。"""
    delimiters = [",", ";", "\t", "|"]
    best, best_score = ",", -1
    for d in delimiters:
        lines = [ln for ln in sample_text.splitlines() if ln.strip()]
        if len(lines) < 2:
            continue
        counts = [ln.count(d) for ln in lines]
        # 每行分隔符数一致且 > 0 时得分最高
        if counts and len(set(counts)) == 1 and counts[0] > 0:
            return d
        score = min(counts) if counts else 0
        if score > best_score:
            best, best_score = d, score
    return best


def read_table(path: str, **kwargs):
    """读取表格文件，返回 (DataFrame, meta)。

    meta 含 encoding、delimiter、n_rows、n_cols、sha256、raw_header。
    kwargs 透传给 pandas.read_csv（如 header=0）。
    """
    if not _HAS_PANDAS:
        raise RuntimeError("pandas 不可用，无法读取表格；请安装 pandas/numpy。")
    with open(path, "rb") as f:
        raw = f.read()
    enc = sniff_encoding(raw)
    text = raw.decode(enc, errors="replace")
    text = text.lstrip("\ufeff")
    delim = sniff_delimiter(text[:200000])
    df = pd.read_csv(
        io.StringIO(text),
        sep=delim,
        encoding="utf-8",
        **kwargs,
    )
    meta = {
        "path": path,
        "encoding": enc,
        "delimiter": delim,
        "n_rows": int(len(df)),
        "n_cols": int(df.shape[1]),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "raw_header": list(df.columns),
        "read_at": _now_iso(),
    }
    return df, meta


# ---------------------------------------------------------------------------
# 2. 乱码修复
# ---------------------------------------------------------------------------

# 常见 mojibake：UTF-8 字节被按 Latin-1/Windows-1252 误解码后的典型序列。
_MOJIBAKE_MAP = {
    "Ã¼": "ü", "Ãœ": "Ü", "Ã¤": "ä", "Ã„": "Ä", "Ã¶": "ö", "Ã–": "Ö",
    "ÃŸ": "ß", "Ã©": "é", "Ã¨": "è", "Ãª": "ê", "Ã«": "ë", "Ã®": "î",
    "Ã¯": "ï", "Ã´": "ô", "Ã»": "û", "Ã§": "ç", "Ã±": "ñ",
    "Ã¥": "å", "Ã…": "Å",
    "Î¼": "μ", "Î±": "α", "Î²": "β", "Î³": "γ", "Î´": "δ",
    "Î¼g": "μg", "Î¼L": "μL", "Î¼m": "μm",
    "â‰¤": "≤", "â‰¥": "≥", "â‰ ": "≠", "â‰ˆ": "≈",
    "Â°": "°", "Â±": "±", "Âµ": "µ", "Â²": "²", "Â³": "³",
    "â€“": "–", "â€”": "—", "â€˜": "'", "â€™": "'", "â€œ": '"', "â€": '"',
    "Ã—": "×", "Ã·": "÷", "âˆ'": "−", "âˆ†": "Δ", "âˆ¼": "∼",
    "Â ": " ", "Ã ": " ",
    "æµ‹": "测",  # GBK→UTF-8 常见错解片段（示例）
}

# 全角字符 → 半角（用于主键归一、数值规范化）
_FULLWIDTH_MAP = {chr(0xFF01 + i): chr(0x21 + i) for i in range(94)}
_FULLWIDTH_MAP.update({"　": " ", "。": ".", "，": ",", "；": ";", "：": ":", "（": "(", "）": ")"})


def _looks_mojibake(text: str) -> bool:
    return any(seq in text for seq in _MOJIBAKE_MAP)


def repair_mojibake(text):
    """修复常见 mojibake；输入为 None 时原样返回 None。返回修复后的字符串。"""
    if text is None:
        return None
    s = str(text)
    # 顺序：先修复长序列（如 Î¼g），再修复短序列
    for seq in sorted(_MOJIBAKE_MAP, key=len, reverse=True):
        s = s.replace(seq, _MOJIBAKE_MAP[seq])
    return s


def repair_mojibake_df(df):
    """对 DataFrame 所有 object 列做乱码修复，返回新 DataFrame（不原地改）。"""
    if not _HAS_PANDAS:
        return df
    out = df.copy()
    for col in out.columns:
        if out[col].dtype == object:
            out[col] = out[col].map(repair_mojibake)
    return out


def fullwidth_to_halfwidth(text):
    """全角字符转半角；None 原样返回。用于键/数值规范化。"""
    if text is None:
        return None
    return "".join(_FULLWIDTH_MAP.get(ch, ch) for ch in str(text))


# ---------------------------------------------------------------------------
# 3. 缺失值分类
# ---------------------------------------------------------------------------

_MISSING_TOKENS = {
    "not_detected": ["未检出", "未检测", "未测得", "未测出", "not detected", "nd", "n.d.", "n/d"],
    "below_limit": ["低于检出限", "低于检测限", "低于检出下限", "below lod", "below limit", "<lod", "<loq", "低于定量限"],
    "missing": ["", " ", "na", "n/a", "nan", "null", "none", "-", "—", "·", "..", "#n/a", "#na", "<na>", "-999", "-9999", "-99999", "missing"],
}


def classify_value(value):
    """把单元格分类为 (kind, normalized)。

    kind ∈ {missing_kind, value}；对缺失类返回其具体类别 + None；
    对数值 0 返回 ('value', '0') 且标记 is_true_zero。
    对 '<0.01' 之类低于检出限返回 below_limit。
    """
    if value is None:
        return ("missing", "missing")
    if isinstance(value, float) and (math.isnan(value) if isinstance(value, float) else False):
        return ("missing", "missing")
    if isinstance(value, (int, float)):
        return ("value", value)
    s = str(value)
    t = s.strip().lower()
    if t == "":
        return ("missing", "missing")
    # 低于检出限：含 '<' 且后接数字或 LOD/LOQ
    if t.startswith("<"):
        return ("below_limit", t)
    if t in _MISSING_TOKENS["not_detected"]:
        return ("not_detected", None)
    if t in _MISSING_TOKENS["below_limit"]:
        return ("below_limit", None)
    if t in _MISSING_TOKENS["missing"]:
        return ("missing", None)
    # 数值 0 是真实值
    try:
        n = Decimal(fullwidth_to_halfwidth(t).replace(",", "").replace(" ", ""))
        if n == 0:
            return ("value", n)
        return ("value", n)
    except (InvalidOperation, ValueError):
        pass
    return ("value", s)


def missing_kind(value):
    """返回缺失类别（非缺失返回 None）。"""
    kind, _ = classify_value(value)
    return kind if kind in ("missing", "not_detected", "below_limit") else None


# ---------------------------------------------------------------------------
# 4. 数值规范化（保留精度）
# ---------------------------------------------------------------------------

_NUM_RE = re.compile(r"^[<≤>≥\s]*([+-]?[\d,\s]*)(?:\.(\d+))?(?:[eE]([+-]?\d+))?\s*(.*)$")


def normalize_number(value):
    """把含单位的文本解析为规范数值字符串，保留精度。

    返回 dict：{canonical, value(Decimal|None), unit, sign, is_zero}。
    处理科学计数法、千分位、全角数字、'<'/'≤' 前缀。无法解析时返回 None。
    """
    if value is None:
        return None
    if isinstance(value, (int, float)):
        d = Decimal(str(value))
        return {"canonical": str(d), "value": d, "unit": "", "sign": "", "is_zero": d == 0}
    s = fullwidth_to_halfwidth(str(value)).strip()
    prefix = ""
    m = re.match(r"^(<|≤|>|≥)\s*(.*)$", s)
    if m:
        prefix, s = m.group(1), m.group(2).strip()
    m = _NUM_RE.match(s)
    if not m:
        return None
    int_part = m.group(1) or ""
    frac_part = m.group(2)
    exp_part = m.group(3)
    unit = m.group(4).strip()
    int_digits = re.sub(r"[\s,]", "", int_part)
    # 必须至少有一个数字（"P01"、"day0"、"x" 之类不是数值）
    if not int_digits and frac_part is None:
        return None
    if not int_digits:
        int_digits = "0"
    num_str = int_digits
    if frac_part is not None:
        num_str += "." + frac_part
    try:
        d = Decimal(num_str)
        if exp_part:
            d = d.scaleb(int(exp_part))
    except (InvalidOperation, ValueError):
        return None
    return {
        "canonical": str(d),
        "value": d,
        "unit": unit,
        "sign": prefix,
        "is_zero": d == 0,
    }


# ---------------------------------------------------------------------------
# 5. 单位换算（可逆，留映射）
# ---------------------------------------------------------------------------

# 到基准单位的因子；同一量纲内互转 = from→base→to。
# 键为规范化后的小写单位（质量/体积/长度为单量纲；浓度为"质量/体积"或"摩尔/体积"）。
# 用户可自行扩展；换算记录映射表保证可逆。
_UNIT_FACTORS = {
    # 质量（基准 kg）
    "kg": 1.0, "g": 1e-3, "mg": 1e-6, "μg": 1e-9, "ng": 1e-12, "pg": 1e-15,
    # 体积（基准 L）
    "l": 1.0, "ml": 1e-3, "μl": 1e-6,
    # 长度（基准 m）
    "m": 1.0, "cm": 1e-2, "mm": 1e-3, "μm": 1e-6, "nm": 1e-9,
    # 浓度 质量/体积（基准 g/L）
    "g/l": 1.0, "mg/l": 1e-3, "mg/ml": 1.0,
    "μg/ml": 1e-3, "μg/l": 1e-6, "ng/ml": 1e-6,
    # 摩尔浓度（基准 mol/L）
    "mol/l": 1.0, "mmol/l": 1e-3, "μmol/l": 1e-6, "nmol/l": 1e-9,
}

# 希腊字母/常见写法别名 → 规范化 token（在整串上做替换）。
_UNIT_ALIASES = {
    "µg": "μg", "ug": "μg",
    "µl": "μl", "ul": "μl",
    "µm": "μm", "um": "μm",
    "µmol": "μmol", "umol": "μmol",
    "microl": "μl", "micron": "μm",
}


def _norm_unit(unit: str):
    """单位归一：去空白、去括号、全角→半角、别名映射、统一小写。

    返回规范化单位（键与 _UNIT_FACTORS 一致），未知则原样返回小写。
    """
    u = fullwidth_to_halfwidth(str(unit)).strip().strip("()[]（）[]").replace(" ", "")
    u = u.replace("∕", "/").replace("／", "/")
    for alias, canon in _UNIT_ALIASES.items():
        u = u.replace(alias, canon)
    return u.lower()


def convert_unit(value, from_unit: str, to_unit: str):
    """把数值 value 从 from_unit 换算到 to_unit。

    返回 dict：{value, from_unit, to_unit, factor, canonical, ok}。
    ok=False 表示单位未注册或不可换算，调用方应保留原值并标 unresolved_unit。
    因子用 Decimal 保证精度；换算后按有效位规范化由调用方决定。
    """
    fu = _norm_unit(from_unit)
    tu = _norm_unit(to_unit)
    if fu not in _UNIT_FACTORS or tu not in _UNIT_FACTORS:
        return {"value": value, "from_unit": fu, "to_unit": tu, "factor": None, "canonical": None, "ok": False}
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return {"value": value, "from_unit": fu, "to_unit": tu, "factor": None, "canonical": None, "ok": False}
    base = d * Decimal(str(_UNIT_FACTORS[fu]))
    factor = Decimal(str(_UNIT_FACTORS[fu])) / Decimal(str(_UNIT_FACTORS[tu]))
    converted = base / Decimal(str(_UNIT_FACTORS[tu]))
    return {"value": d, "from_unit": fu, "to_unit": tu, "factor": str(factor),
            "converted": converted, "canonical": str(converted), "ok": True}


# ---------------------------------------------------------------------------
# 6. 重复记录（主键归一 + 分组）
# ---------------------------------------------------------------------------

def normalize_key(value):
    """主键归一化：去空白、大小写统一、全角→半角、去单位写法差异的明显空格。"""
    if value is None:
        return ""
    s = fullwidth_to_halfwidth(str(value))
    s = s.strip().lower()
    s = re.sub(r"\s+", " ", s)  # 连续空白折叠为一个空格
    return s


def find_duplicate_groups(df, key_cols, keep="first"):
    """按（归一化后的）主键找重复组，返回 (df_out, groups, kept, dropped)。

    - df_out：加 _key_norm 列并排序的副本。
    - groups：list[dict]，每个重复组含 normalized key、成员行索引、冲突字段。
    - kept/dropped：保留/删除的原始行索引集合。
    - keep ∈ {first, last}（默认 first，保留先出现者）。
    """
    if not _HAS_PANDAS:
        raise RuntimeError("pandas 不可用。")
    out = df.copy()
    norm_cols = []
    for c in key_cols:
        nc = f"__key_norm_{c}"
        out[nc] = out[c].map(normalize_key)
        norm_cols.append(nc)
    out["__key_norm"] = out[norm_cols].agg(" | ".join, axis=1)
    groups = []
    kept, dropped = set(), set()
    for key, idxs in out.groupby("__key_norm").groups.items():
        if key.strip() == "" or len(idxs) <= 1:
            continue
        idxs = list(idxs)
        order = idxs if keep == "first" else idxs[::-1]
        keep_idx = order[0]
        kept.add(keep_idx)
        for i in order[1:]:
            dropped.add(i)
        # 冲突字段：组内取值不一致的列
        conflict_cols = [c for c in df.columns if df.loc[idxs, c].nunique(dropna=False) > 1]
        groups.append({"key": key, "members": idxs, "keep": keep_idx, "conflicts": conflict_cols})
    # 非重复行默认保留
    for i in out.index:
        if i not in kept and i not in dropped:
            kept.add(i)
    # 真正只保留 kept 行（保持原始行顺序），再删掉归一化辅助列
    out = out.loc[sorted(kept, key=lambda i: list(out.index).index(i))]
    out = out.drop(columns=norm_cols + ["__key_norm"])
    return out, groups, kept, dropped


# ---------------------------------------------------------------------------
# 7. 变更日志
# ---------------------------------------------------------------------------

_CHANGE_COLUMNS = [
    "record_id", "field", "rule_id", "action", "original", "result",
    "evidence", "reason", "timestamp",
]


def change_record(record_id, field, rule_id, action, original, result, evidence="", reason=""):
    """构造一条变更记录。original/result 用 repr 字符串保存，避免类型/精度丢失。"""
    return {
        "record_id": str(record_id),
        "field": str(field),
        "rule_id": str(rule_id),
        "action": str(action),
        "original": repr(original),
        "result": repr(result),
        "evidence": str(evidence),
        "reason": str(reason),
        "timestamp": _now_iso(),
    }


def change_log_df(records):
    """把变更记录列表转成 DataFrame（无 pandas 时返回 list）。"""
    if not _HAS_PANDAS:
        return records
    return pd.DataFrame(records, columns=_CHANGE_COLUMNS)


# ---------------------------------------------------------------------------
# 8. 质量报告与自检
# ---------------------------------------------------------------------------

def field_report(df, change_records=None, key_cols=None, qc_limits=None):
    """生成字段级问题清单（可由清洗表复算）。

    - df：清洗后 DataFrame。
    - change_records：变更记录列表（用于统计转换/修复/去重/剔除条数）。
    - key_cols：主键列，用于报告"主键唯一性"。
    - qc_limits：{field: (lo, hi)} 或 {field: {"lo":.., "hi":..}}，用于报告越界数。

    返回 dict：{fields: {...}, change_summary: {...}}，所有计数基于 df 或 change_records。
    """
    if not _HAS_PANDAS:
        raise RuntimeError("pandas 不可用。")
    fields = {}
    for col in df.columns:
        total = int(len(df))
        kinds = {"missing": 0, "not_detected": 0, "below_limit": 0}
        anomalies = 0
        for v in df[col]:
            k = missing_kind(v)
            if k in kinds:
                kinds[k] += 1
        out_of_range = 0
        if qc_limits and col in qc_limits:
            lim = qc_limits[col]
            if isinstance(lim, dict):
                lo, hi = lim.get("lo"), lim.get("hi")
            else:
                lo, hi = lim[0], lim[1]
            lo = _to_decimal(lo)
            hi = _to_decimal(hi)
            for v in df[col]:
                n = normalize_number(v)
                if n and n["value"] is not None and not n["sign"]:
                    if (lo is not None and n["value"] < lo) or (hi is not None and n["value"] > hi):
                        out_of_range += 1
        fields[col] = {
            "total": total,
            "missing": kinds["missing"],
            "not_detected": kinds["not_detected"],
            "below_limit": kinds["below_limit"],
            "missing_total": sum(kinds.values()),
            "missing_rate": round(sum(kinds.values()) / total, 6) if total else None,
            "out_of_range": out_of_range,
            "n_unique": int(df[col].nunique(dropna=False)),
        }
    key_report = None
    if key_cols and _HAS_PANDAS:
        _, groups, kept, dropped = find_duplicate_groups(df, key_cols)
        key_report = {
            "n_duplicate_groups": len(groups),
            "n_rows_dropped": len(dropped),
            "key_unique_after": len(groups) == 0,
        }
    change_summary = {}
    if change_records:
        for r in change_records:
            a = r["action"]
            change_summary[a] = change_summary.get(a, 0) + 1
    return {"fields": fields, "key_report": key_report, "change_summary": change_summary}


def assert_report_consistent(report, df, key_cols=None, qc_limits=None):
    """自检：用清洗表重新计算字段计数，与 report['fields'] 比对。

    返回 (ok, mismatches)。mismatches 列出不一致字段与差异。
    qc_limits 必须与生成 report 时一致，否则越界数无法复算。
    """
    if not _HAS_PANDAS:
        return (False, [("pandas_unavailable", None, None)])
    recomputed = field_report(df, key_cols=key_cols, qc_limits=qc_limits)
    mismatches = []
    for col, got in recomputed["fields"].items():
        want = report["fields"].get(col)
        if want is None:
            mismatches.append((col, "missing_in_report", got))
            continue
        for metric in ("missing", "not_detected", "below_limit", "out_of_range"):
            if want.get(metric) != got[metric]:
                mismatches.append((col, metric, (want.get(metric), got[metric])))
    return (len(mismatches) == 0, mismatches)


# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------

def _to_decimal(x):
    """把 None/int/float/str 转为 Decimal；无法转换返回 None。"""
    if x is None:
        return None
    try:
        return Decimal(str(x))
    except (InvalidOperation, ValueError):
        return None


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_file(path: str) -> str:
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()
