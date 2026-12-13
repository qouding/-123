# Synthetic interface example

This directory is the 最小调用示例 (minimal call example) required by the
delivery table. Everything in it is invented to exercise the interface:

- `case.json` uses the synthetic case id `SYNTHETIC-EXAMPLE-0001`;
- `material/synthetic-material.md` declares two made-up runs and deliberately
  omits one value (catalyst loading);
- none of it is a formal case, a prepared answer, or a score.

Run the commands in `SKILL.md` -> "最小调用示例" against these files to
reproduce the documented interface. On a real case the same commands run
against `/input/case.json` and `/input/task.md` unchanged; only the paths differ.
