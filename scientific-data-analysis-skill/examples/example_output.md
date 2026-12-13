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
    "duplicates": {"duplicate_rows": 2, "duplicate_groups": 1},
    "outliers": {"value": {"count": 3, "rule": "outside [1.0, 9.0] (1.5*IQR)"}}
  },
  "change_log": [
    {"step": "duplicates", "rule": "exact duplicate rows, keep='first'",
     "impact": {"duplicate_rows": 2, "duplicate_groups": 1}},
    {"step": "cleaning_summary", "rows_before": 150, "rows_after": 150,
     "rows_removed": 0}
  ],
  "statistics": {
    "target": "group",
    "groups": ["A", "B", "C"],
    "per_feature": [
      {"feature": "value", "test": {"name": "one-way ANOVA",
        "statistic": 42.7, "p": 1.2e-18},
       "group_means": {"A": 5.1, "B": 5.9, "C": 6.6}}
    ]
  },
  "report": "report.md"
}
```

The exact schema of the script's `analysis_summary.json` and `report.md` is
documented inside `scripts/run_analysis.py`; the final `result.json` is built
from this summary by adding the case's `output_contract` fields.
