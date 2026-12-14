#!/usr/bin/env python3
"""Deterministic, publication-grade plotting from real research tables.

One invocation writes the actual figure (PDF/SVG/PNG), caption, statistics,
plot data, manifest, reproduction configuration, executable plotting wrapper,
and export QA report. No prepared answers and no network.

Supported figures: histogram, scatter, box, violin, bar, correlation heatmap.
Inputs: CSV, TSV, SQLite, Excel. All numeric exclusions are counted and reported.

Examples (interface only):
  python render_figure.py --data table.csv --kind histogram --column value \
      --x-unit MPa --out /app/output/distribution
  python render_figure.py --data table.csv --kind box --x group --y value \
      --y-unit cm --show-points --out /app/output/group_comparison
  python render_figure.py --data table.csv --kind bar --x group --y value \
      --error sd --out /app/output/group_means
  python render_figure.py --data table.csv --kind scatter --x x1 --y x2 \
      --group label --regression --out /app/output/relation
  python render_figure.py --data table.sqlite --table measurements --kind heatmap \
      --columns a,b,c --method pearson --out /app/output/correlation
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import sqlite3
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import scipy

from stats_helper import describe
from vizlib import OKABE_ITO, apply_style, read_png_geometry, save_figure

MARKERS = ["o", "s", "^", "D", "v", "P", "X", "<"]


def load_table(path: str, table: Optional[str]) -> pd.DataFrame:
    low = path.lower()
    if low.endswith((".sqlite", ".sqlite3", ".db")):
        with sqlite3.connect(path) as con:
            names = pd.read_sql_query(
                "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name", con)["name"].tolist()
            if not names:
                raise ValueError("SQLite database contains no tables")
            chosen = table or names[0]
            if chosen not in names:
                raise ValueError(f"SQLite table {chosen!r} not found; available: {names}")
            quoted = chosen.replace('"', '""')
            return pd.read_sql_query(f'SELECT * FROM "{quoted}"', con)
    if low.endswith(".csv"):
        return pd.read_csv(path)
    if low.endswith(".tsv"):
        return pd.read_csv(path, sep="\t")
    if low.endswith((".xlsx", ".xls")):
        return pd.read_excel(path)
    raise ValueError(f"unsupported input: {path}")


def sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def require_columns(df: pd.DataFrame, columns: List[Optional[str]]) -> None:
    missing = [c for c in columns if c and c not in df.columns]
    if missing:
        raise ValueError(f"columns not found: {missing}; available: {list(df.columns)}")


def axis_label(name: str, explicit: Optional[str], unit: Optional[str]) -> str:
    base = explicit or name
    return f"{base} ({unit})" if unit else base


def group_summaries(frame: pd.DataFrame, group: str, y: str) -> Dict[str, Any]:
    result: Dict[str, Any] = {}
    for name, part in frame.groupby(group, sort=True):
        result[str(name)] = describe(part[y].astype(float).tolist())
    return result


def finite_numeric(df: pd.DataFrame, numeric: List[str], group: Optional[str] = None) -> Tuple[pd.DataFrame, Dict[str, int]]:
    """Return complete numeric rows and explicit exclusion counts."""
    work = df.copy()
    counts = {
        "missing_group": int(work[group].isna().sum()) if group else 0,
        "non_numeric_or_missing": 0,
        "non_finite": 0,
    }
    if group:
        work = work[work[group].notna()]
    before = len(work)
    for col in numeric:
        work[col] = pd.to_numeric(work[col], errors="coerce")
    work = work.dropna(subset=numeric)
    counts["non_numeric_or_missing"] = before - len(work)
    finite_mask = np.ones(len(work), dtype=bool)
    for col in numeric:
        finite_mask &= np.isfinite(work[col].to_numpy(dtype=float))
    counts["non_finite"] = int((~finite_mask).sum())
    work = work.loc[finite_mask]
    work.insert(0, "source_row", work.index.astype(int))
    return work.reset_index(drop=True), counts


def add_points(ax, x_positions, values_by_group, seed: int) -> None:
    rng = np.random.default_rng(seed)
    for pos, values in zip(x_positions, values_by_group):
        if len(values) == 0:
            continue
        jitter = rng.uniform(-0.055, 0.055, size=len(values))
        ax.scatter(np.full(len(values), pos) + jitter, values, s=8, alpha=0.45,
                   color="#333333", edgecolors="none", zorder=3)


def parse_args(argv: List[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", help="JSON file containing these arguments")
    parser.add_argument("--data")
    parser.add_argument("--table")
    parser.add_argument("--kind", choices=["histogram", "scatter", "box", "violin", "bar", "heatmap"])
    parser.add_argument("--column")
    parser.add_argument("--x")
    parser.add_argument("--y")
    parser.add_argument("--group")
    parser.add_argument("--columns", help="comma-separated numeric columns for heatmap")
    parser.add_argument("--method", choices=["pearson", "spearman", "kendall"], default="pearson")
    parser.add_argument("--error", choices=["none", "sd", "sem", "ci95"], default="sd")
    parser.add_argument("--regression", action="store_true")
    parser.add_argument("--show-points", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--x-label")
    parser.add_argument("--y-label")
    parser.add_argument("--x-unit")
    parser.add_argument("--y-unit")
    parser.add_argument("--source-label")
    parser.add_argument("--out")
    parser.add_argument("--width-cm", type=float, default=8.9)
    parser.add_argument("--height-ratio", type=float, default=0.75)
    parser.add_argument("--dpi", type=int, default=300)
    parser.add_argument("--max-categories", type=int, default=12)
    parser.add_argument("--seed", type=int, default=20261213)
    args = parser.parse_args(argv)
    if args.config:
        with open(args.config, "r", encoding="utf-8") as fh:
            config = json.load(fh)
        if not isinstance(config, dict):
            raise ValueError("config must be a JSON object")
        for key, value in config.items():
            if hasattr(args, key):
                setattr(args, key, value)
    for key in ("data", "kind", "out"):
        if not getattr(args, key):
            parser.error(f"--{key} is required")
    if args.dpi < 300:
        parser.error("--dpi must be >= 300")
    if args.width_cm <= 0 or args.height_ratio <= 0:
        parser.error("figure dimensions must be positive")
    return args


def render(args: argparse.Namespace) -> Dict[str, Any]:
    df = load_table(args.data, args.table)
    input_n = len(df)
    if input_n == 0:
        raise ValueError("input table has no rows")

    apply_style(width_cm=args.width_cm)
    height_ratio = 0.95 if args.kind == "heatmap" else args.height_ratio
    fig, ax = plt.subplots(figsize=(args.width_cm / 2.54,
                                    args.width_cm * height_ratio / 2.54))
    colors = list(OKABE_ITO.values())
    stats: Dict[str, Any] = {"kind": args.kind, "input_n": int(input_n)}
    plotted_values: List[Dict[str, Any]] = []
    legend_text = "n/a"
    error_kind = "none"
    error_n = 0
    color_scale_range = "n/a"
    significance = {"test": "not_tested", "alpha": 0.05,
                    "markers": "not_tested", "effect_size": "n/a"}
    caption_detail = ""

    if args.kind == "histogram":
        column = args.column or args.y or args.x
        if not column:
            raise ValueError("histogram requires --column")
        require_columns(df, [column])
        work, excluded = finite_numeric(df, [column])
        if work.empty:
            raise ValueError("no finite numeric values to plot")
        values = work[column].to_numpy(dtype=float)
        ax.hist(values, bins="auto", color=colors[4], edgecolor="black", linewidth=0.5)
        ax.set_xlabel(axis_label(column, args.x_label, args.x_unit or args.y_unit))
        ax.set_ylabel(args.y_label or "Frequency")
        stats.update({"column": column, "summary": describe(values.tolist()), "exclusions": excluded})
        plot_data = work[["source_row", column]]
        caption_detail = f"Histogram with automatic binning; plotted n={len(values)}."

    elif args.kind == "scatter":
        if not args.x or not args.y:
            raise ValueError("scatter requires --x and --y")
        require_columns(df, [args.x, args.y, args.group])
        work, excluded = finite_numeric(df, [args.x, args.y], args.group)
        if work.empty:
            raise ValueError("no complete finite x/y rows to plot")
        if args.group:
            categories = sorted(work[args.group].astype(str).unique())
            if len(categories) > args.max_categories:
                raise ValueError(f"{len(categories)} categories exceeds --max-categories; facet or aggregate explicitly")
            for i, category in enumerate(categories):
                part = work[work[args.group].astype(str) == category]
                ax.scatter(part[args.x], part[args.y], s=18, alpha=0.8,
                           color=colors[i % len(colors)], marker=MARKERS[i % len(MARKERS)],
                           edgecolor="black", linewidth=0.25, label=category)
            ax.legend(frameon=False, title=args.group)
            legend_text = f"{args.group}: colour and marker shape"
        else:
            ax.scatter(work[args.x], work[args.y], s=18, alpha=0.8, color=colors[4],
                       edgecolor="black", linewidth=0.25)
        ax.set_xlabel(axis_label(args.x, args.x_label, args.x_unit))
        ax.set_ylabel(axis_label(args.y, args.y_label, args.y_unit))
        xvals = work[args.x].to_numpy(dtype=float)
        yvals = work[args.y].to_numpy(dtype=float)
        regression: Dict[str, Any] = {"requested": bool(args.regression)}
        if args.regression:
            if len(work) < 3 or np.unique(xvals).size < 2:
                regression["status"] = "not_computed"
                regression["reason"] = "need >=3 rows and >=2 distinct x values"
            else:
                slope, intercept = np.polyfit(xvals, yvals, 1)
                grid = np.linspace(xvals.min(), xvals.max(), 200)
                ax.plot(grid, slope * grid + intercept, color="black", linewidth=0.9,
                        label="linear fit")
                regression.update({"status": "computed", "slope": float(slope),
                                   "intercept": float(intercept)})
                if args.group:
                    ax.legend(frameon=False, title=args.group)
                else:
                    ax.legend(frameon=False)
        if len(work) >= 3:
            correlation = work[[args.x, args.y]].corr(method="pearson").iloc[0, 1]
            stats["pearson_r"] = float(correlation)
            significance["effect_size"] = f"Pearson r={correlation:.4f} (descriptive; no inference test)"
        stats.update({"x": args.x, "y": args.y, "group": args.group,
                      "used_n": int(len(work)), "exclusions": excluded,
                      "regression": regression})
        if args.group:
            stats["groups"] = group_summaries(work, args.group, args.y)
        plot_data = work[["source_row", args.x, args.y] + ([args.group] if args.group else [])]
        caption_detail = f"Scatter plot; plotted n={len(work)}."
        if regression.get("status") == "computed":
            caption_detail += f" Linear fit: y={regression['slope']:.4g}x+{regression['intercept']:.4g}."

    elif args.kind in ("box", "violin", "bar"):
        if not args.x or not args.y:
            raise ValueError(f"{args.kind} requires --x (group) and --y (numeric value)")
        require_columns(df, [args.x, args.y])
        work, excluded = finite_numeric(df, [args.y], args.x)
        if work.empty:
            raise ValueError("no complete grouped numeric rows to plot")
        work[args.x] = work[args.x].astype(str)
        categories = sorted(work[args.x].unique())
        if len(categories) > args.max_categories:
            raise ValueError(f"{len(categories)} categories exceeds --max-categories; facet or aggregate explicitly")
        values = [work.loc[work[args.x] == category, args.y].to_numpy(dtype=float)
                  for category in categories]
        positions = np.arange(1, len(categories) + 1)
        if args.kind == "box":
            ax.boxplot(values, positions=positions, widths=0.6, showfliers=True,
                       patch_artist=True, boxprops={"facecolor": colors[3], "alpha": 0.45},
                       medianprops={"color": "black"}, whiskerprops={"linewidth": 0.7})
            if args.show_points:
                add_points(ax, positions, values, args.seed)
            caption_detail = "Box plots show median, quartiles and whiskers; points are observations."
        elif args.kind == "violin":
            ax.violinplot(values, positions=positions, widths=0.75, showmeans=False,
                          showmedians=True, showextrema=False)
            if args.show_points:
                add_points(ax, positions, values, args.seed)
            caption_detail = "Violin plots show estimated density and medians; points are observations."
        else:
            means = np.array([v.mean() for v in values])
            errors = np.zeros(len(values))
            error_kind = {"none": "none", "sd": "SD", "sem": "SEM", "ci95": "95% CI"}[args.error]
            for i, v in enumerate(values):
                if args.error == "sd":
                    errors[i] = np.std(v, ddof=1) if len(v) >= 2 else 0.0
                elif args.error == "sem":
                    errors[i] = np.std(v, ddof=1) / np.sqrt(len(v)) if len(v) >= 2 else 0.0
                elif args.error == "ci95":
                    if len(v) >= 2:
                        from scipy import stats as sps
                        errors[i] = sps.t.ppf(0.975, len(v) - 1) * np.std(v, ddof=1) / np.sqrt(len(v))
                    else:
                        errors[i] = 0.0
            ax.bar(positions, means, width=0.65, yerr=errors if args.error != "none" else None,
                   capsize=3, color=[colors[i % len(colors)] for i in range(len(values))],
                   edgecolor="black", linewidth=0.5)
            if args.show_points:
                add_points(ax, positions, values, args.seed)
            ax.axhline(0, color="black", linewidth=0.6)
            if np.all(means >= 0):
                ax.set_ylim(bottom=0)
            error_n = int(len(work))
            for category, mean_value in zip(categories, means):
                plotted_values.append({"label": f"{category} mean", "value": float(mean_value),
                                       "source_column": args.y, "group_column": args.x,
                                       "group_value": category})
            caption_detail = (f"Bars show group means; error bars show {error_kind}; "
                              f"group n={{{', '.join(f'{c}:{len(v)}' for c, v in zip(categories, values))}}}.")
        ax.set_xticks(positions)
        ax.set_xticklabels(categories, rotation=30 if max(map(len, categories)) > 10 else 0,
                           ha="right" if max(map(len, categories)) > 10 else "center")
        ax.set_xlabel(args.x_label or args.x)
        ax.set_ylabel(axis_label(args.y, args.y_label, args.y_unit))
        stats.update({"group": args.x, "value": args.y, "used_n": int(len(work)),
                      "exclusions": excluded, "groups": group_summaries(work, args.x, args.y),
                      "error_bar": error_kind})
        plot_data = work[["source_row", args.x, args.y]]

    else:  # heatmap
        columns = ([c.strip() for c in args.columns.split(",") if c.strip()]
                   if args.columns else df.select_dtypes(include=np.number).columns.tolist())
        if len(columns) < 2:
            raise ValueError("heatmap requires at least two numeric columns")
        if len(columns) > 12:
            raise ValueError("heatmap supports at most 12 variables; select an explicit subset")
        require_columns(df, columns)
        numeric = df[columns].apply(pd.to_numeric, errors="coerce")
        corr = numeric.corr(method=args.method)
        image = ax.imshow(corr.to_numpy(), vmin=-1, vmax=1, cmap="RdBu_r")
        ax.set_xticks(np.arange(len(columns)))
        ax.set_yticks(np.arange(len(columns)))
        ax.set_xticklabels(columns, rotation=45, ha="right")
        ax.set_yticklabels(columns)
        for i in range(len(columns)):
            for j in range(len(columns)):
                value = corr.iloc[i, j]
                if pd.notna(value):
                    ax.text(j, i, f"{value:.2f}", ha="center", va="center", fontsize=7,
                            color="black")
        cbar = fig.colorbar(image, ax=ax, fraction=0.046, pad=0.04)
        cbar.set_label(f"{args.method.capitalize()} correlation")
        color_scale_range = "-1 to 1"
        pairwise_n = {a: {b: int(numeric[[a, b]].dropna().shape[0]) for b in columns}
                      for a in columns}
        stats.update({"columns": columns, "method": args.method,
                      "correlation": corr.to_dict(), "pairwise_n": pairwise_n})
        plot_data = numeric.reset_index().rename(columns={"index": "source_row"})
        caption_detail = f"{args.method.capitalize()} correlation matrix; colour scale fixed from -1 to 1."

    used_n = int(len(plot_data))
    stats["used_n"] = used_n
    stats["excluded_n"] = int(input_n - used_n) if args.kind != "heatmap" else None
    stats["source"] = os.path.abspath(args.data)
    stats["source_sha256"] = sha256_file(args.data)
    stats["software"] = {"python": platform.python_version(), "numpy": np.__version__,
                         "pandas": pd.__version__, "matplotlib": matplotlib.__version__,
                         "scipy": scipy.__version__}
    stats["seed"] = args.seed

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    export = save_figure(fig, str(out), width_cm=args.width_cm, dpi=args.dpi)
    plt.close(fig)

    source_label = args.source_label or os.path.basename(args.data)
    caption = (f"{caption_detail} Data source: {source_label}. Input rows: {input_n}; "
               f"plotted rows: {used_n}."
               + (" No significance test was performed." if significance["test"] == "not_tested" else ""))
    out.with_suffix(".caption.txt").write_text(caption + "\n", encoding="utf-8")
    stats["caption"] = caption
    out.with_suffix(".stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2) + "\n",
                                              encoding="utf-8")
    plot_data.to_csv(out.with_suffix(".plot_data.csv"), index=False)

    manifest = {
        "case_id": args.source_label or "runtime_case",
        "chart_type": args.kind,
        "analysis_goal": {"histogram": "distribution", "scatter": "correlation",
                          "box": "comparison", "violin": "comparison",
                          "bar": "comparison", "heatmap": "correlation"}[args.kind],
        "x_label": "Variables" if args.kind == "heatmap" else (args.x_label or args.x or args.column or "Value"),
        "y_label": "Variables" if args.kind == "heatmap" else (args.y_label or args.y or args.column or "Frequency"),
        "legend": legend_text,
        "error_bar": {"kind": error_kind, "n": error_n, "declared": True},
        "significance": significance,
        "palette": {"hexes": colors, "cvd_safe": True,
                    "greyscale_note": "scatter groups also use distinct marker shapes; categorical axes are labelled"},
        "color_scale_range": color_scale_range,
        "panel_labels": ["a"],
        "caption": caption,
        "data_source": source_label,
        "export": {"width_cm": args.width_cm, "dpi": args.dpi,
                   "formats": ["pdf", "svg", "png"]},
        "plotted_values": plotted_values,
        "artifacts": {"stats": out.with_suffix(".stats.json").name,
                      "plot_data": out.with_suffix(".plot_data.csv").name,
                      "caption": out.with_suffix(".caption.txt").name},
    }
    out.with_suffix(".manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                                                  encoding="utf-8")

    config = {k: v for k, v in vars(args).items() if k != "config"}
    config["data"] = os.path.abspath(args.data)
    config["out"] = str(out)
    out.with_suffix(".reproduce.json").write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n",
                                                  encoding="utf-8")
    wrapper = f'''#!/usr/bin/env python3
"""Reproduce this figure from the recorded configuration and original input."""
import json, os, subprocess, sys
from pathlib import Path
here = Path(__file__).resolve().parent
config = here / "{out.name}.reproduce.json"
skill_dir = os.environ.get("SKILL_DIR", "/skills/weekly-skill")
subprocess.run([sys.executable, str(Path(skill_dir) / "scripts" / "render_figure.py"),
                "--config", str(config)], check=True)
'''
    out.with_suffix(".plot.py").write_text(wrapper, encoding="utf-8")

    failures: List[str] = []
    for suffix in (".pdf", ".svg", ".png", ".caption.txt", ".stats.json", ".plot_data.csv",
                   ".manifest.json", ".reproduce.json", ".plot.py"):
        path = out.with_suffix(suffix)
        if not path.is_file() or path.stat().st_size == 0:
            failures.append(f"missing/empty artifact: {path.name}")
    width_cm, height_cm, effective_dpi = read_png_geometry(str(out.with_suffix(".png")))
    if effective_dpi is None or effective_dpi < 300:
        failures.append(f"PNG effective dpi is {effective_dpi}, expected >=300")
    if width_cm is not None and width_cm > args.width_cm + 0.2:
        failures.append(f"PNG width {width_cm:.2f} cm exceeds target {args.width_cm} cm")
    qa = {"ok": not failures, "failures": failures, "png_width_cm": width_cm,
          "png_height_cm": height_cm, "effective_dpi": effective_dpi,
          "visual_review_required": True}
    out.with_suffix(".qa.json").write_text(json.dumps(qa, ensure_ascii=False, indent=2) + "\n",
                                            encoding="utf-8")
    return {"kind": args.kind, "out_base": str(out), "input_n": input_n, "used_n": used_n,
            "files": export["files"], "caption": caption, "qa": qa}


def main(argv: List[str]) -> int:
    args = parse_args(argv)
    try:
        summary = render(args)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["qa"]["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
