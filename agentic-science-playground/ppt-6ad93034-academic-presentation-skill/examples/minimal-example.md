# Minimal illustrative invocation

**This is a synthetic interface example, not an organizer test case, prepared answer, or observed benchmark result.** Assume a user supplies a real two-slide template and a short source note. The scientific phrases below merely demonstrate data flow and must be replaced by source-derived content.

## Input

- `/input/case.json`: requests two slides for a research update and defines the original result fields;
- `/input/task.md`: gives audience and formatting constraints;
- `/input/template.pptx`: actual master and layouts;
- `/input/source.pdf`: actual research material.

## Calls

```bash
export SKILL_DIR=/skills/weekly-skill
mkdir -p /app/work/sources /app/work/versions /app/output

python "$SKILL_DIR/scripts/evidence_tool.py" extract-pdf \
  --pdf /input/source.pdf --source-id source \
  --output /app/work/sources/source.json

python "$SKILL_DIR/scripts/deck_tool.py" inspect \
  --deck /input/template.pptx --output /app/work/template_inventory.json
```

After reading the source and inventory, create `/app/work/storyboard.json`:

```json
{
  "case_id": "ILLUSTRATIVE-ONLY",
  "template": "/input/template.pptx",
  "slides": [
    {
      "title": "Illustrative question title",
      "layout": {"index": 0},
      "narrative_role": "question",
      "subtitle": "Synthetic example — replace with actual case metadata",
      "speaker_notes": "Explain the actual source-grounded question and transition.",
      "source_note": "Source: source, p. 1",
      "evidence_ids": ["s01-e01"],
      "evidence": [
        {
          "evidence_id": "s01-e01",
          "claim": "Illustrative question title",
          "source_id": "source",
          "page": 1,
          "locator": "actual section",
          "support_kind": "text",
          "verbatim_support": "replace with exact extracted support",
          "numeric_checks": [],
          "status": "uncertain",
          "uncertainty": "Placeholder interface entry until real source text is inserted"
        }
      ]
    },
    {
      "title": "Illustrative conclusion title",
      "layout": {"index": 1},
      "narrative_role": "conclusion",
      "bullets": ["Replace with a concise source-supported takeaway"],
      "speaker_notes": "Explain the actual evidence, scope and limitations.",
      "source_note": "Source: source, actual page and locator",
      "evidence_ids": ["s02-e01"],
      "evidence": [],
      "uncertainty": "No scientific claim is supplied in this interface example"
    }
  ]
}
```

This placeholder deliberately is **not** ready for evidence validation. A real run replaces all placeholder prose and supplies exact source support before proceeding.

```bash
python "$SKILL_DIR/scripts/deck_tool.py" build \
  --spec /app/work/storyboard.json \
  --output /app/work/versions/deck_v001.pptx \
  --manifest /app/work/versions/deck_v001.manifest.json

python "$SKILL_DIR/scripts/evidence_tool.py" init \
  --storyboard /app/work/storyboard.json \
  --output /app/output/evidence_map.json

python "$SKILL_DIR/scripts/evidence_tool.py" validate \
  --evidence /app/output/evidence_map.json \
  --sources /app/work/sources/source.json \
  --manifest /app/work/versions/deck_v001.manifest.json \
  --output /app/output/evidence_report.json

python "$SKILL_DIR/scripts/render_qa.py" render \
  --deck /app/work/versions/deck_v001.pptx \
  --outdir /app/work/render/v001 \
  --report /app/work/render/v001/render_report.json \
  --expected-slides 2 \
  --deck-manifest /app/work/versions/deck_v001.manifest.json
```

After genuine page review, create `visual_review.json`, finalize `release_report.json`, copy the validated artifacts into `/app/output`, and populate every original `output_contract` field plus the actual `case_id` in `result.json`. If any source, build or rendering step fails, retain the best actual artifacts and report `partial` or `failed` with the exact limitation.
