#!/usr/bin/env python3
"""Validate result.json against a case's JSON-Schema-style output_contract.

Standard library only. Unsupported schema constructs cause an explicit error,
not a false pass. Visual and scientific checks remain separate obligations.
"""

import argparse
import json
import re
import sys
from pathlib import Path

ANNOTATIONS = {
    "$schema", "$id", "id", "title", "description", "examples", "default",
    "readOnly", "writeOnly", "deprecated", "$comment", "x-output-file",
}
SUPPORTED = {
    "$ref", "$defs", "definitions", "type", "required", "properties",
    "additionalProperties", "items", "enum", "const", "minItems", "maxItems",
    "minLength", "maxLength", "minimum", "maximum", "exclusiveMinimum",
    "exclusiveMaximum", "pattern", "allOf", "anyOf", "oneOf",
}


def type_matches(value, expected):
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    if expected == "number":
        return not isinstance(value, bool) and isinstance(value, (int, float))
    if expected == "integer":
        return (not isinstance(value, bool) and isinstance(value, int)) or (
            not isinstance(value, bool) and isinstance(value, float) and value.is_integer()
        )
    raise ValueError(f"unsupported JSON Schema type: {expected}")


def resolve_ref(root, reference):
    if not reference.startswith("#/"):
        raise ValueError(f"only local schema references are supported: {reference}")
    target = root
    for token in reference[2:].split("/"):
        token = token.replace("~1", "/").replace("~0", "~")
        if not isinstance(target, dict) or token not in target:
            raise ValueError(f"unresolved schema reference: {reference}")
        target = target[token]
    return target


def validate(value, schema, root, path, errors, unsupported):
    if schema is True:
        return
    if schema is False:
        errors.append(f"{path}: schema forbids this value")
        return
    if not isinstance(schema, dict):
        unsupported.append(f"{path}: schema is not an object or boolean")
        return
    for key in schema:
        if key not in SUPPORTED and key not in ANNOTATIONS:
            unsupported.append(f"{path}: unsupported schema keyword {key}")
    if "$ref" in schema:
        if not isinstance(schema["$ref"], str):
            unsupported.append(f"{path}: $ref must be a string")
        else:
            validate(value, resolve_ref(root, schema["$ref"]), root, path, errors, unsupported)
        return

    if "type" in schema:
        expected = schema["type"]
        expected_types = expected if isinstance(expected, list) else [expected]
        if not expected_types or not all(isinstance(item, str) for item in expected_types):
            unsupported.append(f"{path}: invalid type declaration")
        elif not any(type_matches(value, item) for item in expected_types):
            errors.append(f"{path}: expected type {expected}, got {type(value).__name__}")
            return
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: value is not in enum")
    if "const" in schema and value != schema["const"]:
        errors.append(f"{path}: value does not equal const")

    if isinstance(value, dict):
        required = schema.get("required", [])
        if not isinstance(required, list) or not all(isinstance(key, str) for key in required):
            unsupported.append(f"{path}: required must be an array of strings")
        else:
            for key in required:
                if key not in value:
                    errors.append(f"{path}: missing required property {key}")
        properties = schema.get("properties", {})
        if not isinstance(properties, dict):
            unsupported.append(f"{path}: properties must be an object")
            properties = {}
        for key, subschema in properties.items():
            if key in value:
                validate(value[key], subschema, root, f"{path}.{key}", errors, unsupported)
        additional = schema.get("additionalProperties", True)
        for key in value:
            if key not in properties:
                if additional is False:
                    errors.append(f"{path}: additional property {key} is forbidden")
                elif isinstance(additional, dict):
                    validate(value[key], additional, root, f"{path}.{key}", errors, unsupported)

    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append(f"{path}: fewer than minItems")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(f"{path}: more than maxItems")
        if "items" in schema:
            for index, item in enumerate(value):
                validate(item, schema["items"], root, f"{path}[{index}]", errors, unsupported)

    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append(f"{path}: shorter than minLength")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append(f"{path}: longer than maxLength")
        if "pattern" in schema and re.search(schema["pattern"], value) is None:
            errors.append(f"{path}: string does not match pattern")

    if not isinstance(value, bool) and isinstance(value, (int, float)):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: below minimum")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{path}: above maximum")
        if "exclusiveMinimum" in schema and value <= schema["exclusiveMinimum"]:
            errors.append(f"{path}: not above exclusiveMinimum")
        if "exclusiveMaximum" in schema and value >= schema["exclusiveMaximum"]:
            errors.append(f"{path}: not below exclusiveMaximum")

    if "allOf" in schema:
        for subschema in schema["allOf"]:
            validate(value, subschema, root, path, errors, unsupported)
    if "anyOf" in schema:
        branches = []
        for subschema in schema["anyOf"]:
            branch_errors, branch_unsupported = [], []
            validate(value, subschema, root, path, branch_errors, branch_unsupported)
            branches.append((branch_errors, branch_unsupported))
            unsupported.extend(branch_unsupported)
        if all(branch[0] for branch in branches):
            errors.append(f"{path}: no anyOf branch matched")
    if "oneOf" in schema:
        matches = 0
        for subschema in schema["oneOf"]:
            branch_errors, branch_unsupported = [], []
            validate(value, subschema, root, path, branch_errors, branch_unsupported)
            unsupported.extend(branch_unsupported)
            if not branch_errors:
                matches += 1
        if matches != 1:
            errors.append(f"{path}: oneOf matched {matches} branches, expected exactly one")


def check_declared_files(result, schema, result_path):
    missing = []
    if not isinstance(schema, dict):
        return missing
    properties = schema.get("properties", {})
    if isinstance(result, dict) and isinstance(properties, dict):
        for key, subschema in properties.items():
            if isinstance(subschema, dict) and subschema.get("x-output-file") is True and key in result:
                value = result[key]
                if not isinstance(value, str) or not value:
                    missing.append(f"{key}: output file path is not a non-empty string")
                    continue
                path = Path(value)
                if not path.is_absolute():
                    path = result_path.parent / path
                if not path.is_file() or path.stat().st_size == 0:
                    missing.append(f"{key}: file missing or empty after path resolution")
    return missing


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, type=Path)
    parser.add_argument("--result", required=True, type=Path)
    parser.add_argument("--check-files", action="store_true",
                        help="Resolve properties marked x-output-file relative to result.json")
    args = parser.parse_args()
    try:
        case = json.loads(args.case.read_text(encoding="utf-8"))
        result = json.loads(args.result.read_text(encoding="utf-8"))
        if not isinstance(case, dict) or not isinstance(result, dict):
            raise ValueError("case.json and result.json must have object roots")
        case_id = case.get("case_id")
        if not isinstance(case_id, str) or not case_id:
            raise ValueError("case.json lacks a non-empty case_id")
        if result.get("case_id") != case_id:
            raise ValueError("result.case_id does not exactly match case.case_id")
        schema = case.get("output_contract")
        if isinstance(schema, str):
            schema = json.loads(schema)
        if not isinstance(schema, (dict, bool)):
            raise ValueError("output_contract is not a supported JSON Schema")
        errors, unsupported = [], []
        validate(result, schema, schema, "$", errors, unsupported)
        if args.check_files and isinstance(schema, dict):
            errors.extend(check_declared_files(result, schema, args.result))
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError, TypeError, re.error) as exc:
        print(f"CONTRACT VALIDATION ERROR: {exc}", file=sys.stderr)
        return 2
    for item in unsupported:
        print(f"UNSUPPORTED: {item}", file=sys.stderr)
    for item in errors:
        print(f"INVALID: {item}", file=sys.stderr)
    if unsupported:
        print("contract_valid=false manual_review_required=true")
        return 2
    print(f"contract_valid={str(not errors).lower()} case_id={case_id}")
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
