# Data Analysis Report — <case_id>

> Fallback report skeleton for cases not covered by `scripts/run_analysis.py`.
> Replace every `<...>` placeholder with a value computed in this run; never
> retype a number by hand.

## 1. Provenance and inputs
- Source file(s): `<absolute path>` (format: `<csv|sqlite|...>`)
- Input SHA-256: `<hash>` (if computable)
- Shape: `<rows>` rows × `<columns>` columns
- Task: `<one-line task>`; case_id: `<case_id>`

## 2. Field alignment
| column | dtype | role (numeric / categorical / id / target) | notes |
|---|---|---|---|
| `<name>` | `<dtype>` | `<role>` | `<units or issues>` |

## 3. Cleaning and anomalies
- Missing values: `<per-column counts or "none">`
- Duplicate rows: `<count and rule>`
- Outliers: `<method, threshold, affected columns and counts>`

### Change log
| step | rule | impact |
|---|---|---|
| `<step>` | `<rule>` | `<rows_before → rows_after, columns changed>` |

## 4. Descriptive statistics
- Numeric: `<mean, std, min, Q1, median, Q3, max per variable>`
- Categorical: `<frequencies per category>`

## 5. Inferential statistics
- Hypothesis / question: `<...>`
- Method and justification: `<test name; why chosen>`
- Assumption checks: `<normality (Shapiro), variance (Levene), sample size, multiple comparisons>`
- Results: `<statistic, df, p-value, effect size if available>`
- Conclusion: `<interpretation at α = ...>`

## 6. Task-specific query results
- `<query name and purpose>: <exact SQL path>, <result CSV path>, <rows>`; failure: `<if any>`

## 7. Figures
- `<figure>: <file path> — what it shows and why this chart type>`

## 8. Limitations, uncertainty and anomalies
- `<missing data, failed queries, unexplained results, assumptions, out-of-scope parts>`

## 9. Reproducibility
- Code/script: `<path>`
- Environment: `<python version, key packages>`
- Command to rerun: `<command>`
