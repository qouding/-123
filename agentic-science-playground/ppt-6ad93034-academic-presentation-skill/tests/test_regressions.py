#!/usr/bin/env python3
"""Synthetic regression tests; no organizer cases or prepared scientific answers."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pptx import Presentation
from pptx.util import Inches

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import deck_tool  # noqa: E402
import evidence_tool  # noqa: E402
import render_qa  # noqa: E402


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


class RegressionTests(unittest.TestCase):
    def test_release_rejects_mismatched_hash_and_missing_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / "render.json", {
                "deck_sha256": "DECK-A", "pdf_page_count": 1,
                "static_checks": {"slide_count": 1}, "errors": [], "warnings": []
            })
            write_json(root / "visual.json", {
                "deck_sha256": "DECK-B", "source_comparison_completed": True,
                "slides": [{"slide": 1, "status": "pass"}]
            })
            args = argparse.Namespace(
                report=root / "render.json", visual_review=root / "visual.json",
                evidence_report=None, output=root / "release.json"
            )
            render_qa.finalize(args)
            result = json.loads((root / "release.json").read_text())
            self.assertEqual(result["status"], "changes_requested")
            self.assertTrue(any("Visual review deck_sha256" in error for error in result["errors"]))
            self.assertTrue(any("evidence report" in error for error in result["errors"]))

    def test_release_requires_matching_evidence_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / "render.json", {
                "deck_sha256": "DECK-A", "pdf_page_count": 1,
                "static_checks": {"slide_count": 1}, "errors": [], "warnings": []
            })
            write_json(root / "visual.json", {
                "deck_sha256": "DECK-A", "source_comparison_completed": True,
                "slides": [{"slide": 1, "status": "pass"}]
            })
            write_json(root / "evidence.json", {
                "deck_sha256": "DECK-OLD", "error_count": 0, "status": "pass"
            })
            args = argparse.Namespace(
                report=root / "render.json", visual_review=root / "visual.json",
                evidence_report=root / "evidence.json", output=root / "release.json"
            )
            render_qa.finalize(args)
            result = json.loads((root / "release.json").read_text())
            self.assertEqual(result["status"], "changes_requested")
            self.assertTrue(any("Evidence report deck_sha256" in error for error in result["errors"]))

    def test_timeout_is_returned_as_native_failure_record(self):
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired(cmd=["soffice"], timeout=1)):
            result = render_qa.run_command(["soffice"], 1)
        self.assertTrue(result["timed_out"])
        self.assertEqual(result["returncode"], 124)

    def test_cross_run_replacement_fails_without_flattening(self):
        prs = Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        shape = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(2))
        first = shape.text_frame.paragraphs[0]
        first.add_run().text = "pre"
        first.add_run().text = "fix"
        shape.text_frame.add_paragraph().text = "independent paragraph"
        with self.assertRaises(ValueError):
            deck_tool.replace_text_runs(shape, "prefix", "replacement")
        self.assertEqual(len(shape.text_frame.paragraphs), 2)
        self.assertEqual(shape.text_frame.paragraphs[1].text, "independent paragraph")

    def test_table_numeric_change_enters_manifest_and_diff(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = []
            for name, text in (("before", "Before 42%"), ("after", "After 99%")):
                prs = Presentation()
                slide = prs.slides.add_slide(prs.slide_layouts[6])
                table = slide.shapes.add_table(1, 1, Inches(1), Inches(1), Inches(3), Inches(1)).table
                table.cell(0, 0).text = text
                path = root / f"{name}.pptx"
                prs.save(path)
                paths.append(path)
            before = deck_tool.presentation_record(paths[0])
            after = deck_tool.presentation_record(paths[1])
            self.assertIn("table", before["slides"][0]["shapes"][0])
            self.assertNotEqual(
                before["slides"][0]["content_sha256"], after["slides"][0]["content_sha256"]
            )
            write_json(root / "before.json", before)
            write_json(root / "after.json", after)
            deck_tool.diff_manifests(argparse.Namespace(
                before=root / "before.json", after=root / "after.json", output=root / "diff.json"
            ))
            diff = json.loads((root / "diff.json").read_text())
            self.assertIn("After 99%", "\n".join(diff["changed_slides"][0]["text_diff"]))

    def test_init_rebases_relative_asset_and_validate_accepts_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            asset = root / "work" / "assets" / "figure.png"
            asset.parent.mkdir(parents=True)
            asset.write_bytes(b"synthetic test asset")
            storyboard = {
                "case_id": "SYNTHETIC",
                "slides": [{
                    "title": "Figure shows a result", "speaker_notes": "Explain fixture",
                    "evidence_ids": ["e1"],
                    "evidence": [{
                        "evidence_id": "e1", "claim": "Figure shows a result",
                        "source_id": "paper", "page": 1, "locator": "Figure 1",
                        "support_kind": "figure", "verbatim_support": "Fixture caption",
                        "asset_path": "assets/figure.png", "numeric_checks": [],
                        "status": "supported"
                    }]
                }]
            }
            write_json(root / "work" / "storyboard.json", storyboard)
            write_json(root / "source.json", {
                "source_id": "paper", "source_sha256": "fixture", "pages": [{"page": 1, "text": "Fixture caption"}]
            })
            evidence_tool.initialize_map(argparse.Namespace(
                storyboard=root / "work" / "storyboard.json", output=root / "output" / "evidence.json"
            ))
            initialized = json.loads((root / "output" / "evidence.json").read_text())
            self.assertEqual(initialized["slides"][0]["evidence"][0]["asset_path"], str(asset.resolve()))
            evidence_tool.validate_map(argparse.Namespace(
                evidence=root / "output" / "evidence.json", sources=[root / "source.json"],
                manifest=None, output=root / "report.json"
            ))
            report = json.loads((root / "report.json").read_text())
            self.assertEqual(report["error_count"], 0, report["errors"])

    def test_empty_speaker_notes_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            template = root / "template.pptx"
            Presentation().save(template)
            write_json(root / "storyboard.json", {
                "template": str(template),
                "slides": [{"title": "Title", "layout": {"index": 0}, "speaker_notes": ""}]
            })
            with self.assertRaisesRegex(ValueError, "speaker_notes"):
                deck_tool.build_deck(argparse.Namespace(
                    spec=root / "storyboard.json", output=root / "deck.pptx", manifest=None
                ))

    def test_id_claim_and_numeric_binding_errors_are_visible(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / "source.json", {
                "source_id": "paper", "pages": [{"page": 1, "text": "Measured result 42% in group A"}]
            })
            write_json(root / "manifest.json", {
                "deck_sha256": "DECK-A",
                "slides": [{"slide": 1, "shapes": [{"text": "Unrelated 99% causal claim"}]}]
            })
            write_json(root / "evidence.json", {
                "case_id": "X", "slides": [{
                    "slide": 1, "declared_evidence_ids": ["expected-id"],
                    "evidence": [{
                        "evidence_id": "other-id", "claim": "Unrelated 99% causal claim",
                        "source_id": "paper", "page": 1, "support_kind": "text",
                        "verbatim_support": "Measured result 42% in group A", "numeric_checks": []
                    }]
                }]
            })
            evidence_tool.validate_map(argparse.Namespace(
                evidence=root / "evidence.json", sources=[root / "source.json"],
                manifest=root / "manifest.json", output=root / "report.json"
            ))
            errors = json.loads((root / "report.json").read_text())["errors"]
            messages = "\n".join(item["message"] for item in errors)
            self.assertIn("Declared evidence IDs", messages)
            self.assertIn("Numeric token", messages)

    def test_original_result_contract_and_artifacts_are_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case = {
                "case_id": "CASE-1",
                "output_contract": {
                    "type": "object",
                    "properties": {
                        "case_id": {"type": "string"}, "status": {"type": "string"},
                        "artifacts": {"type": "object"}, "required_note": {"type": "string"}
                    }
                }
            }
            write_json(root / "case.json", case)
            write_json(root / "result.json", {
                "case_id": "CASE-1", "status": "partial", "artifacts": {"deck": "missing.pptx"}
            })
            args = argparse.Namespace(
                case=root / "case.json", result=root / "result.json", output_dir=root,
                output=root / "result_report.json"
            )
            evidence_tool.validate_result(args)
            report = json.loads((root / "result_report.json").read_text())
            messages = "\n".join(report["errors"])
            self.assertIn("required_note", messages)
            self.assertIn("missing.pptx", messages)


if __name__ == "__main__":
    unittest.main(verbosity=2)
