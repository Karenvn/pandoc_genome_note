from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET


REPO_ROOT = Path(__file__).resolve().parents[1]
POSTPROCESSOR = REPO_ROOT / "filters" / "postprocess-jats.py"


def run_postprocessor(xml_text: str) -> str:
    completed = subprocess.run(
        [sys.executable, str(POSTPROCESSOR)],
        input=xml_text,
        text=True,
        capture_output=True,
        check=True,
    )
    return completed.stdout


def reference_document(group: str) -> str:
    return (
        "<article><back><ref-list><title>References</title>"
        '<ref id="source-ref"><element-citation publication-type="article-journal">'
        f"{group}<article-title>Example title</article-title><year>2026</year>"
        "</element-citation></ref></ref-list></back></article>"
    )


def contributor(tag: str, value: str) -> str:
    if tag == "collab":
        return f"<collab>{value}</collab>"
    return f"<name><surname>{value}</surname><given-names>A</given-names></name>"


def author_group(entries: list[tuple[str, str]], etal: bool = False) -> str:
    contents = "".join(contributor(tag, value) for tag, value in entries)
    if etal:
        contents += "<etal/>"
    return f'<person-group person-group-type="author">{contents}</person-group>'


def output_author_group(xml_text: str) -> ET.Element:
    root = ET.fromstring(xml_text)
    return next(
        group
        for group in root.iter("person-group")
        if group.attrib.get("person-group-type") == "author"
    )


class NarrativeCitationPunctuationTests(unittest.TestCase):
    def test_etal_citation_has_one_stop_and_keeps_the_reference_link(self) -> None:
        for italics, outside_stop in [
            ("et al.", ""),
            ("et al", "."),
            ("et al", ""),
            ("et al.", "."),
        ]:
            with self.subTest(italics=italics, outside_stop=outside_stop):
                source = (
                    "<article><body><p>Described by Gries "
                    f"<italic>{italics}</italic>{outside_stop} "
                    '(<xref ref-type="bibr" rid="ref-gries">2026</xref>).'
                    "</p></body></article>"
                )
                output = run_postprocessor(source)
                paragraph = ET.fromstring(output).find("./body/p")
                self.assertEqual(
                    "".join(paragraph.itertext()),
                    "Described by Gries et al. (2026).",
                )
                citation = paragraph.find("xref")
                self.assertIsNotNone(citation)
                self.assertEqual(citation.attrib["rid"], "ref-gries")
                self.assertEqual(citation.attrib["ref-type"], "bibr")
                self.assertEqual("".join(citation.itertext()), "Gries et al. (2026)")
                self.assertEqual(citation.find("italic").text, italics)
                self.assertEqual(run_postprocessor(output), output)

    def test_year_only_citation_without_etal_is_preserved(self) -> None:
        source = (
            "<article><body><p>Smith "
            '(<xref ref-type="bibr" rid="ref-smith">2026</xref>).'
            "</p></body></article>"
        )
        self.assertEqual(run_postprocessor(source), source)


class ReferenceAuthorTests(unittest.TestCase):
    def test_four_authors_become_first_three_plus_etal(self) -> None:
        source = author_group(
            [("name", "One"), ("name", "Two"), ("name", "Three"), ("name", "Four")]
        )
        group = output_author_group(run_postprocessor(reference_document(source)))
        self.assertEqual([child.tag for child in group], ["name", "name", "name", "etal"])
        self.assertEqual([item.text for item in group.iter("surname")], ["One", "Two", "Three"])

    def test_existing_long_etal_group_is_normalized_once(self) -> None:
        source = author_group(
            [("name", str(number)) for number in range(1, 7)], etal=True
        )
        output = run_postprocessor(reference_document(source))
        group = output_author_group(output)
        self.assertEqual([child.tag for child in group], ["name", "name", "name", "etal"])
        self.assertEqual(output.count("<etal/>"), 1)

    def test_exactly_three_authors_do_not_gain_etal(self) -> None:
        source = author_group(
            [("name", "One"), ("name", "Two"), ("name", "Three")]
        )
        group = output_author_group(run_postprocessor(reference_document(source)))
        self.assertEqual([child.tag for child in group], ["name", "name", "name"])

    def test_collaboration_counts_as_an_author_entry(self) -> None:
        source = author_group(
            [("name", "One"), ("collab", "Two Group"), ("name", "Three"), ("name", "Four")]
        )
        group = output_author_group(run_postprocessor(reference_document(source)))
        self.assertEqual([child.tag for child in group], ["name", "collab", "name", "etal"])

    def test_editor_group_is_untouched(self) -> None:
        contents = "".join(contributor("name", str(number)) for number in range(1, 5))
        source = f'<person-group person-group-type="editor">{contents}</person-group>'
        output = run_postprocessor(reference_document(source))
        root = ET.fromstring(output)
        group = next(root.iter("person-group"))
        self.assertEqual(len(list(group)), 4)
        self.assertNotIn("<etal/>", output)

    def test_attribute_spacing_is_accepted(self) -> None:
        source = author_group(
            [("name", "One"), ("name", "Two"), ("name", "Three"), ("name", "Four")]
        ).replace('person-group-type="author"', 'person-group-type = "author"')
        group = output_author_group(run_postprocessor(reference_document(source)))
        self.assertEqual([child.tag for child in group], ["name", "name", "name", "etal"])

    def test_unexpected_child_markup_is_not_silently_discarded(self) -> None:
        source = author_group(
            [("name", "One"), ("name", "Two"), ("name", "Three"), ("name", "Four")]
        ).replace("</name><name>", "</name><comment>keep me</comment><name>", 1)
        output = run_postprocessor(reference_document(source))
        self.assertIn("<comment>keep me</comment>", output)
        self.assertIn("<surname>Four</surname>", output)
        self.assertNotIn("<etal/>", output)

    def test_reference_processing_is_idempotent(self) -> None:
        source = author_group(
            [("name", "One"), ("name", "Two"), ("name", "Three"), ("name", "Four")]
        )
        once = run_postprocessor(reference_document(source))
        self.assertEqual(run_postprocessor(once), once)

    def test_corporate_reference_sorting_is_idempotent(self) -> None:
        source = (
            "<article><back><ref-list><title>References</title>"
            '<ref id="z"><element-citation publication-type="article-journal">'
            '<person-group person-group-type="author"><name><surname>Zed</surname>'
            "</name></person-group><article-title>Z</article-title><year>2026</year>"
            "</element-citation></ref>"
            '<ref id="p"><element-citation publication-type="book">'
            '<person-group person-group-type="editor"><string-name>Pro Natura</string-name>'
            "</person-group><source>Book</source><year>2000</year>"
            "</element-citation></ref></ref-list></back></article>"
        )
        once = run_postprocessor(source)
        self.assertLess(once.index("Pro Natura"), once.index("<surname>Zed</surname>"))
        self.assertEqual(run_postprocessor(once), once)


class ReferenceLinkPunctuationTests(unittest.TestCase):
    def test_terminal_year_before_uri_gets_stop_after_link_conversion(self) -> None:
        source = (
            '<article xmlns:xlink="http://www.w3.org/1999/xlink">'
            "<back><ref-list><title>References</title>"
            '<ref id="source-ref"><element-citation>'
            '<person-group person-group-type="author"><name>'
            "<surname>Gurney</surname></name></person-group>"
            "<article-title>Weevils: Apionidae</article-title>"
            "<year>2025</year>"
            '<uri xlink:href="https://example.org/weevils">'
            "https://example.org/weevils</uri>"
            "</element-citation></ref></ref-list></back></article>"
        )

        output = run_postprocessor(source)

        self.assertIn(
            '</year>. <ext-link ext-link-type="uri" '
            'xlink:href="https://example.org/weevils">Reference Source</ext-link>',
            output,
        )
        self.assertEqual(run_postprocessor(output), output)

    def test_journal_year_volume_and_relocated_link_are_preserved(self) -> None:
        source = (
            '<article xmlns:xlink="http://www.w3.org/1999/xlink">'
            "<back><ref-list><title>References</title>"
            '<ref id="journal-ref">'
            '<element-citation publication-type="article-journal">'
            '<person-group person-group-type="author"><name>'
            "<surname>Howard</surname></name></person-group>"
            "<article-title>Protocols</article-title><source>GigaScience</source>"
            "<year>2025</year><volume>14</volume><fpage>giaf119</fpage>"
            '<uri xlink:href="https://example.org/article">'
            "https://example.org/article</uri>"
            "</element-citation></ref></ref-list></back></article>"
        )

        output = run_postprocessor(source)

        self.assertIn(
            "</year>; <volume>14</volume>: <fpage>giaf119</fpage>. "
            '<ext-link ext-link-type="uri" '
            'xlink:href="https://example.org/article">Reference Source</ext-link>',
            output,
        )
        self.assertEqual(run_postprocessor(output), output)


class FigureCaptionTests(unittest.TestCase):
    def process_figure(self, caption: str) -> str:
        return run_postprocessor(
            f'<article><body><fig id="f1"><caption>{caption}</caption></fig></body></article>'
        )

    def test_bold_heading_and_prose_are_split(self) -> None:
        output = self.process_figure(
            "<title><bold>Genome assembly</bold>. Further explanation.</title>"
        )
        self.assertIn(
            "<caption><title>Genome assembly.</title><p>Further explanation.</p></caption>",
            output,
        )
        self.assertNotIn("<bold>", output)

    def test_unbold_multisentence_caption_is_split(self) -> None:
        output = self.process_figure(
            "<title>Hi-C contact map. Chromosomes are size ordered.</title>"
        )
        self.assertIn(
            "<title>Hi-C contact map.</title><p>Chromosomes are size ordered.</p>",
            output,
        )

    def test_species_abbreviation_does_not_create_an_early_split(self) -> None:
        output = self.process_figure(
            "<title>Genome of <italic>D. ancilla</italic>. Further explanation.</title>"
        )
        self.assertIn(
            "<title>Genome of <italic>D. ancilla</italic>.</title>"
            "<p>Further explanation.</p>",
            output,
        )

    def test_existing_title_and_paragraph_are_preserved(self) -> None:
        output = self.process_figure(
            "<title><bold>Genome assembly</bold>.</title><p>Further explanation.</p>"
        )
        self.assertIn(
            "<caption><title>Genome assembly.</title><p>Further explanation.</p></caption>",
            output,
        )

    def test_table_caption_is_not_split(self) -> None:
        source = (
            '<article><body><table-wrap id="T1"><caption><title>'
            "Table heading. Additional sentence.</title></caption><table/></table-wrap>"
            "</body></article>"
        )
        output = run_postprocessor(source)
        self.assertIn(
            "<caption><title>Table heading. Additional sentence.</title></caption>", output
        )
        self.assertNotIn("<p>Additional sentence.</p>", output)


class RendererCompatibilityTests(unittest.TestCase):
    def test_nonbreaking_spacing_is_normalized_by_context(self) -> None:
        source = (
            "<article><body><p>1\u202f338.65; 5\u202f286; 1\u00a0000; "
            "732&#160;715&#x202F;256; 22.34\u202fng/μL.</p></body></article>"
        )
        output = run_postprocessor(source)
        self.assertIn(
            "1,338.65; 5,286; 1,000; 732,715,256; 22.34 ng/μL.", output
        )
        self.assertNotIn("\u00a0", output)
        self.assertNotIn("\u202f", output)

    def test_greater_than_or_equal_sign_is_not_changed_without_instruction(self) -> None:
        output = run_postprocessor("<article><body><p>≥ 40</p></body></article>")
        self.assertIn("≥ 40", output)

    def test_automated_review_table_link_is_not_silently_rewritten(self) -> None:
        source = (
            '<article><body><p><xref ref-type="table" rid="T4">Table 4</xref></p></body>'
            '<sub-article id="auto" article-type="reviewer-report"><body><p>'
            '<xref rid="T4" ref-type="table">Table 4</xref>'
            "</p></body></sub-article></article>"
        )
        output = run_postprocessor(source)
        self.assertEqual(output.count('rid="T4"'), 2)
        self.assertIn(
            '<sub-article id="auto" article-type="reviewer-report"><body><p><xref rid="T4" ref-type="table">Table 4</xref>',
            output,
        )


if __name__ == "__main__":
    unittest.main()
