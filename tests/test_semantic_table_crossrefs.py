from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
NORMALIZER = REPO_ROOT / "filters" / "normalize_pandoc_inputs.lua"
XREF_FILTER = REPO_ROOT / "filters" / "fix-figtbl-xref.py"
POSTPROCESSOR = REPO_ROOT / "filters" / "postprocess-jats.py"
SAMPLE_COMMENT_FILTER = REPO_ROOT / "filters" / "strip_sample_editorial_comments.lua"
HAS_PANDOC_PIPELINE = bool(shutil.which("pandoc") and shutil.which("pandoc-crossref"))


def _run_pipeline(markdown: str) -> tuple[str, str]:
    filtered = subprocess.run(
        [
            "pandoc",
            "--from=markdown",
            "--wrap=none",
            "--lua-filter",
            str(SAMPLE_COMMENT_FILTER),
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


@unittest.skipUnless(HAS_PANDOC_PIPELINE, "Pandoc and pandoc-crossref are required")
class SampleEditorialCommentTests(unittest.TestCase):
    source = (
        "## Sample acquisition\n\n"
        "Approved collection prose remains unchanged.\n\n"
        "<!--\nAdditional sample and collection information\n"
        "EditorialOnlyMarker: SAMETEST123; NOT COLLECTED; FluidX tube.\n"
        "Source: https://example.org/sample; retrieved 2026-11-13.\n"
        "-->\n\n"
        "## Sequencing\n\n"
        "Approved sequencing prose remains unchanged.\n\n"
        + _table("tbl:specimen-sequencing", "Approved specimen caption")
    )

    def assert_publication_text(self, text: str) -> None:
        for private in ("Additional sample and collection information", "EditorialOnlyMarker",
                        "SAMETEST123", "NOT COLLECTED", "FluidX tube", "example.org/sample"):
            self.assertNotIn(private, text)
        self.assertIn("Approved collection prose remains unchanged.", text)
        self.assertIn("Approved sequencing prose remains unchanged.", text)
        self.assertIn("Approved specimen caption", text)

    def test_jats_output_excludes_editorial_source_records(self) -> None:
        xml, _ = _run_pipeline(self.source)
        self.assert_publication_text(xml)
        ET.fromstring(f'<root xmlns:xlink="http://www.w3.org/1999/xlink">{xml}</root>')

    def test_both_docx_wrappers_exclude_editorial_records_and_preserve_markdown(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "sample.md"
            source.write_text(self.source, encoding="utf-8")
            for wrapper in ("gn-docx-review", "gn-docx-sub"):
                with self.subTest(wrapper=wrapper):
                    output = Path(directory) / f"{wrapper}.docx"
                    subprocess.run([str(REPO_ROOT / "bin" / wrapper), str(source), str(output)],
                                   capture_output=True, text=True, check=True)
                    with zipfile.ZipFile(output) as package:
                        document = package.read("word/document.xml").decode("utf-8")
                        self.assert_publication_text("".join(ET.fromstring(document).itertext()))
                        for name in package.namelist():
                            if name.endswith(".xml"):
                                self.assertNotIn(b"EditorialOnlyMarker", package.read(name))
            self.assertEqual(source.read_text(encoding="utf-8"), self.source)

    def test_html_and_pdf_intermediate_exclude_editorial_records(self) -> None:
        for output_format in ("html", "latex"):
            with self.subTest(output_format=output_format):
                result = subprocess.run(
                    ["pandoc", "--from=markdown", f"--to={output_format}", "--wrap=none",
                     "--lua-filter", str(SAMPLE_COMMENT_FILTER)],
                    input=self.source, capture_output=True, text=True, check=True,
                )
                self.assert_publication_text(result.stdout)

    def test_inline_and_adjacent_html_are_preserved(self) -> None:
        source = (
            "Before <!-- Additional sample and collection information\n"
            "EditorialOnlyMarker --> after.\n\n"
            "<div>Visible HTML <!-- Additional sample and collection information\n"
            "EditorialOnlyMarker --></div>\n\n<!-- Keep unrelated comment -->\n"
        )
        result = subprocess.run(
            ["pandoc", "--from=markdown", "--to=html", "--wrap=none",
             "--lua-filter", str(SAMPLE_COMMENT_FILTER)],
            input=source, capture_output=True, text=True, check=True,
        )
        self.assertNotIn("EditorialOnlyMarker", result.stdout)
        self.assertIn("Before", result.stdout)
        self.assertIn("after.", result.stdout)
        self.assertIn("Visible HTML", result.stdout)
        self.assertIn("<!-- Keep unrelated comment -->", result.stdout)

    def test_all_export_wrappers_strip_comments_before_other_filters(self) -> None:
        for wrapper in ("gn-docx-review", "gn-docx-sub", "gn-pdf", "gn-jats"):
            with self.subTest(wrapper=wrapper):
                command = (REPO_ROOT / "bin" / wrapper).read_text(encoding="utf-8")
                first_filter = re.search(r"--(?:lua-)?filter\s+([^\n]+)", command)
                self.assertIsNotNone(first_filter)
                self.assertIn(SAMPLE_COMMENT_FILTER.name, first_filter.group(1))


if __name__ == "__main__":
    unittest.main()
