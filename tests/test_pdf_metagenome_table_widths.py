from pathlib import Path
import re
import shutil
import subprocess
import unittest


REPO = Path(__file__).resolve().parents[1]
FILTER = REPO / "filters" / "set_table_widths_pdf.lua"
NORMALIZER = REPO / "filters" / "normalize_pandoc_inputs.lua"
PUBLIC_HEADERS = ["Public accession / bin", "Public taxon", "Record category", "Length (Mb)", "Contigs", "Completeness (%)", "Contamination (%)"]
LEGACY_HEADERS = ["NCBI taxon", "Size (bp)", "Contigs", "Circular", "Mean coverage", "Completeness (%)", "Contamination (%)"]


def render(headers, *, output="latex", sized=True, identifier="tbl:metagenome-bins"):
    text = (
        "| " + " | ".join(headers) + " |\n"
        + "|" + "---|" * len(headers) + "\n"
        + "| " + " | ".join(["Value"] * len(headers)) + " |\n\n"
        + f": Metagenome bins {{#{identifier}}}\n"
    )
    command = ["pandoc", "--from=markdown", f"--to={output}", f"--lua-filter={NORMALIZER}"]
    if sized:
        command.append(f"--lua-filter={FILTER}")
    return subprocess.run(command, input=text, text=True, capture_output=True, check=True).stdout


@unittest.skipUnless(shutil.which("pandoc"), "Pandoc is required")
class PdfMetagenomeWidthsTests(unittest.TestCase):
    def test_public_table_has_public_field_widths_without_tiny_font(self):
        text = render(PUBLIC_HEADERS)
        self.assertEqual(re.findall(r"\\real\{([0-9.]+)\}", text),
                         ["0.2200", "0.2500", "0.1500", "0.0900", "0.0600", "0.1150", "0.1150"])
        self.assertNotIn("\\fontsize{6.8pt}", text)

    def test_legacy_seven_column_table_keeps_existing_widths_and_font(self):
        text = render(LEGACY_HEADERS)
        self.assertEqual(re.findall(r"\\real\{([0-9.]+)\}", text),
                         ["0.3000", "0.1200", "0.0700", "0.0800", "0.1200", "0.1550", "0.1550"])
        self.assertIn("\\fontsize{6.8pt}", text)

    def test_html_and_unrelated_table_output_are_unchanged(self):
        self.assertEqual(render(PUBLIC_HEADERS, output="html"), render(PUBLIC_HEADERS, output="html", sized=False))
        self.assertEqual(render(PUBLIC_HEADERS, identifier="tbl:other"), render(PUBLIC_HEADERS, identifier="tbl:other", sized=False))


if __name__ == "__main__":
    unittest.main()
