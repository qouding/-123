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
| `scripts/prepare_case.py` | Case/SQLite/contract inventory, conservative config and early partial result. |
| `scripts/run_analysis.py` | Deterministic analysis + read-only SQL; writes query files and `result_draft.json`. |
| `scripts/validate_result.py` | Fail-closed contract and field-type checker for `result.json`. |
| `scripts/verify_delivery.py` | Evidence, source hash, row count and report-backfill consistency checks. |
| `templates/report_template.md` | Fallback report skeleton. |
| `templates/result_template.json` | Fallback `result.json` skeleton. |
| `examples/` | Minimal call example + illustrative output (marked as example). |
| `tests/self_test.py` | 20 deterministic synthetic analysis/workflow checks (not benchmark answers). |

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
python3 scripts/validate_result.py --result ./analysis/result.json \
    --required ./required_fields.json
python3 scripts/verify_delivery.py --output-dir ./analysis

# In a Harbor case, initialize inputs/contract/config before editing the config:
python3 scripts/prepare_case.py --case /input/case.json --task /input/task.md \
    --input-root /input --work /app/work --output /app/output
```

`run_analysis.py` writes `analysis_summary.json` (machine-readable), `report.md`
(numbers written from the same run), `cleaned_data.csv`, `figures/*.png`, a copy
of the executed script, and `result_draft.json` under `output_dir`. For a Harbor
case, set `output_dir` to `/app/output`; then copy only `result_draft.json` to
`result.json` and all relative evidence paths remain resolvable. CSV delimiter
sniffing supports comma/tab/semicolon/pipe; SQLite input records all tables and
can extract a companion dictionary/schema table. `task.queries` entries retain
exact SQL, result CSV, row counts, query hash and honest failure status. Database
connections are read-only with `PRAGMA query_only=ON`; writes inside `WITH` are
also blocked. Rejected or failed queries make the analysis status partial.

`prepare_case.py` inventories files and SQLite columns, emits a conservative
config and raw contract, and writes an early partial result using the actual
case ID. It preserves an existing result on repeat initialization.

`verify_delivery.py` checks evidence presence/containment, source hashes,
cleaned/query CSV row counts, saved SQL, status/task consistency and R² report
backfill. It does not replace contract validation or prove every calculation.

`validate_result.py` fails closed if no usable contract is supplied, checks the
actual `case_id`, recursively checks JSON-Schema `required` paths and basic
field types. Run the implementation checks with:

```bash
python3 tests/self_test.py
```

The 20 checks use synthetic inputs; they test the implementation only, not the
official fixed cases or the official score.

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
