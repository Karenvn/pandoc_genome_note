from __future__ import annotations

import shutil
import subprocess
import sys
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
FIGURE_FILTER = REPO_ROOT / "filters" / "fix-figtbl-xref.py"
POSTPROCESSOR = REPO_ROOT / "filters" / "postprocess-jats.py"
HAS_PANDOC_PIPELINE = bool(
    shutil.which("pandoc") and shutil.which("pandoc-crossref")
)


def run_figure_filter(markdown: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "pandoc",
            "--wrap=none",
            "--filter",
            "pandoc-crossref",
            "--filter",
            str(FIGURE_FILTER),
            "--to=jats",
        ],
        input=markdown,
        text=True,
        capture_output=True,
        check=True,
    )


def run_postprocessor(xml_text: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(POSTPROCESSOR)],
        input=xml_text,
        text=True,
        capture_output=True,
        check=True,
    )


@unittest.skipUnless(
    HAS_PANDOC_PIPELINE,
    "Pandoc and pandoc-crossref are required for caption integration tests",
)
class FigureCaptionFilterTests(unittest.TestCase):
    def test_explicit_title_becomes_title_and_paragraph(self) -> None:
        markdown = (
            "![**Main *D. ancilla* title**. Explanatory "
            "[viewer](https://example.org/a?x=1&y=2) & detail.]"
            "(figure.png){#fig:Fig_1}\n"
        )
        output = run_figure_filter(markdown).stdout

        self.assertIn(
            "<caption><title>Main <italic>D. ancilla</italic> title.</title>"
            '<p>Explanatory <ext-link ext-link-type="uri" '
            'xlink:href="https://example.org/a?x=1&amp;y=2">viewer</ext-link> '
            "&amp; detail.</p></caption>",
            output,
        )
        self.assertIn('<graphic id="figure1" xlink:href="figure.gif" />', output)
        self.assertNotIn("<title>Figure 1", output)
        self.assertNotIn("<bold>", output)

    def test_period_inside_or_outside_marker_is_not_duplicated(self) -> None:
        captions = (
            (
                "![**Title outside**. Explanation.](figure.gif){#fig:Fig_1}\n",
                "Title outside.",
            ),
            (
                "![**Title inside.** Explanation.](figure.gif){#fig:Fig_1}\n",
                "Title inside.",
            ),
        )
        for markdown, expected_title in captions:
            with self.subTest(markdown=markdown):
                output = run_figure_filter(markdown).stdout
                self.assertIn(
                    f"<caption><title>{expected_title}</title>"
                    "<p>Explanation.</p></caption>",
                    output,
                )
                self.assertNotIn("..</title>", output)

    def test_explicit_title_without_prose_is_title_only(self) -> None:
        output = run_figure_filter(
            "![**Voucher photograph of *D. ancilla*.**]"
            "(figure.gif){#fig:Fig_1}\n"
        ).stdout
        self.assertIn(
            "<caption><title>Voucher photograph of "
            "<italic>D. ancilla</italic>.</title></caption>",
            output,
        )
        self.assertNotIn("<p>", output)

    def test_explicit_structure_survives_postprocessing_without_warning(self) -> None:
        filtered = run_figure_filter(
            "![**Main title**. Explanatory text.]"
            "(figure.gif){#fig:Fig_1}\n"
        ).stdout
        once = run_postprocessor(filtered)
        twice = run_postprocessor(once.stdout)

        self.assertIn(
            "<caption><title>Main title.</title>"
            "<p>Explanatory text.</p></caption>",
            once.stdout,
        )
        self.assertEqual(once.stderr, "")
        self.assertEqual(twice.stderr, "")
        self.assertEqual(twice.stdout, once.stdout)

    def test_unmarked_single_sentence_remains_title_only(self) -> None:
        output = run_figure_filter(
            "![Voucher photograph.](figure.gif){#fig:Fig_1}\n"
        ).stdout
        self.assertIn(
            "<caption><title>Voucher photograph.</title></caption>", output
        )
        self.assertNotIn("<p>", output)

    def test_legacy_multisentence_caption_uses_safe_fallback_and_warns(self) -> None:
        filtered = run_figure_filter(
            "![Genome of *D. ancilla*. Further explanation.]"
            "(figure.gif){#fig:Fig_1}\n"
        ).stdout
        completed = run_postprocessor(filtered)

        self.assertIn(
            "<title>Genome of <italic>D. ancilla</italic>.</title>"
            "<p>Further explanation.</p>",
            completed.stdout,
        )
        self.assertIn(
            "warning: f1 uses legacy first-sentence caption splitting",
            completed.stderr,
        )

    def test_strong_text_later_in_prose_is_not_the_title_marker(self) -> None:
        filtered = run_figure_filter(
            "![Unmarked title. Explanation with **important text**.]"
            "(figure.gif){#fig:Fig_1}\n"
        ).stdout
        completed = run_postprocessor(filtered)

        self.assertIn(
            "<title>Unmarked title.</title>"
            "<p>Explanation with <bold>important text</bold>.</p>",
            completed.stdout,
        )
        self.assertIn("warning: f1", completed.stderr)

    def test_crossref_number_must_match_figure_identifier(self) -> None:
        with self.assertRaises(subprocess.CalledProcessError) as raised:
            run_figure_filter(
                "![**Main title**. Explanatory text.]"
                "(figure.gif){#fig:Fig_2}\n"
            )

        self.assertIn(
            "pandoc-crossref numbered this caption Figure 1, but its "
            "identifier expects Figure 2",
            raised.exception.stderr,
        )

    def test_bibliographic_citation_in_caption_is_rejected(self) -> None:
        with self.assertRaises(subprocess.CalledProcessError) as raised:
            run_figure_filter(
                "![**Main title**. Unsupported citation [@smith2020].]"
                "(figure.gif){#fig:Fig_1}\n"
            )

        self.assertIn(
            "Figure 1 caption contains bibliographic citation(s) @smith2020",
            raised.exception.stderr,
        )

    def test_table_caption_inline_markup_survives_full_pipeline(self) -> None:
        markdown = (
            "| A |\n"
            "|---|\n"
            "| x |\n\n"
            ": Table *D. ancilla* "
            "[viewer](https://example.org/?a=1&b=2) {#tbl:Table_1}\n"
        )
        filtered = run_figure_filter(markdown).stdout
        completed = run_postprocessor(filtered)

        self.assertIn(
            '<table-wrap id="T1" position="anchor"><label>Table 1. </label>'
            "<caption><title>Table <italic>D. ancilla</italic> "
            '<ext-link ext-link-type="uri" '
            'xlink:href="https://example.org/?a=1&amp;b=2">viewer</ext-link>'
            "</title></caption>",
            completed.stdout,
        )
        self.assertNotIn('specific-use="wrapper"', completed.stdout)

    def test_figure_group_does_not_mask_nested_figure_warning_id(self) -> None:
        source = (
            '<fig-group id="fg1"><fig id="f9"><caption><title>'
            "Legacy title. Explanatory text.</title></caption></fig></fig-group>"
        )
        completed = run_postprocessor(source)

        self.assertIn("warning: f9 uses legacy", completed.stderr)
        self.assertNotIn("warning: fg1", completed.stderr)
        self.assertIn(
            "<title>Legacy title.</title><p>Explanatory text.</p>",
            completed.stdout,
        )


if __name__ == "__main__":
    unittest.main()
