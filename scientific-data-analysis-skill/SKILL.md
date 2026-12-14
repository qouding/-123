---
name: scientific-data-analysis
description: >
  Use for multi-step scientific data analysis on tabular data: import raw CSV or
  SQLite tables, align and type-check fields, clean and report missing values,
  duplicates and outliers, run assumption-checked statistics (group comparison,
  correlation, regression), produce appropriate figures, and write a verifiable
  report whose numbers trace back to the data. Trigger when a task asks to
  analyze, clean, compare groups, model, visualize, or report on a dataset, or
  when a case provides /input/case.json plus data files and asks for result.json.
---

# Scientific Multi-Step Data Analysis

Turn raw tabular data into a **reproducible, verifiable** analysis report. The
output is never just a conclusion: every number, rule, figure and change must be
traceable back to the input rows and to the code that produced it.

## When to use

Apply this workflow whenever the task involves a dataset (CSV, TSV, XLSX, or a
SQLite database) and asks for any of: cleaning, field checking, descriptive
statistics, group comparison, correlation, regression/classification,
visualization, or a written report. In a Harbor/Playground case, the trigger is
usually `/input/case.json` plus one or more data files plus `task.md`.

## Runtime facts (Harbor cases)

- Original input: `/input/case.json` (case metadata, `case_id`, and the
  `output_contract`) and `/input/task.md` (the concrete task).
- Work directory: `/app/work` (create it if needed; put intermediate files there).
- Final deliverables: `/app/output/` — must contain `result.json` (all
  `output_contract` fields plus `case_id`) and any report/figures.
- Tools: scientific Python (numpy, pandas, scipy, matplotlib, seaborn,
  scikit-learn) and SQLite are available. Check `environment/resources.yaml` if
  present.
- Read the actual data files. Never reconstruct dataset content from column
  labels, dataset names, or memory of a public dataset.

## Step 0 — Read the case and the contract (do this first, always)

1. Read `/input/case.json` and `/input/task.md` completely.
2. Record `case_id` (from `case.json`).
3. Find the `output_contract` (a field in `case.json`, or a document referenced
   by it). List every field it requires, its type, and which are required vs
   optional. If the contract is absent, use the default envelope in "Output"
   below and say so.
4. Identify: input file(s) and format, the target/response variable if any, any
   `id` columns to exclude, units, and any explicit cleaning or analysis
   instructions from the task.
5. If the task is ambiguous (target column, grouping, hypothesis), write down
   your interpretation in the report and mark it as an assumption — do not guess
   silently.

## The pipeline (execute in order; record each step)

For every step, keep a **change log / rule table** with: step name, the rule or
method used, inputs → outputs, row/column impact, and status (ok / note /
failed). This becomes the `change_records` in the final output.

### 1. Import & provenance

- Read the **data dictionary / field semantics first** if the case provides one
  (a companion table, a schema file, or field descriptions in `task.md`); use it
  to interpret column meanings and units. Do not invent units.
- Load the data. For CSV try `utf-8` first, then common fallbacks; for SQLite
  list all tables (`sqlite_master`) with their row counts, pick the **data**
  table (the largest non-dictionary table unless the task names one), and read
  any companion **dictionary/schema table** separately into a field dictionary.
- Record: absolute path, file SHA-256, row×column shape, column names, inferred
  dtypes, and the chosen table (when SQLite). Strip whitespace from column names.
- Note any field-name inconsistencies (spaces, case, units embedded in names),
  any all-null/constant columns, and any table you did not read and why.

### 2. Field alignment

- Classify each column: numeric, categorical, datetime, id, or target.
- Verify the target exists (strip whitespace; match case-insensitively if the
  exact name fails). Report the resolved mapping.
- Flag type confusion (numbers stored as strings, categorical codes that look
  numeric) and units/dimensionality hints. Convert only with a recorded rule.

### 3. Cleaning & anomaly reporting (never silent)

Defaults — **report only, do not mutate**, unless the task explicitly says
otherwise:

- **Missing values**: count per column. Default: keep rows and document. Only
  drop rows or impute when the task requires it; if imputing, state the method
  (mean/median/mode/model-based) and the affected cells.
- **Duplicates**: detect exact duplicate rows (`duplicated(keep=False)`).
  Default: report the count and keep them; dropping requires an explicit rule.
- **Outliers**: use the 1.5×IQR rule (or |z|>3) per numeric column. Default:
  report count, bounds, and values; do not drop. Removing/winsorizing requires
  an explicit, justified rule.
- Record `rows_before → rows_after` for every transformation, so no row is lost
  silently. If a step would drop 0 rows, say so explicitly.

### 4. Descriptive statistics

- Numeric: n, missing, mean, std, min, Q1, median, Q3, max, skew, kurtosis.
- Categorical: counts, frequencies, number of unique values.

### 5. Statistical analysis (assumption-checked)

Select the test from the data structure and the checks below, not from habit.
Always report the test name, statistic, degrees of freedom (when available),
and p-value; state the assumptions checked and their outcomes.

**Two independent groups** (numeric response, binary grouping):
1. Normality per group (Shapiro–Wilk, n≤5000). Equal variance (Levene).
2. Normal + equal variance → Student's t-test.
   Normal + unequal variance → Welch's t-test.
   Non-normal → Mann–Whitney U.

**Three or more groups**:
1. Normality per group + Levene for equal variance.
2. All normal + equal variance → one-way ANOVA.
   Otherwise → Kruskal–Wallis H.
3. If the omnibus test is significant, run post-hoc pairwise tests (Welch t or
   Mann–Whitney U) with a Bonferroni correction across the comparisons, and
   report corrected p-values and adjusted α.

**Two numeric variables (association)**:
- Report both Pearson r (linear, assume normality) and Spearman ρ (monotonic,
  robust), each with p-value and n.

**Numeric response with multiple predictors (regression)**:
- Fit OLS (ordinary least squares) on the original scale; report R², adjusted
  R², residual std, coefficients with SE, t and p, and n used.
- Check assumptions: linearity (scatter), residual normality (Shapiro), constant
  variance (e.g. Spearman of |residual| vs fitted), multicollinearity
  (condition number of the centered feature matrix; >30 is a warning).
- Report each predictor's Pearson r and Spearman ρ against the response.

**Categorical response (classification)**:
- Report class frequencies; for numeric features, run the group comparison above
  per feature. If a classifier is requested, split train/test, report accuracy
  and a confusion matrix, and state the split and random seed.

Always state **significance threshold** (default α = 0.05) and note the
**multiple-comparison** correction used. Never report "significant" without the
underlying statistic and p-value.

**Effect sizes and confidence intervals** (report alongside every test):

- Two groups → Cohen's d (pooled SD).
- One-way ANOVA → η² (SS_between / SS_total).
- Kruskal–Wallis → rank ε² = H / (n − 1).
- Every group mean → 95% CI (t-based, `mean ± t₀.₉₇₅,ₙ₋₁ · s/√n`).
- Every regression coefficient → 95% CI (`coef ± t₀.₉₇₅,dof · SE`).

A p-value alone does not say how large an effect is; the whiteboard may check
effect sizes, so compute and report them from the data (the bundled script does
this automatically).

### 6. Visualization (chart must match data and claim)

- Distribution of one numeric variable → histogram.
- One numeric vs one categorical → box plot (+ optionally jittered points).
- Two numeric → scatter plot; add a fitted line only if you actually fit one.
- Many numeric → correlation heatmap (annotate values when ≤10 variables).
- Group means with uncertainty → bar/point plot with error bars; state whether
  the bar is SD, SE, or CI, and make axes start at a defensible value (do not
  truncate to exaggerate differences).
- Label axes with the variable name and unit; set a clear title; use a color
  scheme legible in grayscale.

### 7. Report (numbers written from results, not retyped)

- Write the report from the computed objects (the script below does this
  automatically). Never hand-copy a number into prose; reference the computed
  value so text, tables and figures stay consistent.
- Include sections: provenance/inputs, field alignment, cleaning & change log,
  descriptive stats, inferential stats with assumptions, figures, limitations,
  and anomalies/failures.
- Report in the language requested by the task (default: match `task.md`).

## Output (`result.json`)

Write `/app/output/result.json`. It must contain:

1. `case_id` — copied from the case.
2. **Every field named in the `output_contract`** — with the required type and
   structure. Do not invent fields and do not omit required ones.
3. A consistent envelope so the result is independently re-verifiable:

```json
{
  "case_id": "<string>",
  "status": "ok | partial | failed",
  "inputs": {"source": "<path>", "sha256": "<hash>", "shape": [rows, cols]},
  "task": {"type": "regression | classification | describe", "target": "<column>"},
  "cleaning": {"missing": {}, "duplicates": {}, "outliers": {}},
  "results": { "...": "the main computed results" },
  "evidence": {"script": "<path>", "figures": ["<rel path>..."], "report": "<rel path>"},
  "change_records": [{"step": "...", "rule": "...", "impact": "..."}],
  "uncertainty": "<limitations, assumptions, unverified points>",
  "anomalies": "<missing / outliers / failed queries / unexplained results>"
}
```

- `status` is `partial` or `failed` if any required step could not be completed;
  then the `uncertainty`/`anomalies` fields must explain exactly what is missing.
- `evidence` uses paths relative to `/app/output` where possible, so a reviewer
  can open the report and figures.
- If the task asks for editable Office/slide/diagram outputs, also render real
  PDF/PNG previews of them under `/app/output` for inspection.

### Contract-compliance loop (never ship a result with missing fields)

1. From `/input/case.json`, extract the `output_contract` and write the list of
   required field paths (dot notation for nesting) to
   `/app/work/required_fields.json`.
2. Build `result.json`, mapping **every** required field to a computed value.
   If a field genuinely has no applicable value, set it to an explicit
   placeholder like `"not_applicable"` (never `null`/missing) and explain why in
   `anomalies`.
3. Verify mechanically before finishing:

```bash
python3 <skill_dir>/scripts/validate_result.py \
    --result /app/output/result.json \
    --required /app/work/required_fields.json
# and/or, to auto-extract from the case:
python3 <skill_dir>/scripts/validate_result.py \
    --result /app/output/result.json --case /input/case.json
```

4. The validator exits 0 only when a contract was actually established,
   `case_id` matches the case, `status` is valid, required fields are present
   and non-null, and declared types match. Empty objects/arrays can be valid
   (e.g. no missing values). If no contract can be read, it fails closed rather
   than certifying an incomplete result. Fix all reported errors and re-run.

## Using the bundled script (fast path)

A tested reference pipeline ships with this skill at
`<skill_dir>/scripts/run_analysis.py` (i.e. the `scripts/` folder next to this
`SKILL.md`; when the skill is installed under `/skills/weekly-skill` the path is
`/skills/weekly-skill/scripts/run_analysis.py`). Locate the skill directory
first, then reference the script by that path — do not assume a fixed working
directory. Prefer it when the task is a standard clean/describe/compare/regress
analysis — it is deterministic, records provenance + change log, runs
assumption-checked tests, renders figures and writes `report.md` +
`analysis_summary.json`.

1. Start with the case initializer; it never guesses a target or modifies source
   data. It saves `case_inventory.json`, a conservative configuration, raw
   contract and an honest partial result with the real `case_id`:

```bash
python3 <skill_dir>/scripts/prepare_case.py \
  --case /input/case.json --task /input/task.md --input-root /input \
  --work /app/work --output /app/output
```

   Read `/app/work/prepared_config.json` and `case_inventory.json` together with
   `task.md` and the data dictionary. Confirm `input.path/table`, `type`, `target`,
   `id_columns`, and each requested SQL query; keep `/app/output` as `output_dir`.
   Re-running initialization preserves an existing `result.json`.

2. Add explicit task-specific SQL to `task.queries`. Each query is executed on
   the original database through a read-only, query-only connection; a failed
   query is recorded without hiding successful queries. Do not run a query just
   because an example contains one:

```json
{
  "input": {"path": "/input/data.db", "type": "sqlite", "table": "<actual_table>"},
  "task": {
    "type": "regression", "target": "<column>", "id_columns": [],
    "queries": [{"name": "required_aggregate",
                  "purpose": "specific requirement from task.md",
                  "sql": "SELECT group_column, AVG(value_column) AS mean_value FROM <actual_table> GROUP BY group_column"}]
  },
  "cleaning": {"drop_duplicates": false, "missing_policy": "report",
               "outlier_method": "iqr", "outlier_threshold": 1.5,
               "outlier_policy": "report"},
  "output_dir": "/app/output"
}
```

3. Run `python3 <skill_dir>/scripts/run_analysis.py --config /app/work/prepared_config.json`.
   The script writes its exact executed copy to `/app/output/scripts/run_analysis.py`,
   plus the report, figures, cleaned data, and `queries/*.sql` + `queries/*.csv`.
4. Read `analysis_summary.json`, `report.md` and `result_draft.json`. Copy the
   draft to `/app/output/result.json` **without moving other artifacts**, set the
   real `case_id`, merge every `output_contract` field, and confirm `status`.
5. Run both checks and fix every issue before finishing:

```bash
python3 <skill_dir>/scripts/validate_result.py \
  --result /app/output/result.json --case /input/case.json
python3 <skill_dir>/scripts/verify_delivery.py --output-dir /app/output
```

The four bundled scripts are:

- `prepare_case.py` — input/SQLite/contract inventory and early partial result;
- `run_analysis.py` — read-only SQL + clean/describe/statistics/figures/report;
- `validate_result.py` — fail-closed schema/field-type/case-ID checks;
- `verify_delivery.py` — evidence existence and path containment, source hashes,
  cleaned/query row counts, SQL preservation, status/task consistency and R²
  report-backfill checks. It complements rather than replaces schema validation.

If the task needs something the scripts do not cover (a classifier or custom
chart), implement that part but keep the same evidence and failure discipline.

## Failure handling (recognize and respond, never fabricate)

- **Missing file / wrong path** → list the directory, find the actual file, and
  record the correction. Do not invent content.
- **Empty table / no columns** → report `status: failed` with the reason.
- **Missing expected column** → search for near matches (case-insensitive,
  whitespace, substring); if unresolved, report and stop that step.
- **Type mismatch** (strings that should be numeric) → try `pd.to_numeric(..., errors="coerce")`
  and record how many cells were coerced.
- **DB connection failure** → report the error; try the file as CSV only if the
  task says a CSV is also available.
- **Encoding error** → retry with `utf-8-sig`, `latin-1`, or `gbk`, and record
  which one worked.
- **Division by zero / constant column** → skip that column and note it.
- **Test precondition unmet** (e.g. group with n<3) → fall back to a
  non-parametric test or note "insufficient data", never invent a p-value.
- **Budget is short** → save `result.json` and the report early, then improve
  incrementally; a partial result that names its limits is better than nothing.

## Final quality checklist (run before finishing)

1. Did I read `/input/case.json` and `task.md`, and capture `case_id`?
2. Does `result.json` contain every `output_contract` field, with correct types?
   (Have I run `scripts/validate_result.py` and fixed every reported `missing`?)
3. Are the report numbers identical to the numbers in `result.json` and to the
   underlying data (can I recompute them)?
4. Is every cleaning step in the change log with its row impact?
5. Are the statistical tests matched to the assumption checks, with test name,
   statistic, p-value, **effect size and 95% CI** reported?
6. Do figures have labeled axes/units and match the claim?
7. Are missing data, outliers, duplicates, failed steps and assumptions
   explicitly stated (no silent changes)?
8. Do SQL entries include purpose, exact SQL, row counts and result CSVs (or an
   explicit failure)? Are failed tasks marked partial instead of hidden?
9. Are final results and every referenced report, figure, table and code file
   present under `/app/output`, with `result.json` at its root, and does
   `verify_delivery.py` report no issues?

## Boundaries

This workflow covers tabular scientific data: cleaning, group comparison,
association, regression, basic classification, figures and a verifiable report.
It does not cover: deep-learning pipelines, time-series forecasting with
specialized models, geospatial/image data (unless tabularized), or causal
inference beyond the stated statistical models. When a case needs one of these,
complete the in-scope parts and state the out-of-scope part explicitly.
