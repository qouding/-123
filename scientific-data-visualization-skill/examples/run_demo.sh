#!/usr/bin/env bash
# Generate a real synthetic interface demonstration. Not a formal case answer.
set -euo pipefail
EXAMPLES_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
SKILL_DIR="$(CDPATH= cd -- "$EXAMPLES_DIR/.." && pwd)"
OUT="${1:-/tmp/visualization-demo}"
mkdir -p "$OUT/evidence"

python3 "$SKILL_DIR/scripts/contract.py" init \
  --case "$EXAMPLES_DIR/case.json" --out "$OUT/result.json"
python3 "$SKILL_DIR/scripts/data_audit.py" \
  --input "$EXAMPLES_DIR/material/synthetic-data.csv" \
  --out "$OUT/evidence/audit.json" --cleaned "$OUT/analysis_table.csv" \
  --changelog "$OUT/evidence/change-log.csv"
python3 "$SKILL_DIR/scripts/stats_helper.py" summarize \
  --data "$OUT/analysis_table.csv" --column yield_pct --group run --test none \
  --out "$OUT/evidence/stats.json"
python3 "$SKILL_DIR/scripts/render_figure.py" \
  --data "$OUT/analysis_table.csv" --kind bar --x run --y yield_pct \
  --y-label "Yield" --y-unit "%" --error sd \
  --source-label "synthetic-data.csv" --out "$OUT/figure_comparison"
python3 - "$OUT/analysis_table.csv" "$OUT/findings.csv" <<'PY'
import pandas as pd
import sys
frame = pd.read_csv(sys.argv[1])
summary = (frame.groupby("run")["yield_pct"]
           .agg(n="count", mean_yield_pct="mean", sd_yield_pct="std")
           .reset_index())
summary = summary.round({"mean_yield_pct": 6, "sd_yield_pct": 6})
summary.to_csv(sys.argv[2], index=False)
PY
cp "$EXAMPLES_DIR/sample-output/result.example.json" "$OUT/result.json"
python3 "$SKILL_DIR/scripts/contract.py" verify \
  --case "$EXAMPLES_DIR/case.json" --result "$OUT/result.json" --output-dir "$OUT"
printf 'Synthetic demo written to %s\n' "$OUT"
