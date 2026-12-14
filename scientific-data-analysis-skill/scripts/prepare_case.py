#!/usr/bin/env python3
"""Inventory a Harbor case without changing data or guessing its analysis.

Creates a conservative config, raw contract copy, SQLite schema inventory and an
honest partial result with the real case_id. The Agent must confirm task-specific
choices after reading task.md and the data dictionary.

Example:
  python3 prepare_case.py --case /input/case.json --task /input/task.md \
    --input-root /input --work /app/work --output /app/output
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
from urllib.parse import quote

from validate_result import extract_contract, parse_contract

DATA_EXTENSIONS = {".csv", ".tsv", ".txt", ".db", ".sqlite", ".sqlite3"}


def sha256_path(path):
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def open_ro(path):
    uri = "file:" + quote(str(path.resolve()), safe="/") + "?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    con.execute("PRAGMA query_only = ON")
    return con


def quoted(name):
    return '"' + str(name).replace('"', '""') + '"'


def inspect_sqlite(path, warnings):
    record = {"tables": [], "status": "ok"}
    try:
        with open_ro(path) as con:
            names = [r[0] for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name")]
            for name in names:
                try:
                    rows = con.execute(f"SELECT COUNT(*) FROM {quoted(name)}").fetchone()[0]
                    columns = [{"name": r[1], "declared_type": r[2],
                                "notnull": bool(r[3]), "primary_key": bool(r[5])}
                               for r in con.execute(f"PRAGMA table_info({quoted(name)})")]
                    record["tables"].append({"name": name, "rows": rows,
                                             "columns": columns})
                except sqlite3.Error as exc:
                    record["tables"].append({"name": name, "status": "failed",
                                             "error": str(exc)})
    except Exception as exc:  # noqa: BLE001 - preserve other usable inputs
        record.update({"status": "failed", "error": str(exc)})
        warnings.append(f"SQLite inventory failed for {path}: {exc}")
    return record


def choose_input(files):
    candidates = [f for f in files if f["extension"] in DATA_EXTENSIONS]
    databases = [f for f in candidates if f["extension"] in {".db", ".sqlite", ".sqlite3"}]
    if len(databases) == 1:
        return databases[0]["path"]
    if len(candidates) == 1:
        return candidates[0]["path"]
    return "<CHOOSE_INPUT_PATH>"


def prepare(case_path, task_path, input_root, work, output):
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    case = json.loads(case_path.read_text(encoding="utf-8"))
    case_id = case.get("case_id")
    if not isinstance(case_id, str) or not case_id.strip():
        raise ValueError("case.json has no usable case_id")
    task_text = task_path.read_text(encoding="utf-8")
    input_root = input_root.resolve()
    files, warnings = [], []
    if input_root.is_dir():
        for root, dirs, names in os.walk(input_root, followlinks=False):
            dirs[:] = sorted(d for d in dirs if not (Path(root) / d).is_symlink())
            for name in sorted(names):
                path = Path(root) / name
                if path.is_symlink() or not path.is_file():
                    continue
                try:
                    item = {"path": str(path.resolve()),
                            "name": str(path.relative_to(input_root)),
                            "extension": path.suffix.lower(),
                            "bytes": path.stat().st_size,
                            "sha256": sha256_path(path)}
                except OSError as exc:
                    warnings.append(f"Cannot inventory {path}: {exc}")
                    continue
                if item["extension"] in {".db", ".sqlite", ".sqlite3"}:
                    item["sqlite"] = inspect_sqlite(path, warnings)
                files.append(item)
    else:
        warnings.append(f"Input root is not a readable directory: {input_root}")

    contract = extract_contract(case)
    required_paths, type_schemas = parse_contract(contract) if contract is not None else ([], {})
    if contract is None:
        warnings.append("No recognized output_contract; schema validation must fail closed")
    contract_path = work / "required_fields.json"
    contract_path.write_text(json.dumps(contract, ensure_ascii=False, indent=2) + "\n",
                             encoding="utf-8")
    config = {
        "input": {"path": choose_input(files), "type": "auto", "table": None},
        "task": {"type": "describe", "target": None, "id_columns": [], "queries": []},
        "cleaning": {"drop_duplicates": False, "missing_policy": "report",
                     "outlier_method": "iqr", "outlier_threshold": 1.5,
                     "outlier_policy": "report"},
        "output_dir": str(output.resolve()),
        "case_preparation": {
            "confirm_before_analysis": ["input.path", "input.table", "task.type",
                                        "task.target", "task.queries"],
            "case_id": case_id,
            "task_path": str(task_path.resolve()),
        },
    }
    config_path = work / "prepared_config.json"
    config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")
    inventory = {
        "case_id": case_id, "task_path": str(task_path.resolve()),
        "task_headings": re.findall(r"^#{1,6}\s+(.+)$", task_text, flags=re.M),
        "input_root": str(input_root), "files": files,
        "contract_present": contract is not None,
        "required_paths": required_paths,
        "required_types": {k: v.get("type") for k, v in type_schemas.items()},
        "config": str(config_path.resolve()), "warnings": warnings,
    }
    (output / "case_inventory.json").write_text(
        json.dumps(inventory, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    script_target = output / "scripts" / "prepare_case.py"
    script_target.parent.mkdir(parents=True, exist_ok=True)
    script_target.write_text(Path(__file__).read_text(encoding="utf-8"), encoding="utf-8")
    partial = {
        "case_id": case_id, "status": "partial",
        "inputs": {"sources": [f["path"] for f in files],
                   "source_hashes": {f["path"]: f["sha256"] for f in files}},
        "results": {},
        "evidence": {"case_inventory": "case_inventory.json",
                     "preparation_script": "scripts/prepare_case.py"},
        "change_records": [{"step": "case_initialization",
                            "action": "inventoried inputs only; no source data modified"}],
        "uncertainty": ["Task interpretation, target fields, SQL, cleaning policies and "
                        "contract coverage still require confirmation"],
        "warnings": warnings,
    }
    result_path = output / "result.json"
    if result_path.exists():
        warnings.append("Existing result.json preserved; initialization did not overwrite it")
        (output / "case_inventory.json").write_text(
            json.dumps(dict(inventory, warnings=warnings), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
    else:
        result_path.write_text(
            json.dumps(partial, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"case_id": case_id, "files": len(files), "config": str(config_path),
            "contract": str(contract_path), "required_paths": len(required_paths),
            "partial_result": str(result_path), "warnings": warnings}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", default="/input/case.json")
    parser.add_argument("--task", default="/input/task.md")
    parser.add_argument("--input-root", default="/input")
    parser.add_argument("--work", default="/app/work")
    parser.add_argument("--output", default="/app/output")
    args = parser.parse_args()
    summary = prepare(Path(args.case), Path(args.task), Path(args.input_root),
                      Path(args.work), Path(args.output))
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
