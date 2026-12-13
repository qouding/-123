# Result contract validation

The case's `output_contract` is authoritative. Do not replace it with this example or require fields the case does not request. After producing the actual final artifacts, write `/app/output/result.json` with the exact input `case_id` and every mandatory field. Use paths that resolve to final, nonempty files rather than drafts.

If the contract is JSON Schema or uses the common JSON-Schema subset below, run:

```bash
python /skills/weekly-skill/scripts/validate_result.py \
  --case /input/case.json \
  --result /app/output/result.json \
  --check-files
```

Example of a compatible contract fragment:

```json
{
  "type": "object",
  "required": ["case_id", "image_path", "label_audit_path", "status"],
  "additionalProperties": false,
  "properties": {
    "case_id": {"type": "string", "minLength": 1},
    "image_path": {"type": "string", "x-output-file": true},
    "label_audit_path": {"type": "string", "x-output-file": true},
    "status": {"type": "string", "enum": ["completed", "partial", "failed"]}
  }
}
```

The helper supports local `$ref`, common types, required properties, additional-property rules, arrays, enums, constants, string and numeric bounds, patterns, `allOf`, `anyOf`, and `oneOf`. `--check-files` handles top-level properties explicitly marked `"x-output-file": true`; relative paths are resolved from the directory containing `result.json`.

Exit status 0 means the supported mechanical checks passed. Exit status 1 means a contract violation was found. Exit status 2 means the input was malformed or the contract uses unsupported constructs; perform a direct manual contract check instead of treating the run as valid. The validator does not assess image content, labels, scientific correctness, or visual preservation and does not replace those quality gates.
