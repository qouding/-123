#!/usr/bin/env bash
# Generate a real synthetic interface demonstration. Not a formal case answer.
set -euo pipefail
EXAMPLES_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
SKILL_DIR="$(CDPATH= cd -- "$EXAMPLES_DIR/.." && pwd)"
OUT="${1:-$(mktemp -d /tmp/visualization-demo.XXXXXX)}"
WORK="${2:-${OUT}-work}"
mkdir -p "$OUT" "$WORK"
PYTHONDONTWRITEBYTECODE=1 python3 "$SKILL_DIR/scripts/run_case.py" \
  --case "$EXAMPLES_DIR/case.json" --plan "$EXAMPLES_DIR/case_plan.synthetic.json" \
  --output "$OUT" --work "$WORK"
printf 'Synthetic demo written to %s\n' "$OUT"
printf 'Visual review remains pending; inspect figure_comparison.png before marking the plan passed.\n'
