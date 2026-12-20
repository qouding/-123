#!/usr/bin/env python3
"""Mechanically verify slide evidence and separate mandatory agent review.

The verifier never treats a claim's presence on a slide as scientific proof.
PDF quotations are extracted from the requested original page with Poppler.
Every mechanical failure is written to the JSON report; no source file is modified.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
import unicodedata
import zipfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any
from xml.etree import ElementTree as ET


P = "http://schemas.openxmlformats.org/presentationml/2006/main"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL = "http://schemas.openxmlformats.org/package/2006/relationships"
CHART = "http://schemas.openxmlformats.org/drawingml/2006/chart"
NS = {"p": P, "a": A, "r": R, "c": CHART}
TITLE_PLACEHOLDERS = {"title", "ctrTitle", "vertTitle"}
NON_BODY_PLACEHOLDERS = TITLE_PLACEHOLDERS | {"subTitle", "ftr", "sldNum", "dt"}
EXCLUDED_NAME_PREFIXES = (
    "Title-",
    "Subtitle-",
    "Footer-",
    "PageNumber-",
    "SlideNumber-",
    "FigureCaption-",
    "SourceNote-",
)
SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
NUMBER_RE = re.compile(r"(?<![\w.])[-+]?\d+(?:,\d{3})*(?:\.\d+)?(?:[Ee][-+]?\d+)?")


def utc_now() -> str:
    """Return an unambiguous UTC timestamp."""
    return datetime.now(timezone.utc).isoformat()


def normalized_text(value: Any) -> str:
    """Apply the same Unicode and whitespace normalization to claims and quotes."""
    if not isinstance(value, str):
        return ""
    return " ".join(unicodedata.normalize("NFKC", value).split())


def is_integer(value: Any) -> bool:
    """Return true only for JSON integers, excluding booleans."""
    return isinstance(value, int) and not isinstance(value, bool)


def is_number(value: Any) -> bool:
    """Return true for finite JSON numbers, excluding booleans."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def numeric_values(value: Any) -> list[float]:
    """Extract finite Arabic/scientific-notation numbers from a source quote."""
    if not isinstance(value, str):
        return []
    numbers = []
    for token in NUMBER_RE.findall(unicodedata.normalize("NFKC", value)):
        try:
            parsed = float(token.replace(",", ""))
        except ValueError:
            continue
        if math.isfinite(parsed):
            numbers.append(parsed)
    return numbers


def sha256_file(path: Path) -> str:
    """Hash a file without loading it all into memory."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha1_bytes(value: bytes) -> str:
    """Return the image blob identity used by python-pptx image.sha1."""
    return hashlib.sha1(value).hexdigest()


def safe_resolve(path: Path) -> Path:
    """Resolve a path for diagnostics without requiring it to exist."""
    try:
        return path.expanduser().resolve()
    except (OSError, RuntimeError):
        return path.expanduser().absolute()


def package_path(base: str, target: str) -> str:
    """Resolve an OPC relationship target inside a ZIP package."""
    if target.startswith("/"):
        combined = PurePosixPath(target.lstrip("/"))
    else:
        combined = PurePosixPath(base).parent / target
    parts: list[str] = []
    for part in combined.parts:
        if part in {"", "."}:
            continue
        if part == "..":
            if parts:
                parts.pop()
        else:
            parts.append(part)
    return "/".join(parts)


def relationship_part(part: str) -> str:
    """Return the relationship part associated with a package part."""
    pure = PurePosixPath(part)
    return str(pure.parent / "_rels" / f"{pure.name}.rels")


def paragraph_text(paragraph: ET.Element) -> str:
    """Reconstruct a DrawingML paragraph, retaining explicit tabs and breaks."""
    pieces: list[str] = []
    for node in paragraph.iter():
        if node.tag == f"{{{A}}}t":
            pieces.append(node.text or "")
        elif node.tag == f"{{{A}}}tab":
            pieces.append("\t")
        elif node.tag == f"{{{A}}}br":
            pieces.append("\n")
    return "".join(pieces)


def shape_name_and_id(nonvisual: ET.Element | None) -> tuple[str, int | None]:
    """Read shape identity without relying on python-pptx."""
    if nonvisual is None:
        return "", None
    properties = nonvisual.find("p:cNvPr", NS)
    if properties is None:
        return "", None
    raw_id = properties.get("id")
    try:
        shape_id = int(raw_id) if raw_id is not None else None
    except ValueError:
        shape_id = None
    return properties.get("name", ""), shape_id


class PresentationPackage:
    """Read slide text, tables, notes, and image blobs directly from PPTX XML."""

    def __init__(self, path: Path):
        self.path = path
        self.slides: list[dict[str, Any]] = []
        self.warnings: list[dict[str, Any]] = []
        self.part_count = 0
        self._read()

    def _relationships(self, archive: zipfile.ZipFile, part: str) -> dict[str, dict[str, str]]:
        rel_part = relationship_part(part)
        if rel_part not in archive.namelist():
            return {}
        root = ET.fromstring(archive.read(rel_part))
        records: dict[str, dict[str, str]] = {}
        for relation in root.findall(f"{{{REL}}}Relationship"):
            rel_id = relation.get("Id")
            if not rel_id:
                continue
            records[rel_id] = {
                "target": relation.get("Target", ""),
                "type": relation.get("Type", ""),
                "mode": relation.get("TargetMode", "Internal"),
            }
        return records

    def _read(self) -> None:
        with zipfile.ZipFile(self.path) as archive:
            corrupt = archive.testzip()
            if corrupt:
                raise ValueError(f"Corrupt PPTX ZIP member: {corrupt}")
            names = set(archive.namelist())
            self.part_count = len(names)
            presentation_part = "ppt/presentation.xml"
            if presentation_part not in names:
                raise ValueError("PPTX package has no ppt/presentation.xml")
            presentation = ET.fromstring(archive.read(presentation_part))
            relationships = self._relationships(archive, presentation_part)
            slide_parts: list[str] = []
            slide_list = presentation.find("p:sldIdLst", NS)
            if slide_list is None:
                raise ValueError("PPTX package has no slide list")
            for item in slide_list.findall("p:sldId", NS):
                rel_id = item.get(f"{{{R}}}id", "")
                relation = relationships.get(rel_id)
                if not relation or relation["mode"] == "External":
                    raise ValueError(f"Slide relationship {rel_id!r} is missing or external")
                part = package_path(presentation_part, relation["target"])
                if part not in names:
                    raise ValueError(f"Slide part is absent from package: {part}")
                slide_parts.append(part)
            for number, part in enumerate(slide_parts, start=1):
                root = ET.fromstring(archive.read(part))
                rels = self._relationships(archive, part)
                slide = self._parse_slide(archive, part, root, rels, number)
                notes_part = next(
                    (
                        package_path(part, relation["target"])
                        for relation in rels.values()
                        if relation["type"].endswith("/notesSlide") and relation["mode"] != "External"
                    ),
                    None,
                )
                if notes_part and notes_part in names:
                    notes_root = ET.fromstring(archive.read(notes_part))
                    slide["notes_text"] = normalized_text(
                        " ".join(paragraph_text(node) for node in notes_root.findall(".//a:p", NS))
                    )
                self.slides.append(slide)

    def _parse_slide(
        self,
        archive: zipfile.ZipFile,
        part: str,
        root: ET.Element,
        relationships: dict[str, dict[str, str]],
        number: int,
    ) -> dict[str, Any]:
        paragraphs: list[dict[str, Any]] = []
        pictures: list[dict[str, Any]] = []
        complex_objects: list[dict[str, Any]] = []
        native_visuals: list[dict[str, Any]] = []
        title_candidates: list[tuple[int, str]] = []

        def add_paragraph(
            paragraph: ET.Element,
            name: str,
            placeholder: str,
            kind: str,
            location: str,
        ) -> None:
            text = paragraph_text(paragraph)
            if not normalized_text(text):
                return
            excluded_name = name.startswith(EXCLUDED_NAME_PREFIXES)
            excluded = placeholder in NON_BODY_PLACEHOLDERS or excluded_name
            record = {
                "text": text,
                "normalized": normalized_text(text),
                "shape": name,
                "placeholder": placeholder,
                "kind": kind,
                "location": location,
                "excluded_from_body_audit": excluded,
            }
            paragraphs.append(record)
            if placeholder in TITLE_PLACEHOLDERS or name.startswith("Title-"):
                title_candidates.append((0 if placeholder in TITLE_PLACEHOLDERS else 1, text))

        def read_chart_data(chart_part: str) -> dict[str, Any]:
            """Read actual cached chart series values, not the spec's claimed values."""
            chart_root = ET.fromstring(archive.read(chart_part))
            series = []
            for series_index, series_node in enumerate(chart_root.findall(".//c:ser", NS)):
                name_node = series_node.find("c:tx//c:v", NS)
                categories = []
                category_parent = series_node.find("c:cat", NS)
                if category_parent is not None:
                    for point in category_parent.findall(".//c:pt", NS):
                        value_node = point.find("c:v", NS)
                        categories.append({"index": int(point.get("idx", "0")), "label": value_node.text or "" if value_node is not None else ""})
                values = []
                value_parent = series_node.find("c:val", NS)
                if value_parent is not None:
                    for point in value_parent.findall(".//c:pt", NS):
                        value_node = point.find("c:v", NS)
                        values.append({"index": int(point.get("idx", "0")), "raw": value_node.text or "" if value_node is not None else ""})
                series.append({"series_index": series_index, "name": name_node.text or "" if name_node is not None else "", "categories": categories, "values": values})
            return {"chart_part": chart_part, "series": series}

        def walk(container: ET.Element, group_path: str = "") -> None:
            for child in list(container):
                if child.tag == f"{{{P}}}sp":
                    nonvisual = child.find("p:nvSpPr", NS)
                    name, _ = shape_name_and_id(nonvisual)
                    placeholder_node = child.find("p:nvSpPr/p:nvPr/p:ph", NS)
                    placeholder = placeholder_node.get("type", "body") if placeholder_node is not None else ""
                    full_name = f"{group_path}/{name}" if group_path else name
                    for index, paragraph in enumerate(child.findall("p:txBody/a:p", NS), start=1):
                        add_paragraph(paragraph, name, placeholder, "shape", f"{full_name} paragraph {index}")
                elif child.tag == f"{{{P}}}graphicFrame":
                    nonvisual = child.find("p:nvGraphicFramePr", NS)
                    name, shape_id = shape_name_and_id(nonvisual)
                    full_name = f"{group_path}/{name}" if group_path else name
                    graphic_data = child.find("a:graphic/a:graphicData", NS)
                    table = graphic_data.find("a:tbl", NS) if graphic_data is not None else None
                    if table is not None:
                        table_record = {"slide": number, "shape": full_name, "shape_id": shape_id, "kind": "table", "table_data": {"rows": []}}
                        native_visuals.append(table_record)
                        # Keep actual cell values structured for row-wise source
                        # verification; also expose the same text to claim matching.
                        for row_index, row in enumerate(table.findall("a:tr", NS), start=1):
                            cells = row.findall("a:tc", NS)
                            actual_cells = ["\n".join(paragraph_text(p) for p in cell.findall("a:txBody/a:p", NS)) for cell in cells]
                            table_record["table_data"]["rows"].append(actual_cells)
                            for column_index, cell in enumerate(cells, start=1):
                                for paragraph_index, paragraph in enumerate(cell.findall("a:txBody/a:p", NS), start=1):
                                    add_paragraph(
                                        paragraph,
                                        name,
                                        "",
                                        "table_cell",
                                        f"{full_name} row {row_index} column {column_index} paragraph {paragraph_index}",
                                    )
                    elif graphic_data is not None:
                        uri = graphic_data.get("uri", "")
                        if uri.endswith("/chart"):
                            record = {"slide": number, "shape": full_name, "shape_id": shape_id, "kind": "chart"}
                            reference = graphic_data.find("c:chart", NS)
                            rel_id = reference.get(f"{{{R}}}id", "") if reference is not None else ""
                            relation = relationships.get(rel_id)
                            try:
                                if relation is None or relation["mode"] == "External":
                                    raise ValueError("Chart relationship is absent or external")
                                record["chart_data"] = read_chart_data(package_path(part, relation["target"]))
                            except (KeyError, ValueError, ET.ParseError, OSError) as exc:
                                record["chart_data_error"] = f"Cannot read cached chart values: {exc}"
                            native_visuals.append(record)
                        else:
                            complex_objects.append(
                                {
                                    "slide": str(number),
                                    "shape": full_name,
                                    "shape_id": shape_id,
                                    "kind": "graphicFrame",
                                    "uri": uri,
                                }
                            )
                elif child.tag == f"{{{P}}}pic":
                    nonvisual = child.find("p:nvPicPr", NS)
                    name, shape_id = shape_name_and_id(nonvisual)
                    blip = child.find("p:blipFill/a:blip", NS)
                    rel_id = blip.get(f"{{{R}}}embed", "") if blip is not None else ""
                    relation = relationships.get(rel_id)
                    picture: dict[str, Any] = {
                        "shape_id": shape_id,
                        "name": f"{group_path}/{name}" if group_path else name,
                        "relationship_id": rel_id,
                    }
                    if relation and relation["mode"] != "External":
                        media_part = package_path(part, relation["target"])
                        picture["package_path"] = media_part
                        try:
                            picture["image_sha1"] = sha1_bytes(archive.read(media_part))
                        except KeyError:
                            picture["error"] = f"Missing image package member: {media_part}"
                    else:
                        picture["error"] = "Picture is external or has no embedded image relationship"
                    pictures.append(picture)
                elif child.tag == f"{{{P}}}grpSp":
                    nonvisual = child.find("p:nvGrpSpPr", NS)
                    name, _ = shape_name_and_id(nonvisual)
                    next_path = f"{group_path}/{name}" if group_path else name
                    walk(child, next_path)
                elif child.tag in {
                    f"{{{P}}}oleObj",
                    f"{{{P}}}video",
                    f"{{{P}}}audio",
                    f"{{{P}}}control",
                    f"{{{P}}}contentPart",
                }:
                    complex_objects.append(
                        {"slide": str(number), "shape": child.tag.split("}")[-1], "kind": "unsupported_complex_object"}
                    )

        tree = root.find("p:cSld/p:spTree", NS)
        if tree is not None:
            walk(tree)
        all_parts = [record["text"] for record in paragraphs]
        # Include text in less common DrawingML objects for claim-location search only.
        all_parts.extend(node.text or "" for node in root.findall(".//a:t", NS))
        title = title_candidates[0][1] if title_candidates else ""
        return {
            "slide": number,
            "part": part,
            "title": title,
            "paragraphs": paragraphs,
            "pictures": pictures,
            "complex_objects": complex_objects,
            "native_visuals": native_visuals,
            "search_text": normalized_text(" ".join(all_parts)),
            "notes_text": "",
        }


class MechanicalReport:
    """Collect structured mechanical errors, warnings, and check evidence."""

    def __init__(self) -> None:
        self.errors: list[dict[str, Any]] = []
        self.warnings: list[dict[str, Any]] = []
        self.checks: list[dict[str, Any]] = []

    @staticmethod
    def _issue(code: str, message: str, context: dict[str, Any]) -> dict[str, Any]:
        return {"code": code, "message": message, **{key: value for key, value in context.items() if value is not None}}

    def error(self, code: str, message: str, **context: Any) -> None:
        self.errors.append(self._issue(code, message, context))

    def warning(self, code: str, message: str, **context: Any) -> None:
        self.warnings.append(self._issue(code, message, context))

    def check(self, name: str, status: str, **details: Any) -> None:
        self.checks.append({"name": name, "status": status, **details})


class SourceResolver:
    """Resolve source identifiers against a real input tree and optional inventory."""

    def __init__(self, root: Path, inventory_path: Path | None, report: MechanicalReport):
        self.root = root
        self.report = report
        self.files: list[Path] = []
        self.by_relative: dict[str, Path] = {}
        self.by_basename: dict[str, list[Path]] = defaultdict(list)
        self.inventory: dict[str, dict[str, Any]] = {}
        self.inventory_by_basename: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.inventory_strict = inventory_path is not None
        self.cache: dict[Path, dict[str, Any]] = {}
        if root.is_dir():
            try:
                for path in sorted(root.rglob("*")):
                    if not path.is_file() or path.is_symlink():
                        continue
                    relative = path.relative_to(root).as_posix()
                    self.files.append(path)
                    self.by_relative[relative] = path
                    self.by_basename[path.name].append(path)
            except OSError as exc:
                report.error("input_scan_failed", f"Cannot scan input directory: {exc}", input_dir=str(root))
        else:
            report.error("input_dir_missing", f"Input directory does not exist: {root}", input_dir=str(root))
        if inventory_path is not None:
            self._load_inventory(inventory_path)

    def _load_inventory(self, path: Path) -> None:
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            self.report.error("inventory_unreadable", f"Cannot read input inventory: {exc}", inventory=str(path))
            return
        if isinstance(document, dict) and isinstance(document.get("files"), list):
            records = document["files"]
        elif isinstance(document, list):
            records = document
        elif isinstance(document, dict) and all(isinstance(value, str) for value in document.values()):
            records = [{"relative_path": key, "sha256": value} for key, value in document.items()]
        else:
            self.report.error("inventory_type", "Inventory must be an object with files, a list, or a path-to-hash object")
            return
        for index, record in enumerate(records):
            if not isinstance(record, dict):
                self.report.error("inventory_record_type", "Inventory file record must be an object", inventory_index=index)
                continue
            identifier = record.get("relative_path") or record.get("source_file") or record.get("name")
            if not identifier and isinstance(record.get("path"), str):
                raw_path = Path(record["path"])
                try:
                    identifier = safe_resolve(raw_path).relative_to(self.root).as_posix()
                except (ValueError, OSError):
                    identifier = raw_path.name
            if not isinstance(identifier, str) or not identifier:
                self.report.error("inventory_record_identity", "Inventory record lacks relative_path/source_file/name/path", inventory_index=index)
                continue
            normalized = identifier.replace("\\", "/").lstrip("./")
            enriched = dict(record)
            enriched["_identifier"] = normalized
            self.inventory[normalized] = enriched
            self.inventory_by_basename[PurePosixPath(normalized).name].append(enriched)

    def resolve(self, source_file: Any, context: dict[str, Any]) -> Path | None:
        if not isinstance(source_file, str) or not source_file.strip():
            self.report.error("source_file_type", "source_file must be a non-empty string", **context)
            return None
        raw = source_file.replace("\\", "/")
        pure = PurePosixPath(raw)
        if pure.is_absolute() or ".." in pure.parts:
            self.report.error(
                "source_file_path",
                "source_file must be a relative path or basename inside input-dir",
                source_file=source_file,
                **context,
            )
            return None
        normalized = str(pure)
        candidates: list[Path] = []
        if len(pure.parts) == 1:
            candidates = self.by_basename.get(pure.name, [])
            if len(candidates) > 1:
                self.report.error(
                    "source_file_ambiguous",
                    f"Basename {pure.name!r} matches multiple inputs; use a unique relative path",
                    source_file=source_file,
                    matches=[str(path.relative_to(self.root)) for path in candidates],
                    **context,
                )
                return None
        elif normalized in self.by_relative:
            candidates = [self.by_relative[normalized]]
        if not candidates:
            self.report.error("source_file_missing", f"Source does not exist under input-dir: {source_file}", source_file=source_file, **context)
            return None
        return candidates[0]

    def inspect(self, path: Path, expected_hash: Any, context: dict[str, Any]) -> dict[str, Any] | None:
        if expected_hash is not None and (not isinstance(expected_hash, str) or not SHA256_RE.fullmatch(expected_hash)):
            self.report.error("source_sha256_type", "source_sha256 must be a 64-character hexadecimal string", **context)
        try:
            actual_hash = sha256_file(path)
        except OSError as exc:
            self.report.error("source_hash_failed", f"Cannot hash source: {exc}", **context)
            return None
        relative = path.relative_to(self.root).as_posix()
        inventory_record = self.inventory.get(relative)
        if inventory_record is None and len(PurePosixPath(relative).parts) == 1:
            matches = self.inventory_by_basename.get(path.name, [])
            if len(matches) == 1:
                inventory_record = matches[0]
        if self.inventory_strict and inventory_record is None:
            self.report.error(
                "source_absent_from_inventory",
                "Source is absent from the supplied inventory; strict hash comparison is impossible",
                source_file=relative,
                **context,
            )
        inventory_hash = inventory_record.get("sha256") if inventory_record else None
        if inventory_record is not None and (not isinstance(inventory_hash, str) or not SHA256_RE.fullmatch(inventory_hash)):
            self.report.error("inventory_hash_type", "Inventory source sha256 is missing or malformed", source_file=relative, **context)
        if isinstance(expected_hash, str) and expected_hash.lower() != actual_hash:
            self.report.error(
                "source_sha256_mismatch",
                f"Source hash is {actual_hash}, but evidence declares {expected_hash}",
                source_file=relative,
                **context,
            )
        if isinstance(inventory_hash, str) and inventory_hash.lower() != actual_hash:
            self.report.error(
                "inventory_sha256_mismatch",
                f"Source hash is {actual_hash}, but inventory declares {inventory_hash}",
                source_file=relative,
                **context,
            )
        result = {"path": path, "relative_path": relative, "sha256": actual_hash, "inventory_sha256": inventory_hash}
        self.cache[path] = result
        return result


class EvidenceVerifier:
    """Run independent structural, source, slide, image, and semantic-gate checks."""

    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.report = MechanicalReport()
        self.evidence_path = safe_resolve(args.evidence)
        self.pptx_path = safe_resolve(args.pptx)
        self.input_dir = safe_resolve(args.input_dir)
        self.inventory_path = safe_resolve(args.inventory) if args.inventory else None
        self.evidence: dict[str, Any] = {}
        self.deck: PresentationPackage | None = None
        self.actual_deck_hash: str | None = None
        self.sources = SourceResolver(self.input_dir, self.inventory_path, self.report)
        self.pdf_info_cache: dict[Path, dict[str, Any]] = {}
        self.pdf_text_cache: dict[tuple[Path, int], dict[str, Any]] = {}
        self.text_cache: dict[Path, dict[str, Any]] = {}
        self.claim_reviews: list[dict[str, Any]] = []
        self.source_checks: list[dict[str, Any]] = []
        self.figure_checks: list[dict[str, Any]] = []
        self.body_checks: list[dict[str, Any]] = []
        self.data_point_checks: list[dict[str, Any]] = []
        self.deck_sha_error = False

    def run(self) -> dict[str, Any]:
        self._load_evidence()
        self._load_deck()
        self._check_case_id()
        self._check_deck_identity()
        pages = self.evidence.get("slides") if isinstance(self.evidence.get("slides"), list) else []
        page_by_number: dict[int, dict[str, Any]] = {}
        for index, page in enumerate(pages):
            if not isinstance(page, dict):
                self.report.error("slide_type", "Each evidence slide must be an object", slide_index=index)
                continue
            number = page.get("output_slide")
            if not is_integer(number) or number < 1:
                self.report.error("output_slide_type", "output_slide must be a positive integer", slide_index=index)
                continue
            if number in page_by_number:
                self.report.error("duplicate_output_slide", f"Duplicate evidence mapping for output slide {number}", slide=number)
                continue
            page_by_number[number] = page
        if self.deck is not None:
            expected_numbers = set(range(1, len(self.deck.slides) + 1))
            for missing in sorted(expected_numbers - set(page_by_number)):
                self.report.error("missing_slide_mapping", f"No evidence record maps output slide {missing}", slide=missing)
            for extra in sorted(set(page_by_number) - expected_numbers):
                self.report.error("slide_mapping_out_of_range", f"Evidence maps nonexistent output slide {extra}", slide=extra)
            for number in sorted(expected_numbers & set(page_by_number)):
                self._check_slide(number, page_by_number[number], self.deck.slides[number - 1])
        else:
            for number, page in sorted(page_by_number.items()):
                self._validate_slide_types(page, number)
        status = "fail" if self.report.errors else "review" if self._semantic_pending() or self.report.warnings else "pass"
        return self._document(status)

    def _load_evidence(self) -> None:
        try:
            document = json.loads(self.evidence_path.read_text(encoding="utf-8"))
            if not isinstance(document, dict):
                raise TypeError(f"Top level must be an object, got {type(document).__name__}")
            self.evidence = document
        except Exception as exc:
            self.report.error("evidence_unreadable", f"Cannot load evidence map: {exc}", evidence=str(self.evidence_path))

    def _load_deck(self) -> None:
        if not self.pptx_path.is_file():
            self.report.error("pptx_missing", f"PPTX does not exist: {self.pptx_path}", pptx=str(self.pptx_path))
            return
        try:
            self.actual_deck_hash = sha256_file(self.pptx_path)
            self.deck = PresentationPackage(self.pptx_path)
            if not self.deck.slides:
                self.report.error("empty_pptx", "PPTX contains no slides")
        except Exception as exc:
            self.report.error("pptx_unreadable", f"Cannot independently inspect PPTX: {exc}", pptx=str(self.pptx_path))
            self.deck = None

    def _check_case_id(self) -> None:
        case_id = self.evidence.get("case_id")
        if not isinstance(case_id, str) or not case_id.strip():
            self.report.error("case_id_type", "Evidence case_id must be a non-empty string")
        case_path = self.input_dir / "case.json"
        if not case_path.is_file():
            self.report.warning("case_id_independent_check_unavailable", "input-dir/case.json is absent; case_id could not be independently compared")
            return
        try:
            case = json.loads(case_path.read_text(encoding="utf-8"))
            if not isinstance(case, dict):
                raise TypeError("case.json top level must be an object")
            expected = case.get("case_id", case.get("id"))
            if not isinstance(expected, str):
                self.report.warning("case_id_absent_from_case", "case.json has no string case_id/id for independent comparison")
            elif case_id != expected:
                self.report.error("case_id_mismatch", f"Evidence case_id {case_id!r} does not match case.json {expected!r}", expected=expected, actual=case_id)
            else:
                self.report.check("case_id", "pass", case_id=case_id)
        except Exception as exc:
            self.report.error("case_unreadable", f"Cannot independently read case.json: {exc}", case=str(case_path))

    def _check_deck_identity(self) -> None:
        count = self.evidence.get("slide_count")
        if not is_integer(count) or count < 0:
            self.report.error("slide_count_type", "slide_count must be a non-negative integer")
        output = self.evidence.get("output_deck")
        if not isinstance(output, dict):
            self.report.error("output_deck_type", "output_deck must be an object")
            output = {}
        if not isinstance(output.get("path"), str) or not output.get("path", "").strip():
            self.report.error("output_deck_path_type", "output_deck.path must be a non-empty string")
        declared_hash = output.get("sha256")
        if not isinstance(declared_hash, str) or not SHA256_RE.fullmatch(declared_hash):
            self.report.error("output_deck_sha256_type", "output_deck.sha256 must be a 64-character hexadecimal string")
        elif self.actual_deck_hash and declared_hash.lower() != self.actual_deck_hash:
            self.report.error(
                "output_deck_sha256_mismatch",
                f"PPTX SHA-256 is {self.actual_deck_hash}, not declared {declared_hash}",
                actual=self.actual_deck_hash,
                declared=declared_hash,
            )
        if self.deck is not None:
            actual = len(self.deck.slides)
            if is_integer(count) and count != actual:
                self.report.error("slide_count_mismatch", f"Evidence declares {count} slides; PPTX contains {actual}", expected=count, actual=actual)
            else:
                self.report.check("pptx_slide_count", "pass", actual=actual)
        if self.actual_deck_hash and isinstance(declared_hash, str) and declared_hash.lower() == self.actual_deck_hash:
            self.report.check("pptx_sha256", "pass", sha256=self.actual_deck_hash)

    def _validate_slide_types(self, page: dict[str, Any], number: int) -> None:
        if not isinstance(page.get("title"), str):
            self.report.error("slide_title_type", "Slide title must be a string", slide=number)
        source_slide = page.get("source_slide")
        if "source_slide" in page and source_slide is not None and (not is_integer(source_slide) or source_slide < 1):
            self.report.error("source_slide_type", "source_slide must be null or a positive integer", slide=number)
        for key in ("bullets", "figures", "evidence", "uncertainties"):
            if not isinstance(page.get(key), list):
                self.report.error("slide_field_type", f"Slide {key} must be an array", slide=number, field=key)
        takeaway = page.get("takeaway")
        if takeaway is not None and not isinstance(takeaway, (str, dict)):
            self.report.error("takeaway_type", "takeaway must be a string, an object with text/claim_ids, or null", slide=number)
        if isinstance(takeaway, dict) and not isinstance(takeaway.get("text"), str):
            self.report.error("takeaway_text_type", "Structured takeaway requires text as a string", slide=number)
        uncertainties = page.get("uncertainties")
        if isinstance(uncertainties, list):
            for index, item in enumerate(uncertainties):
                if not isinstance(item, str):
                    self.report.error("uncertainty_type", "Each uncertainty must be a string", slide=number, uncertainty_index=index)
        mapped = page.get("mapped_existing_text", [])
        if not isinstance(mapped, list):
            self.report.error("mapped_existing_text_type", "mapped_existing_text must be an array", slide=number)

    def _check_slide(self, number: int, page: dict[str, Any], deck_slide: dict[str, Any]) -> None:
        self._validate_slide_types(page, number)
        bullets = page.get("bullets") if isinstance(page.get("bullets"), list) else []
        figures = page.get("figures") if isinstance(page.get("figures"), list) else []
        evidence_items = page.get("evidence") if isinstance(page.get("evidence"), list) else []
        bullet_claims: set[str] = set()
        for index, bullet in enumerate(bullets):
            context = {"slide": number, "bullet_index": index}
            if not isinstance(bullet, dict):
                self.report.error("bullet_type", "Bullet must be an object", **context)
                continue
            if not isinstance(bullet.get("text"), str) or not bullet.get("text", "").strip():
                self.report.error("bullet_text_type", "Bullet text must be a non-empty string", **context)
            ids = bullet.get("claim_ids")
            if not isinstance(ids, list) or any(not isinstance(item, str) or not item.strip() for item in ids):
                self.report.error("bullet_claim_ids_type", "bullet claim_ids must be an array of non-empty strings", **context)
                continue
            if len(ids) != len(set(ids)):
                self.report.error("duplicate_bullet_claim_id", "A bullet repeats a claim_id", **context)
            bullet_claims.update(ids)
        beats = page.get("notes_beats", [])
        if not isinstance(beats, list):
            self.report.error("notes_beats_type", "notes_beats must be an array", slide=number)
            beats = []
        for beat_index, beat in enumerate(beats):
            context = {"slide": number, "beat_index": beat_index}
            if not isinstance(beat, dict):
                self.report.error("notes_beat_type", "Each speaker beat must be an object", **context)
                continue
            ids = beat.get("claim_ids", [])
            if not isinstance(ids, list) or any(not isinstance(item, str) or not item.strip() for item in ids):
                self.report.error("beat_claim_ids_type", "Beat claim_ids must be an array of non-empty strings", **context)
                continue
            if len(ids) != len(set(ids)):
                self.report.error("duplicate_beat_claim_id", "A speaker beat repeats a claim_id", **context)
            bullet_claims.update(ids)
        takeaway = page.get("takeaway")
        takeaway_claims = page.get("takeaway_claim_ids", takeaway.get("claim_ids", []) if isinstance(takeaway, dict) else [])
        if not isinstance(takeaway_claims, list) or any(not isinstance(item, str) or not item.strip() for item in takeaway_claims):
            self.report.error("takeaway_claim_ids_type", "takeaway_claim_ids must be an array of non-empty strings", slide=number)
        else:
            if len(takeaway_claims) != len(set(takeaway_claims)):
                self.report.error("duplicate_takeaway_claim_id", "A structured takeaway repeats a claim_id", slide=number)
            bullet_claims.update(takeaway_claims)
        evidence_claims: set[str] = set()
        for index, item in enumerate(evidence_items):
            self._check_evidence_item(number, index, item, deck_slide, evidence_claims)
        for missing in sorted(bullet_claims - evidence_claims):
            self.report.error("claim_missing_evidence", f"Referenced claim_id {missing!r} has no evidence entry", slide=number, claim_id=missing)
        for unreferenced in sorted(evidence_claims - bullet_claims):
            self.report.error("evidence_missing_bullet", f"Evidence claim_id {unreferenced!r} is not referenced by any bullet, structured takeaway or speaker beat", slide=number, claim_id=unreferenced)
        for index, figure in enumerate(figures):
            self._check_figure(number, index, figure, deck_slide)
        self._check_existing_body(number, page, deck_slide)
        declared_native = [figure for figure in figures if isinstance(figure, dict) and figure.get("kind") in {"table", "chart"}]
        for actual in deck_slide.get("native_visuals", []):
            matched = [figure for figure in declared_native if figure.get("shape_id") == actual.get("shape_id") and figure.get("kind") == actual.get("kind")]
            context = {"slide": number, "shape": actual.get("shape"), "shape_id": actual.get("shape_id"), "object_kind": actual.get("kind")}
            if len(matched) != 1:
                self.report.error("native_visual_registration_count", "Every actual native table/chart must have exactly one kind-matched evidence/review declaration", **context)
            else:
                self.report.check("native_visual_shape_mapped", "pass", **context)
        seen_native_ids: set[tuple[int, str]] = set()
        for index, figure in enumerate(declared_native):
            identity = (figure.get("shape_id"), figure.get("kind"))
            if identity in seen_native_ids:
                self.report.error("native_visual_duplicate_declaration", "Duplicate native shape/kind declaration reuses a source review", slide=number, figure_index=index, shape_id=figure.get("shape_id"), object_kind=figure.get("kind"))
            seen_native_ids.add(identity)
        for item in deck_slide["complex_objects"]:
            self.report.warning(
                "complex_object_needs_review",
                "Complex object was inventoried but its complete scientific text was not mechanically verified",
                slide=number,
                shape=item.get("shape"),
                shape_id=item.get("shape_id"),
                object_kind=item.get("kind"),
                uri=item.get("uri"),
            )

    def _human_review(self, value: Any, context: dict[str, Any]) -> tuple[bool, dict[str, Any] | None]:
        if value is None:
            return False, None
        if not isinstance(value, dict):
            self.report.error("human_review_type", "human_visual_source_review must be an object", **context)
            return False, None
        valid = True
        if value.get("reviewed") is not True:
            valid = False
        if not isinstance(value.get("reviewer"), str) or not value.get("reviewer", "").strip():
            valid = False
        if not isinstance(value.get("reason"), str) or not value.get("reason", "").strip():
            valid = False
        bbox = value.get("bbox")
        if bbox is not None:
            if isinstance(bbox, list):
                bbox_valid = len(bbox) == 4 and all(is_number(item) for item in bbox)
            elif isinstance(bbox, dict):
                bbox_valid = bool(bbox) and all(is_number(item) for item in bbox.values())
            else:
                bbox_valid = False
            if not bbox_valid:
                valid = False
        if not valid:
            self.report.error(
                "invalid_human_visual_review",
                "Human visual waiver requires reviewed:true, non-empty reviewer/reason, and an optional numeric bbox",
                **context,
            )
            return False, value
        return True, value

    def _check_evidence_item(
        self,
        number: int,
        index: int,
        item: Any,
        deck_slide: dict[str, Any],
        evidence_claims: set[str],
    ) -> None:
        context: dict[str, Any] = {"slide": number, "evidence_index": index}
        if not isinstance(item, dict):
            self.report.error("evidence_item_type", "Evidence entry must be an object", **context)
            self.claim_reviews.append({**context, "claim_id": None, "semantic_review": {"status": "invalid", "reviewer": None, "claim_supported": False}})
            return
        claim_id = item.get("claim_id")
        claim = item.get("claim")
        quote = item.get("quote")
        if not isinstance(claim_id, str) or not claim_id.strip():
            self.report.error("claim_id_required", "Evidence claim_id is required and must be a non-empty string", **context)
            claim_id = None
        else:
            context["claim_id"] = claim_id
            if claim_id in evidence_claims:
                self.report.error("duplicate_evidence_claim_id", f"Duplicate evidence for claim_id {claim_id!r}", **context)
            evidence_claims.add(claim_id)
        if not isinstance(claim, str) or not claim.strip():
            self.report.error("claim_required", "Evidence claim is required and must be a non-empty string", **context)
        if not isinstance(quote, str) or not quote.strip():
            self.report.error("quote_required", "Evidence quote is required and must be a non-empty string", **context)
        page = item.get("page")
        if not is_integer(page) or page < 1:
            self.report.error("evidence_page_type", "Evidence page must be a positive integer", **context)
            page = None
        if not isinstance(item.get("source_file"), str) or not item.get("source_file", "").strip():
            self.report.error("evidence_source_required", "Evidence source_file is required and must be a non-empty string", **context)
        section = item.get("section")
        if section is not None and not isinstance(section, str):
            self.report.error("evidence_section_type", "Evidence section must be a string or null", **context)
        human_valid, human_record = self._human_review(item.get("human_visual_source_review"), context)
        if "source_sha256" in item and item.get("source_sha256") is None:
            self.report.error("source_sha256_type", "source_sha256 must be a hexadecimal string when supplied", **context)
        source_path = self.sources.resolve(item.get("source_file"), context)
        source_record = self.sources.inspect(source_path, item.get("source_sha256"), context) if source_path else None
        source_check: dict[str, Any] = {**context, "source_file": item.get("source_file"), "page": page, "quote_status": "not_checked"}
        if source_path and source_record:
            source_check["resolved_path"] = str(source_path)
            source_check["actual_sha256"] = source_record["sha256"]
            if source_path.suffix.lower() == ".pdf":
                if page is not None:
                    metadata = self._pdf_info(source_path, context)
                    if isinstance(metadata.get("pages"), int) and page > metadata["pages"]:
                        self.report.error(
                            "pdf_page_out_of_range",
                            f"Requested PDF page {page}, but pdfinfo reports {metadata['pages']} pages",
                            source_file=source_record["relative_path"],
                            pdf_pages=metadata["pages"],
                            **context,
                        )
                    extraction = self._pdf_text(source_path, page, context)
                    source_check["extraction"] = {key: value for key, value in extraction.items() if key != "text"}
                    self._match_quote(quote, extraction, human_valid, source_check, context)
            else:
                text_record = self._non_pdf_text(source_path, context)
                source_check["extraction"] = {key: value for key, value in text_record.items() if key != "text"}
                self._match_quote(quote, text_record, human_valid, source_check, context)
        if human_record is not None:
            source_check["human_visual_source_review"] = human_record
        self.source_checks.append(source_check)
        if isinstance(claim, str) and claim.strip():
            normalized_claim = normalized_text(claim)
            on_slide = normalized_claim in deck_slide["search_text"]
            in_notes = normalized_claim in deck_slide.get("notes_text", "")
            if not on_slide and not in_notes:
                self.report.error(
                    "claim_absent_from_pptx",
                    "Normalized claim text is absent from this output slide's body/takeaway/title and notes",
                    **context,
                )
            self.report.check(
                "claim_text_location",
                "pass" if on_slide or in_notes else "fail",
                **context,
                location="slide" if on_slide else "notes" if in_notes else "absent",
            )
        review = item.get("semantic_review")
        if review is not None and not isinstance(review, dict):
            self.report.error("semantic_review_type", "semantic_review must be an object when supplied", **context)
            review = None
        review_valid = (
            isinstance(review, dict)
            and review.get("status") == "reviewed"
            and review.get("reviewer") == "agent"
            and review.get("claim_supported") is True
        )
        self.claim_reviews.append(
            {
                **context,
                "semantic_review": review if review_valid else {
                    "status": "pending",
                    "reviewer": review.get("reviewer") if isinstance(review, dict) else None,
                    "claim_supported": review.get("claim_supported") if isinstance(review, dict) else None,
                    "reason": "Exact reviewed/agent/claim_supported:true attestation is required",
                },
                "review_complete": review_valid,
            }
        )

    def _match_quote(
        self,
        quote: Any,
        extraction: dict[str, Any],
        human_valid: bool,
        source_check: dict[str, Any],
        context: dict[str, Any],
    ) -> None:
        if not isinstance(quote, str) or not quote.strip():
            source_check["quote_status"] = "invalid_quote"
            return
        if extraction.get("fatal"):
            source_check["quote_status"] = "extraction_failed"
            return
        matched = normalized_text(quote) in normalized_text(extraction.get("text", ""))
        if matched:
            source_check["quote_status"] = "matched"
            self.report.check("verbatim_quote", "pass", **context)
            return
        sparse = not normalized_text(extraction.get("text", ""))
        source_check["extracted_non_whitespace_characters"] = len("".join(str(extraction.get("text", "")).split()))
        if human_valid:
            source_check["quote_status"] = "human_visual_waiver"
            self.report.check(
                "verbatim_quote",
                "waived_by_human_visual_review",
                **context,
                reason="empty_or_scanned_text" if sparse else "normalized_quote_mismatch",
            )
            return
        source_check["quote_status"] = "empty_or_scanned_text" if sparse else "normalized_quote_mismatch"
        self.report.error(
            "pdf_text_empty_or_scanned" if sparse else "quote_mismatch",
            (
                "No text was extracted from the cited page; an explicit valid human_visual_source_review is required"
                if sparse
                else "Normalized verbatim quote does not occur in the actually extracted source text; human visual review is required to waive this"
            ),
            **context,
        )

    def _pdf_info(self, path: Path, context: dict[str, Any]) -> dict[str, Any]:
        if path in self.pdf_info_cache:
            return self.pdf_info_cache[path]
        executable = shutil.which("pdfinfo")
        record: dict[str, Any] = {"tool": "pdfinfo", "executable": executable, "pages": None}
        if not executable:
            record.update({"status": "unavailable", "fatal": True})
            self.report.error("pdfinfo_unavailable", "pdfinfo is required to validate PDF page bounds", **context)
        else:
            try:
                completed = subprocess.run(
                    [executable, str(path)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60, check=False
                )
                stderr = completed.stderr.decode("utf-8", errors="replace")[-4000:]
                record.update({"returncode": completed.returncode, "stderr": stderr})
                if completed.returncode != 0:
                    record.update({"status": "failed", "fatal": True})
                    self.report.error("pdfinfo_failed", f"pdfinfo failed for {path.name}: {stderr}", **context)
                else:
                    stdout = completed.stdout.decode("utf-8", errors="replace")
                    match = re.search(r"^Pages:\s*(\d+)\s*$", stdout, flags=re.MULTILINE)
                    if not match:
                        record.update({"status": "failed", "fatal": True})
                        self.report.error("pdfinfo_page_count_missing", f"pdfinfo returned no page count for {path.name}", **context)
                    else:
                        record.update({"status": "ok", "pages": int(match.group(1))})
            except (OSError, subprocess.TimeoutExpired) as exc:
                record.update({"status": "failed", "fatal": True, "error": str(exc)})
                self.report.error("pdfinfo_failed", f"pdfinfo could not inspect {path.name}: {exc}", **context)
        self.pdf_info_cache[path] = record
        return record

    def _pdf_text(self, path: Path, page: int, context: dict[str, Any]) -> dict[str, Any]:
        key = (path, page)
        if key in self.pdf_text_cache:
            return self.pdf_text_cache[key]
        executable = shutil.which("pdftotext")
        record: dict[str, Any] = {"tool": "pdftotext", "arguments": ["-f", page, "-l", page, "-layout"], "text": ""}
        if not executable:
            record.update({"status": "unavailable", "fatal": True})
            self.report.error("pdftotext_unavailable", "pdftotext is required for real page-specific quote extraction", **context)
        else:
            try:
                completed = subprocess.run(
                    [executable, "-f", str(page), "-l", str(page), "-layout", str(path), "-"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    timeout=90,
                    check=False,
                )
                stderr = completed.stderr.decode("utf-8", errors="replace")[-4000:]
                record.update({"returncode": completed.returncode, "stderr": stderr})
                if completed.returncode != 0:
                    record.update({"status": "failed", "fatal": True})
                    self.report.error("pdftotext_failed", f"pdftotext failed for {path.name} page {page}: {stderr}", **context)
                else:
                    record.update({"status": "ok", "text": completed.stdout.decode("utf-8", errors="replace")})
            except (OSError, subprocess.TimeoutExpired) as exc:
                record.update({"status": "failed", "fatal": True, "error": str(exc)})
                self.report.error("pdftotext_failed", f"pdftotext could not read {path.name} page {page}: {exc}", **context)
        self.pdf_text_cache[key] = record
        return record

    def _non_pdf_text(self, path: Path, context: dict[str, Any]) -> dict[str, Any]:
        if path in self.text_cache:
            return self.text_cache[path]
        try:
            raw = path.read_bytes()
            try:
                text = raw.decode("utf-8-sig")
                decoding = "utf-8-sig"
            except UnicodeDecodeError:
                text = raw.decode("utf-8", errors="replace")
                decoding = "utf-8-with-replacement"
                self.report.warning("source_decode_replacement", "Non-PDF source is not clean UTF-8; replacement characters were used for quote matching", **context)
            record = {"status": "ok", "tool": "direct_text_read", "decoding": decoding, "text": text}
        except OSError as exc:
            record = {"status": "failed", "fatal": True, "text": ""}
            self.report.error("text_source_unreadable", f"Cannot read non-PDF text source: {exc}", **context)
        self.text_cache[path] = record
        return record

    def _check_chart_data_points(self, number: int, index: int, figure: dict[str, Any], actual: dict[str, Any]) -> None:
        context: dict[str, Any] = {"slide": number, "figure_index": index, "shape_id": actual.get("shape_id")}
        chart_data = actual.get("chart_data")
        if not isinstance(chart_data, dict) or not isinstance(chart_data.get("series"), list):
            self.report.error("native_chart_cache_unavailable", "Actual PPTX chart series/cache values cannot be verified", chart_data_error=actual.get("chart_data_error"), **context)
            return
        actual_points: dict[tuple[int, int], float] = {}
        for series in chart_data["series"]:
            series_index = series.get("series_index")
            values = series.get("values", [])
            if not values:
                self.report.error("native_chart_empty_series", "Series contains no cached numeric points for verification", series_index=series_index, **context)
            for value_node in values:
                if not is_integer(value_node.get("index")):
                    self.report.error("native_chart_point_index", "Cached chart point has no valid numeric index", series_index=series_index, **context)
                    continue
                identity = (series_index, value_node["index"])
                if identity in actual_points:
                    self.report.error("native_chart_duplicate_actual_point", "Actual chart duplicates a series/point index", series_index=series_index, point_index=value_node["index"], **context)
                    continue
                try:
                    actual_value = float(value_node.get("raw", ""))
                    if not math.isfinite(actual_value):
                        raise ValueError("Non-finite chart value")
                    actual_points[identity] = actual_value
                except (TypeError, ValueError):
                    self.report.error("native_chart_value_not_numeric", "Actual cached chart point is not numeric", series_index=series_index, point_index=value_node["index"], raw=value_node.get("raw"), **context)
        declared = figure.get("data_points")
        if not isinstance(declared, list):
            self.report.error("native_chart_data_points_type", "Chart data_points must be an array with one reviewed source record per actual series point", **context)
            declared = []
        declared_targets: dict[tuple[int, int], int] = {}
        for point_index, datum in enumerate(declared):
            identity = self._check_chart_datum(number, index, point_index, datum, actual_points, context)
            if identity is None:
                continue
            if identity in declared_targets:
                self.report.error("native_chart_duplicate_datum_declaration", "One source review is being reused for the same chart point rather than proving distinct coverage", series_index=identity[0], point_index=identity[1], **context)
            declared_targets[identity] = point_index
        for series_index, point_index in actual_points:
            if (series_index, point_index) not in declared_targets:
                self.report.error("native_chart_point_needs_source", "Actual numeric chart point lacks a matching reviewed data_point", series_index=series_index, point_index=point_index, **context)
        for series_index, point_index in declared_targets:
            if (series_index, point_index) not in actual_points:
                self.report.error("native_chart_datum_target_missing", "Reviewed data_point has no matching actual cached value in this PPTX chart", series_index=series_index, point_index=point_index, **context)

    def _check_chart_datum(
        self,
        number: int,
        figure_index: int,
        datum_index: int,
        datum: Any,
        actual_points: dict[tuple[int, int], float],
        parent_context: dict[str, Any],
    ) -> tuple[int, int] | None:
        context = {**parent_context, "datum_index": datum_index}
        record: dict[str, Any] = {**context, "review_complete": False, "source_supported_by_literal": None}
        self.data_point_checks.append(record)
        if not isinstance(datum, dict):
            self.report.error("native_chart_datum_type", "Chart data point must be an object", **context)
            record["error"] = "invalid datum type"
            return None
        series_index, point_index = datum.get("series_index"), datum.get("point_index")
        if not is_integer(series_index) or series_index < 0 or not is_integer(point_index) or point_index < 0:
            self.report.error("native_chart_datum_indexes", "series_index and point_index must be nonnegative integers", **context)
            return None
        context.update({"series_index": series_index, "point_index": point_index})
        record.update({"series_index": series_index, "point_index": point_index})
        expected = datum.get("value")
        if not is_number(expected):
            self.report.error("native_chart_datum_value", "Expected chart value must be a finite JSON number", **context)
            expected = None
        actual_value = actual_points.get((series_index, point_index))
        if expected is not None and actual_value is not None:
            matches = math.isclose(actual_value, expected, rel_tol=1e-9, abs_tol=1e-9)
            record["actual_value"] = actual_value
            record["declared_value"] = expected
            record["actual_matches_declaration"] = matches
            self.report.check("native_chart_actual_value", "pass" if matches else "fail", **context)
            if not matches:
                self.report.error("native_chart_value_mismatch", "Declared value differs from actual cached PPTX chart point", actual_value=actual_value, expected_value=expected, **context)
        support_type = datum.get("support_type", "direct")
        if support_type not in {"direct", "computed", "read_off"}:
            self.report.error("native_chart_support_type", "support_type must be direct, computed or read_off", **context)
            support_type = "direct"
        record["support_type"] = support_type
        if support_type != "direct" and not isinstance(datum.get("derivation_note"), str):
            self.report.error("native_chart_derivation_required", "Computed/read-off values require a concrete derivation_note; don't present them as direct source literals", **context)
        elif support_type != "direct" and not datum.get("derivation_note", "").strip():
            self.report.error("native_chart_derivation_empty", "Computed/read-off derivation_note cannot be empty", **context)
        quote = datum.get("quote")
        if not isinstance(quote, str) or not quote.strip():
            self.report.error("native_chart_source_quote_required", "Each numeric point needs a nonempty source quote", **context)
        source_path = self.sources.resolve(datum.get("source_file"), context)
        source_record = self.sources.inspect(source_path, datum.get("source_sha256"), context) if source_path else None
        source_check = {**context, "source_file": datum.get("source_file"), "page": datum.get("page"), "quote_status": "not_checked"}
        if not is_integer(datum.get("page")) or datum["page"] < 1:
            self.report.error("native_chart_source_page", "Each numeric point requires a positive source page", **context)
        human_valid, human_record = self._human_review(datum.get("human_visual_source_review"), context)
        if source_path and source_record and is_integer(datum.get("page")) and datum["page"] > 0:
            if source_path.suffix.lower() == ".pdf":
                metadata = self._pdf_info(source_path, context)
                if isinstance(metadata.get("pages"), int) and datum["page"] > metadata["pages"]:
                    self.report.error("native_chart_pdf_page_out_of_range", "Chart datum source page is outside the actual PDF", source_file=source_record["relative_path"], pdf_pages=metadata["pages"], **context)
                extraction = self._pdf_text(source_path, datum["page"], context)
            else:
                extraction = self._non_pdf_text(source_path, context)
            source_check["extraction"] = {key: value for key, value in extraction.items() if key != "text"}
            self._match_quote(quote, extraction, human_valid, source_check, context)
            if support_type == "direct" and isinstance(expected, (int, float)) and source_check.get("quote_status") in {"matched", "human_visual_waiver"}:
                literal_supported = any(math.isclose(value, expected, rel_tol=1e-9, abs_tol=1e-9) for value in numeric_values(quote))
                record["source_supported_by_literal"] = literal_supported
                self.report.check("native_chart_source_literal", "pass" if literal_supported else "fail", **context)
                if not literal_supported:
                    self.report.error("native_chart_point_not_in_quote", "Direct chart value does not appear in its own registered source quote; use computed/read_off only with a concrete derivation_note", expected_value=expected, **context)
        if human_record is not None:
            source_check["human_visual_source_review"] = human_record
        self.source_checks.append(source_check)
        review = datum.get("semantic_review")
        valid_review = isinstance(review, dict) and review.get("status") == "reviewed" and review.get("reviewer") == "agent" and review.get("claim_supported") is True
        record["semantic_review"] = review if valid_review else {"status": "pending", "claim_supported": review.get("claim_supported") if isinstance(review, dict) else None}
        record["review_complete"] = valid_review
        self.report.check("native_chart_semantic_review", "pass" if valid_review else "pending", **context)
        return series_index, point_index

    def _check_table_data_rows(self, number: int, index: int, figure: dict[str, Any], actual: dict[str, Any]) -> None:
        context: dict[str, Any] = {"slide": number, "figure_index": index, "shape_id": actual.get("shape_id")}
        table_data = actual.get("table_data", {})
        all_rows = table_data.get("rows") if isinstance(table_data, dict) else None
        if not isinstance(all_rows, list) or not all_rows or not all(isinstance(row, list) for row in all_rows):
            self.report.error("native_table_cells_unavailable", "Actual PPTX table cells are missing or unreadable", table_data_error=actual.get("table_data_error"), **context)
            return
        headers = figure.get("columns")
        if not isinstance(headers, list) or not all(isinstance(value, str) for value in headers):
            self.report.error("native_table_header_declaration", "A built native table must register its textual columns so the data rows cannot be misaligned", **context)
            return
        normalized_headers = [normalized_text(value).casefold() for value in headers]
        normalized_actual_headers = [normalized_text(value).casefold() for value in all_rows[0]]
        if normalized_headers != normalized_actual_headers:
            self.report.error("native_table_header_mismatch", "Actual table header differs from registered columns; row-wise source alignment is unsafe", declared_columns=headers, actual_columns=all_rows[0], **context)
        actual_rows = all_rows[1:]
        if not actual_rows:
            self.report.error("native_table_empty_data_rows", "Actual table has a header but no data rows to verify", **context)
        declared = figure.get("data_points")
        if not isinstance(declared, list):
            self.report.error("native_table_data_rows_type", "Native table data_points must contain one source-supported record per data row (excluding the header)", **context)
            declared = []
        covered: set[int] = set()
        for declaration_index, row in enumerate(declared):
            row_index = self._check_table_data_row(number, index, declaration_index, row, actual_rows, context)
            if row_index is None:
                continue
            if row_index in covered:
                self.report.error("native_table_duplicate_row_review", "One table row has duplicate data_points declarations", row_index=row_index, **context)
            covered.add(row_index)
        for row_index in range(len(actual_rows)):
            if row_index not in covered:
                self.report.error("native_table_row_needs_source", "Actual table data row has no matching reviewed source declaration", row_index=row_index, **context)
        for row_index in covered - set(range(len(actual_rows))):
            self.report.error("native_table_row_target_missing", "Reviewed table row does not exist in the actual PPTX", row_index=row_index, **context)

    def _check_table_data_row(
        self,
        number: int,
        figure_index: int,
        declaration_index: int,
        row: Any,
        actual_rows: list[list[str]],
        parent_context: dict[str, Any],
    ) -> int | None:
        context = {**parent_context, "table_data_declaration_index": declaration_index}
        record: dict[str, Any] = {**context, "kind": "native_table_data_row", "review_complete": False, "source_supported_by_literal": None}
        self.data_point_checks.append(record)
        if not isinstance(row, dict) or not is_integer(row.get("row_index")) or row.get("row_index") < 0:
            self.report.error("native_table_row_index", "Each data row needs a nonnegative zero-based row_index, excluding the header", **context)
            return None
        row_index = row["row_index"]
        context["row_index"] = row_index
        record["row_index"] = row_index
        values = row.get("values")
        expected_values = [str(value) for value in values] if isinstance(values, list) and all(isinstance(value, str) or is_number(value) for value in values) else None
        actual_values = actual_rows[row_index] if row_index < len(actual_rows) else []
        normalized_expected = [normalized_text(value).casefold() for value in expected_values] if expected_values is not None else None
        normalized_actual = [normalized_text(value).casefold() for value in actual_values]
        if expected_values is None or not expected_values:
            self.report.error("native_table_row_values", "Every table row needs a nonempty values array with text/finite numeric cells", **context)
        elif normalized_expected != normalized_actual:
            self.report.error("native_table_cells_mismatch", "Declared row values differ from actual table cells", declared_values=expected_values, actual_values=actual_values, **context)
        record["declared_values"] = expected_values
        record["actual_values"] = actual_values
        record["actual_matches_declaration"] = normalized_expected == normalized_actual if normalized_expected is not None else False
        support_type = row.get("support_type", "direct")
        if support_type not in {"direct", "computed", "read_off"}:
            self.report.error("native_table_support_type", "support_type must be direct, computed or read_off", **context)
            support_type = "direct"
        record["support_type"] = support_type
        if support_type != "direct" and (not isinstance(row.get("derivation_note"), str) or not row.get("derivation_note", "").strip()):
            self.report.error("native_table_derivation_required", "Computed/read-off table rows require a concrete derivation_note", **context)
        quote = row.get("quote")
        if not isinstance(quote, str) or not quote.strip():
            self.report.error("native_table_source_quote_required", "Every table data row needs its own nonempty source quote", **context)
        if not is_integer(row.get("page")) or row["page"] < 1:
            self.report.error("native_table_source_page", "Each table row requires a positive source page", **context)
        source_path = self.sources.resolve(row.get("source_file"), context)
        source_record = self.sources.inspect(source_path, row.get("source_sha256"), context) if source_path else None
        human_valid, human_record = self._human_review(row.get("human_visual_source_review"), context)
        source_check = {**context, "source_file": row.get("source_file"), "page": row.get("page"), "quote_status": "not_checked"}
        if source_path and source_record and is_integer(row.get("page")) and row["page"] > 0:
            if source_path.suffix.lower() == ".pdf":
                metadata = self._pdf_info(source_path, context)
                if isinstance(metadata.get("pages"), int) and row["page"] > metadata["pages"]:
                    self.report.error("native_table_pdf_page_out_of_range", "Table row source page is outside the actual PDF", source_file=source_record["relative_path"], pdf_pages=metadata["pages"], **context)
                extraction = self._pdf_text(source_path, row["page"], context)
            else:
                extraction = self._non_pdf_text(source_path, context)
            source_check["extraction"] = {key: value for key, value in extraction.items() if key != "text"}
            self._match_quote(quote, extraction, human_valid, source_check, context)
        if support_type == "direct" and expected_values and source_check.get("quote_status") in {"matched", "human_visual_waiver"}:
            normalized_quote = normalized_text(quote).casefold()
            quote_numbers = numeric_values(quote)
            check_results = []
            for column_index, value in enumerate(expected_values):
                try:
                    numeric_expected = float(value.replace(",", "").strip())
                    supported = is_number(numeric_expected) and any(math.isclose(candidate, numeric_expected, rel_tol=1e-9, abs_tol=1e-9) for candidate in quote_numbers)
                except ValueError:
                    supported = normalized_text(value).casefold() in normalized_quote
                check_results.append({"column": column_index, "value": value, "supported_by_quote": supported})
                if not supported:
                    self.report.error("native_table_value_not_in_quote", "Direct table row value does not occur in its own registered source quote", column=column_index, value=value, **context)
            record["cell_literal_checks"] = check_results
            record["source_supported_by_literal"] = all(item["supported_by_quote"] for item in check_results)
        if human_record is not None:
            source_check["human_visual_source_review"] = human_record
        self.source_checks.append(source_check)
        review = row.get("semantic_review")
        valid_review = isinstance(review, dict) and review.get("status") == "reviewed" and review.get("reviewer") == "agent" and review.get("claim_supported") is True
        record["semantic_review"] = review if valid_review else {"status": "pending", "claim_supported": review.get("claim_supported") if isinstance(review, dict) else None}
        record["review_complete"] = valid_review
        self.report.check("native_table_row_semantic_review", "pass" if valid_review else "pending", **context)
        return row_index

    def _figure_path(self, raw_path: str) -> Path:
        candidate = Path(raw_path).expanduser()
        if candidate.is_absolute():
            return safe_resolve(candidate)
        evidence_relative = self.evidence_path.parent / candidate
        if evidence_relative.exists():
            return safe_resolve(evidence_relative)
        return safe_resolve(self.input_dir / candidate)

    def _check_figure(self, number: int, index: int, figure: Any, deck_slide: dict[str, Any]) -> None:
        context: dict[str, Any] = {"slide": number, "figure_index": index}
        if not isinstance(figure, dict):
            self.report.error("figure_type", "Figure entry must be an object", **context)
            return
        kind = figure.get("kind", "figure")
        if kind not in {"figure", "table", "chart"}:
            self.report.error("visual_kind_type", f"Unsupported visual kind: {kind!r}", **context)
            return
        is_raster = kind == "figure"
        raw_path = figure.get("path")
        declared_hash = figure.get("sha256")
        status = figure.get("status")
        source = figure.get("source")
        if is_raster and (not isinstance(raw_path, str) or not raw_path.strip()):
            self.report.error("figure_path_type", "Figure path must be a non-empty string", **context)
        if is_raster and (not isinstance(declared_hash, str) or not SHA256_RE.fullmatch(declared_hash)):
            self.report.error("figure_sha256_type", "Figure sha256 must be a 64-character hexadecimal string", **context)
        if not isinstance(status, str) or not status:
            self.report.error("figure_status_type", "Figure status must be a non-empty string", **context)
        elif status != "inserted":
            self.report.error("figure_not_inserted", f"Figure status is {status!r}, not 'inserted'", **context)
        if not isinstance(source, dict):
            self.report.error("figure_source_type", "Figure source must be an object", **context)
            source = {}
        source_path = self.sources.resolve(source.get("source_file"), context)
        page = source.get("page")
        if not is_integer(page) or page < 1:
            self.report.error("figure_source_page_type", "Figure source page must be a positive integer", **context)
            page = None
        for key in ("section", "figure", "table"):
            if key in source and source[key] is not None and not isinstance(source[key], str):
                self.report.error("figure_source_locator_type", f"Figure source {key} must be a string or null", **context)
        if "source_sha256" in source and source.get("source_sha256") is None:
            self.report.error("source_sha256_type", "Figure source_sha256 must be a hexadecimal string when supplied", **context)
        if source_path:
            source_record = self.sources.inspect(source_path, source.get("source_sha256"), context)
            if source_record and source_path.suffix.lower() == ".pdf" and page is not None:
                metadata = self._pdf_info(source_path, context)
                if isinstance(metadata.get("pages"), int) and page > metadata["pages"]:
                    self.report.error(
                        "pdf_page_out_of_range",
                        f"Figure cites PDF page {page}, but pdfinfo reports {metadata['pages']} pages",
                        source_file=source_record["relative_path"],
                        pdf_pages=metadata["pages"],
                        **context,
                    )
        if not is_raster:
            shape_id = figure.get("shape_id")
            if not is_integer(shape_id) or shape_id < 1:
                self.report.error("native_visual_shape_id", f"Native {kind} needs its inserted integer shape_id", **context)
            matching_actual = [item for item in deck_slide.get("native_visuals", []) if item.get("shape_id") == shape_id and item.get("kind") == kind]
            if len(matching_actual) != 1:
                self.report.error("native_visual_shape_mismatch", f"Native evidence {kind} shape_id={shape_id!r} does not match exactly one actual native object of that kind on this slide", **context)
            review = figure.get("native_visual_review")
            review_valid = isinstance(review, dict) and review.get("reviewed") is True and review.get("reviewer") == "agent" and review.get("source_supported") is True
            if not review_valid:
                self.report.warning(
                    "native_visual_review_pending",
                    f"Native {kind} requires agent review confirming every source-supported cell/series, not only source existence",
                    **context,
                )
            if kind == "chart" and len(matching_actual) == 1:
                self._check_chart_data_points(number, index, figure, matching_actual[0])
            elif kind == "table" and len(matching_actual) == 1:
                self._check_table_data_rows(number, index, figure, matching_actual[0])
            self.figure_checks.append({
                **context,
                "kind": kind,
                "source": source,
                "shape_id": shape_id,
                "native_visual_review": review if review_valid else None,
                "data_point_count": len(figure.get("data_points", [])) if isinstance(figure.get("data_points"), list) else None,
                "image_association": "not_applicable_native_editable_visual",
            })
            return
        actual_hash = None
        resolved_figure = None
        if isinstance(raw_path, str) and raw_path.strip():
            resolved_figure = self._figure_path(raw_path)
            if not resolved_figure.is_file():
                self.report.error("figure_missing", f"Figure file does not exist: {resolved_figure}", **context)
            else:
                try:
                    actual_hash = sha256_file(resolved_figure)
                    if isinstance(declared_hash, str) and declared_hash.lower() != actual_hash:
                        self.report.error("figure_sha256_mismatch", f"Figure file hash is {actual_hash}, not declared {declared_hash}", **context)
                except OSError as exc:
                    self.report.error("figure_hash_failed", f"Cannot hash figure: {exc}", **context)
        check: dict[str, Any] = {**context, "path": str(resolved_figure) if resolved_figure else raw_path, "actual_sha256": actual_hash, "image_association": "not_checked"}
        if actual_hash and status == "inserted":
            source_sha1 = sha1_bytes(resolved_figure.read_bytes())
            pictures = deck_slide["pictures"]
            requested_shape_id = figure.get("shape_id")
            if requested_shape_id is not None and not is_integer(requested_shape_id):
                self.report.error("figure_shape_id_type", "Figure shape_id must be an integer when supplied", **context)
                requested_shape_id = None
            if requested_shape_id is not None:
                matches = [picture for picture in pictures if picture.get("shape_id") == requested_shape_id]
            else:
                matches = [picture for picture in pictures if picture.get("image_sha1") == source_sha1]
            if not matches:
                self.report.error(
                    "pptx_image_not_associated",
                    "No PPTX picture on this slide matches the insertion shape_id/source image SHA-1",
                    expected_image_sha1=source_sha1,
                    shape_id=requested_shape_id,
                    **context,
                )
                check["image_association"] = "missing"
            else:
                match = matches[0]
                if match.get("image_sha1") != source_sha1:
                    self.report.error(
                        "pptx_image_sha1_mismatch",
                        "Insertion shape_id exists, but its image.sha1 differs from the registered source image blob",
                        expected_image_sha1=source_sha1,
                        actual_image_sha1=match.get("image_sha1"),
                        shape_id=requested_shape_id,
                        **context,
                    )
                    check["image_association"] = "hash_mismatch"
                else:
                    check.update(
                        {
                            "image_association": "matched",
                            "image_sha1": source_sha1,
                            "pptx_shape_id": match.get("shape_id"),
                            "pptx_package_path": match.get("package_path"),
                            "cropping_preserved_as_source_path_hash": True,
                        }
                    )
                    self.report.check("pptx_image_association", "pass", **context, shape_id=match.get("shape_id"), image_sha1=source_sha1)
        self.figure_checks.append(check)

    def _check_existing_body(self, number: int, page: dict[str, Any], deck_slide: dict[str, Any]) -> None:
        registered: list[str] = []
        bullets = page.get("bullets") if isinstance(page.get("bullets"), list) else []
        for bullet in bullets:
            if isinstance(bullet, dict) and isinstance(bullet.get("text"), str):
                registered.append(bullet["text"])
        if isinstance(page.get("takeaway"), str):
            registered.append(page["takeaway"])
        mapped = page.get("mapped_existing_text", [])
        if isinstance(mapped, list):
            for index, item in enumerate(mapped):
                if isinstance(item, str):
                    registered.append(item)
                elif isinstance(item, dict) and isinstance(item.get("text"), str):
                    registered.append(item["text"])
                else:
                    self.report.error(
                        "mapped_existing_text_item_type",
                        "mapped_existing_text items must be strings or objects with string text",
                        slide=number,
                        mapped_index=index,
                    )
        normalized_registered = [normalized_text(item) for item in registered if normalized_text(item)]
        for paragraph in deck_slide["paragraphs"]:
            if paragraph["excluded_from_body_audit"]:
                continue
            candidate = paragraph["normalized"]
            covered = bool(candidate) and any(candidate in registered_item for registered_item in normalized_registered)
            record = {
                "slide": number,
                "shape": paragraph["shape"],
                "location": paragraph["location"],
                "kind": paragraph["kind"],
                "text": paragraph["text"],
                "status": "covered" if covered else "unregistered",
            }
            self.body_checks.append(record)
            if not covered:
                self.report.error(
                    "unregistered_existing_body_text",
                    "PPTX body/table paragraph is not covered by bullets, takeaway, or explicit mapped_existing_text",
                    slide=number,
                    shape=paragraph["shape"],
                    location=paragraph["location"],
                    text=paragraph["text"],
                )

    def _semantic_pending(self) -> bool:
        return any(not item.get("review_complete") for item in self.claim_reviews) or any(not item.get("review_complete") for item in self.data_point_checks)

    def _document(self, status: str) -> dict[str, Any]:
        pending = [item for item in self.claim_reviews if not item.get("review_complete")]
        pending_points = [item for item in self.data_point_checks if not item.get("review_complete")]
        chart_points = [item for item in self.data_point_checks if "series_index" in item]
        pending_chart_points = [item for item in pending_points if "series_index" in item]
        table_rows = [item for item in self.data_point_checks if item.get("kind") == "native_table_data_row"]
        mechanical_status = "fail" if self.report.errors else "pass_with_warnings" if self.report.warnings else "pass"
        return {
            "schema_version": "1.0",
            "created_utc": utc_now(),
            "status": status,
            "case_id": self.evidence.get("case_id"),
            "evidence": str(self.evidence_path),
            "pptx": str(self.pptx_path),
            "pptx_actual_sha256": self.actual_deck_hash,
            "input_dir": str(self.input_dir),
            "inventory": str(self.inventory_path) if self.inventory_path else None,
            "mechanical_checks": {
                "status": mechanical_status,
                "errors": self.report.errors,
                "warnings": self.report.warnings,
                "checks": self.report.checks,
                "source_quote_checks": self.source_checks,
                "figure_checks": self.figure_checks,
                "existing_body_checks": self.body_checks,
                "native_chart_data_point_checks": chart_points,
                "native_table_data_row_checks": table_rows,
                "actual_slide_count": len(self.deck.slides) if self.deck else None,
                "pptx_package_parts": self.deck.part_count if self.deck else None,
            },
            "agent_semantic_review": {
                "status": "reviewed" if self.claim_reviews and not pending else "complete_no_claims" if not self.claim_reviews else "required",
                "required_attestation": {"status": "reviewed", "reviewer": "agent", "claim_supported": True},
                "all_claims_reviewed": not pending,
                "claims": self.claim_reviews,
                "pending_claims": [{"slide": item.get("slide"), "claim_id": item.get("claim_id")} for item in pending],
                "chart_data_points": chart_points,
                "pending_chart_data_points": [{"slide": item.get("slide"), "shape_id": item.get("shape_id"), "series_index": item.get("series_index"), "point_index": item.get("point_index")} for item in pending_chart_points],
                "all_chart_data_points_reviewed": not pending_chart_points,
                "table_data_rows": table_rows,
                "note": "Mechanical text, value and quote matches do not establish semantic entailment. The agent must inspect each claim/datum and original source. Computed/read-off values require a derivation note.",
            },
            "summary": {
                "errors": len(self.report.errors),
                "warnings": len(self.report.warnings),
                "claims": len(self.claim_reviews),
                "pending_semantic_reviews": len(pending) + len(pending_points),
                "figures": len(self.figure_checks),
                "native_chart_data_points": len(chart_points),
                "pending_native_chart_data_reviews": len(pending_chart_points),
                "native_table_data_rows": len(table_rows),
                "native_visual_data_reviews": len(self.data_point_checks),
                "body_paragraphs_checked": len(self.body_checks),
            },
            "success_gate": {
                "accepted": status == "pass",
                "rule": "Only status pass is accepted. Mechanical fail exits 2; review exits 0 but must be rejected by the final success gate.",
            },
            "limitations": [
                "Quote matching establishes verbatim source location, not whether the source entails the claim.",
                "Claim text may be located on the slide or in notes; this does not prove scientific support.",
                "Cropped images retain registered path SHA-256 and embedded blob SHA-1; visual crop correctness still needs review.",
                "Complex chart/OLE/diagram content and visual rendering require separate inspection.",
            ],
        }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments without assuming a fixed installation root."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, required=True, help="Evidence map JSON")
    parser.add_argument("--input-dir", type=Path, required=True, help="Root containing original input files")
    parser.add_argument("--pptx", type=Path, required=True, help="Output PPTX to reopen and inspect")
    parser.add_argument("--out", type=Path, required=True, help="Verification report JSON")
    parser.add_argument("--inventory", type=Path, help="Optional input inventory for strict source hashes")
    return parser.parse_args(argv)


def failure_document(args: argparse.Namespace, exc: Exception) -> dict[str, Any]:
    """Create a courteous failure report for unexpected but recoverable errors."""
    issue = {"code": "internal_verification_error", "message": f"{type(exc).__name__}: {exc}"}
    return {
        "schema_version": "1.0",
        "created_utc": utc_now(),
        "status": "fail",
        "mechanical_checks": {"status": "fail", "errors": [issue], "warnings": [], "checks": []},
        "agent_semantic_review": {"status": "required", "all_claims_reviewed": False, "claims": [], "pending_claims": []},
        "summary": {"errors": 1, "warnings": 0, "claims": 0, "pending_semantic_reviews": 0},
        "success_gate": {"accepted": False, "rule": "Only status pass is accepted."},
        "evidence": str(args.evidence),
        "pptx": str(args.pptx),
        "input_dir": str(args.input_dir),
    }


def main(argv: list[str] | None = None) -> int:
    """Write a report and return 2 for mechanical errors, otherwise 0."""
    args = parse_args(argv)
    try:
        document = EvidenceVerifier(args).run()
    except Exception as exc:  # Keep batch evaluation report-driven rather than traceback-driven.
        document = failure_document(args, exc)
    status = document.get("status", "fail")
    summary = {
        "out": str(safe_resolve(args.out)),
        "status": status,
        "errors": document.get("summary", {}).get("errors", 1),
        "warnings": document.get("summary", {}).get("warnings", 0),
        "pending_semantic_reviews": document.get("summary", {}).get("pending_semantic_reviews", 0),
        "success_gate_accepted": document.get("success_gate", {}).get("accepted", False),
    }
    try:
        output = safe_resolve(args.out)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as exc:
        summary.update({"status": "fail", "report_write_error": f"{type(exc).__name__}: {exc}", "success_gate_accepted": False})
        print(json.dumps(summary, ensure_ascii=False))
        return 2
    print(json.dumps(summary, ensure_ascii=False))
    return 2 if status == "fail" else 0


if __name__ == "__main__":
    raise SystemExit(main())
