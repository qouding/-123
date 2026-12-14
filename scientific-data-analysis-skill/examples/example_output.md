# Example call and illustrative output

> **This is an illustrative example only.** Values below are placeholders on a
> synthetic 3-group dataset, not the result of any official fixed case. Do not
> reuse these numbers as answers.

## Call

```bash
python3 scripts/run_analysis.py --config examples/example_config.json
```

The script prints a one-line status and writes, under `output_dir`:

```
output_dir/
├── analysis_summary.json   # machine-readable results (provenance, cleaning, stats, figures)
├── report.md               # human-readable report, numbers written from the same run
├── result_draft.json       # pre-filled result.json envelope (case_id placeholder + full evidence)
├── cleaned_data.csv        # data after the documented cleaning steps
└── figures/                # histograms, box/scatter plots, correlation heatmap
```

## Illustrative excerpt of `analysis_summary.json`

```json
{
  "status": "ok",
  "source": {"type": "csv", "path": "/input/data.csv",
             "sha256": "0123...abcd (placeholder)"},
  "shape": {"rows": 150, "columns": 5},
  "cleaning": {
    "missing": {},
    "duplicates": {"duplicate_rows": 2, "duplicate_groups": 1,
                   "excess_duplicate_rows": 1},
    "outliers": {"value": {"count": 3, "rule": "outside [1.0, 9.0] (1.5*IQR)"}}
  },
  "statistics": {
    "target": "group",
    "groups": ["A", "B", "C"],
    "per_feature": [
      {
        "feature": "value",
        "test": {"name": "one-way ANOVA", "statistic": 42.7, "p": 1.2e-18},
        "effect_size": {"name": "eta-squared (ANOVA)", "value": 0.44},
        "posthoc": {
          "correction": "Bonferroni", "n_comparisons": 3,
          "alpha_adjusted": 0.0167,
          "pairs": [
            {"groups": ["A", "B"], "method": "Welch t-test", "p": 1.1e-10,
             "p_bonferroni": 3.3e-10, "significant_after_bonferroni": true}
          ]
        },
        "group_means": {"A": 5.1, "B": 5.9, "C": 6.6},
        "group_mean_95ci": {"A": {"low": 4.9, "high": 5.3, "ci_level": 0.95}}
      }
    ]
  },
  "queries": [],
  "report": "report.md",
  "result_draft": "result_draft.json"
}
```

The script also writes `result_draft.json` with the full envelope
(`inputs`/`cleaning`/`results`/`evidence`/`change_records`/`uncertainty`/
`anomalies`). Copy it to `result.json`, set `case_id`, and merge in the case's
`output_contract` fields, then run both `scripts/validate_result.py` and
`scripts/verify_delivery.py`. When `task.queries` is non-empty, also retain the
executed `queries/*.sql` and result `queries/*.csv` (or explicit failure records).
