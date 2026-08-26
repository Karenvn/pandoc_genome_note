from __future__ import annotations

import re
import shutil
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
NORMALIZER = REPO_ROOT / "filters" / "normalize_pandoc_inputs.lua"
XREF_FILTER = REPO_ROOT / "filters" / "fix-figtbl-xref.py"
POSTPROCESSOR = REPO_ROOT / "filters" / "postprocess-jats.py"
HAS_PANDOC_PIPELINE = bool(shutil.which("pandoc") and shutil.which("pandoc-crossref"))


def _run_pipeline(markdown: str) -> tuple[str, str]:
    filtered = subprocess.run(
        [
            "pandoc",
            "--from=markdown",
            "--wrap=none",
            "--lua-filter",
            str(NORMALIZER),
            "--filter",
            "pandoc-crossref",
            "--filter",
            str(XREF_FILTER),
            "--to=jats",
        ],
        input=markdown,
        text=True,
        capture_output=True,
        check=True,
    )
    completed = subprocess.run(
        [sys.executable, str(POSTPROCESSOR)],
        input=filtered.stdout,
        text=True,
        capture_output=True,
        check=True,
    )
    return completed.stdout, filtered.stderr + completed.stderr


def _table(table_id: str, caption: str) -> str:
    return (
        "| Field | Value |\n"
        "|---|---|\n"
        f"| semantic target | {table_id} |\n\n"
        f": {caption} {{#{table_id}}}\n"
    )


def _semantic_fixture(include_extraction: bool) -> tuple[str, list[tuple[str, str]]]:
    tables = []
    if include_extraction:
        tables.append(("tbl:dna-extraction", "DNA extraction and post-extraction processing"))
    tables.extend(
        [
            ("tbl:specimen-sequencing", "Specimen and sequencing data"),
            ("tbl:assembly-statistics", "Genome assembly statistics"),
            ("tbl:chromosomal-pseudomolecules", "Chromosomal pseudomolecules"),
            ("tbl:ebp-summary", "Earth Biogenome Project summary metrics"),
            ("tbl:software-versions", "Software versions and sources"),
        ]
    )
    references = "; ".join(f"[@{table_id}]" for table_id, _ in tables)
    markdown = (
        "---\n"
        "linkReferences: true\n"
        "tblPrefix: [Table, Tables]\n"
        "---\n\n"
        f"Semantic targets: {references}.\n\n"
        + "\n".join(_table(table_id, caption) for table_id, caption in tables)
    )
    return markdown, tables


def _parse_fragment(xml_text: str) -> ET.Element:
    return ET.fromstring(f"<root>{xml_text}</root>")


@unittest.skipUnless(
    HAS_PANDOC_PIPELINE,
    "Pandoc and pandoc-crossref are required for table integration tests",
)
class SemanticTableCrossReferenceTests(unittest.TestCase):
    def _assert_fixture_targets(self, include_extraction: bool) -> dict[str, str]:
        markdown, semantic_tables = _semantic_fixture(include_extraction)
        output, stderr = _run_pipeline(markdown)
        self.assertEqual(stderr, "")
        root = _parse_fragment(output)

        wrappers = root.findall("table-wrap")
        self.assertEqual(len(wrappers), len(semantic_tables))
        wrapper_by_id = {wrapper.attrib["id"]: wrapper for wrapper in wrappers}
        self.assertEqual(len(wrapper_by_id), len(wrappers))

        expected_captions = [caption for _, caption in semantic_tables]
        actual_captions = [wrapper.findtext("caption/title") for wrapper in wrappers]
        self.assertEqual(actual_captions, expected_captions)

        xrefs = root.findall(".//xref[@ref-type='table']")
        self.assertEqual(len(xrefs), len(semantic_tables))
        resolved_captions = [
            wrapper_by_id[xref.attrib["rid"]].findtext("caption/title")
            for xref in xrefs
        ]
        self.assertEqual(resolved_captions, expected_captions)

        return {
            table_id: xref.attrib["rid"]
            for (table_id, _), xref in zip(semantic_tables, xrefs, strict=True)
        }

    def test_optional_extraction_changes_numbers_not_semantic_targets(self) -> None:
        without_extraction = self._assert_fixture_targets(False)
        with_extraction = self._assert_fixture_targets(True)

        self.assertEqual(without_extraction["tbl:specimen-sequencing"], "T1")
        self.assertEqual(with_extraction["tbl:dna-extraction"], "T1")
        self.assertEqual(with_extraction["tbl:specimen-sequencing"], "T2")
        self.assertEqual(without_extraction["tbl:ebp-summary"], "T4")
        self.assertEqual(with_extraction["tbl:ebp-summary"], "T5")
        self.assertEqual(without_extraction["tbl:software-versions"], "T5")
        self.assertEqual(with_extraction["tbl:software-versions"], "T6")

    def test_suppressed_plural_references_do_not_repeat_table_prefix(self) -> None:
        markdown = (
            "---\nlinkReferences: true\ntblPrefix: [Table, Tables]\n---\n\n"
            "Tables [-@tbl:ebp-summary] and [-@tbl:software-versions] are listed.\n\n"
            + _table("tbl:ebp-summary", "Earth Biogenome Project summary metrics")
            + "\n"
            + _table("tbl:software-versions", "Software versions and sources")
        )
        output, _ = _run_pipeline(markdown)

        self.assertNotRegex(output, re.compile(r"Tables\s+Table", re.IGNORECASE))
        self.assertIn('Tables <xref ref-type="table" rid="T1">1</xref>', output)

    def test_legacy_generic_id_warns_but_still_converts(self) -> None:
        markdown = (
            "---\nlinkReferences: true\n---\n\n"
            "Table [-@tbl:table1] is retained for compatibility.\n\n"
            + _table("tbl:table1", "Legacy table")
        )
        output, stderr = _run_pipeline(markdown)

        self.assertIn("legacy table identifier 'tbl:table1'", stderr)
        self.assertIn('<table-wrap id="T1"', output)
        self.assertIn('<xref ref-type="table" rid="T1">1</xref>', output)


if __name__ == "__main__":
    unittest.main()
