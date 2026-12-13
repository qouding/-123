# scientific-data-analysis

A reusable Skill for **multi-step scientific data analysis on tabular data**:
import → field alignment → cleaning/anomaly handling → assumption-checked
statistics → visualization → a verifiable report, with a completeness check on
the final `result.json`.

The core idea: a result is only usable if every number, rule and change traces
back to the input data and to the code that produced it. Cleaning defaults to
*report-only* (no silent drops); statistical tests are selected from explicit
assumption checks; the final result is validated against the case's
`output_contract` before it is shipped.

## Contents

| Path | Purpose |
|---|---|
| `SKILL.md` | The skill itself (pipeline, rules, failure handling, checklist). |
| `scripts/run_analysis.py` | Deterministic analysis pipeline (CSV / SQLite); also writes `result_draft.json`. |
| `scripts/validate_result.py` | Completeness checker for `result.json`. |
| `templates/report_template.md` | Fallback report skeleton. |
| `templates/result_template.json` | Fallback `result.json` skeleton. |
| `examples/` | Minimal call example + illustrative output (marked as example). |

## Requirements

- Python 3.9+, with `numpy`, `pandas`, `scipy`, `matplotlib`, `seaborn`.
- No `scikit-learn` required. SQLite support uses the standard library.
- Runs on Linux; figures use the `Agg` backend (no display needed).

## Quick start

```bash
# 1. Write a config describing the input and task.
cat > config.json <<'EOF'
{
  "input": {"path": "/path/to/data.csv", "type": "auto", "table": null},
  "task": {"type": "classification", "target": "species", "id_columns": []},
  "cleaning": {"drop_duplicates": false, "missing_policy": "report",
               "outlier_method": "iqr", "outlier_threshold": 1.5,
               "outlier_policy": "report"},
  "output_dir": "./analysis"
}
EOF

# 2. Run the pipeline.
python3 scripts/run_analysis.py --config config.json

# 3. Build result.json from result_draft.json (set case_id, merge the case's
#    output_contract fields), then check it.
python3 scripts/validate_result.py --result /app/output/result.json \
    --required ./required_fields.json
```

`run_analysis.py` writes `analysis_summary.json` (machine-readable), `report.md`
(numbers written from the same run), `cleaned_data.csv`, `figures/*.png`, and
`result_draft.json` (a pre-filled `result.json` envelope) under `output_dir`.

## When it applies / when it does not

Applies to: tabular scientific data — cleaning, group comparison, correlation,
OLS regression, basic classification, descriptive statistics, figures, and a
traceable report, including SQLite inputs.

Does not cover: deep-learning pipelines, specialized time-series/forecasting
models, geospatial or image data (unless tabularized), or causal inference
beyond the stated statistical models. Those parts are completed as far as
possible and the out-of-scope remainder is stated explicitly.

## Maintenance

- The scripts are deterministic (fixed behaviors, stable output schema) and
  deliberately avoid `sklearn` to minimize dependency drift.
- Every failure path records an entry in the change log instead of aborting.
- See `SKILL.md` for the full methodology, statistical test-selection rules,
  chart-selection rules, and the contract-compliance loop.
