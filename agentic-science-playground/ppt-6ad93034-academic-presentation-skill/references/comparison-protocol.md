# Fair comparison and efficiency evidence

The platform supplies the fixed cases and base-Agent/Skill-Agent comparison. Do not invent a baseline, improvement percentage or score. This optional protocol is for an explicitly authorized local comparison, not a substitute for the official evaluation.

## Controlled conditions

Use the same source files, template or starting deck, task instructions, slide limit, model, runtime tools and execution budget for both arms. The base arm receives the original case only; the Skill arm additionally receives this package. Run each arm independently and retain native traces. Do not give the Skill arm a prewritten storyboard or source extraction unavailable to the base arm.

## Comparable measures

- Completion: required slide count/order, editable PPTX, notes, PDF/PNG and contract-compliant result.
- Correctness: number of source claims, numeric tokens, captions and figure references with verified support; count unresolved contradictions rather than hiding them.
- Template/render quality: non-target slide preservation, missing-font warnings, overflow/clipping and image-crop defects found in actual rendered pages.
- Efficiency: observed model requests, elapsed runtime, number of wholesale rebuilds, number of edited slides and number of rendering retries. Use native timestamps/logs; never estimate after the fact.
- Verifiability: final deck hash appears consistently in manifest, evidence, render and visual reports; every revision has a reason and diff.

Report per-case results and failures, not only averages. If a run fails or is interrupted, include it as a failed/partial run under the predeclared rule. Do not discard unfavorable repetitions.

## Interpretation

A lower retry count is meaningful only when output quality and contract completion remain comparable. Automated evidence or geometry `pass` does not establish scientific or visual quality. Any local finding applies only to the tested cases and environment; the official platform result remains authoritative.
