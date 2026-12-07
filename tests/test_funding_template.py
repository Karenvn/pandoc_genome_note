from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET


REPO_ROOT = Path(__file__).resolve().parents[1]
ROLE_STATEMENT = (
    "The funders had no role in study design, data collection and analysis, "
    "decision to publish, or preparation of the manuscript."
)


class FundingTemplateTests(unittest.TestCase):
    def render(self, narrative: str | None) -> ET.Element:
        source = "---\ntitle: Example\n"
        if narrative is not None:
            source += f"funding_statement: >\n  {narrative}\n"
        source += "---\n\nExample body.\n"
        completed = subprocess.run(
            [
                "pandoc", "--wrap=none", "--from=markdown", "--to=jats",
                f"--template={REPO_ROOT / 'templates' / 'tol_jats_publishing.xml'}",
            ],
            input=source, check=True, capture_output=True, text=True,
        )
        processed = subprocess.run(
            [sys.executable, str(REPO_ROOT / 'filters' / 'postprocess-jats.py')],
            input=completed.stdout, check=True, capture_output=True, text=True,
        )
        return ET.fromstring(processed.stdout)

    def test_plain_grants_and_separate_italic_role_match_publisher_template(self) -> None:
        narrative = (
            "Supported by Wellcome [220540, https://doi.org/10.35802/220540]. "
            "Further support from MICIU/AEI [PID2025-176452NB-I00] and the "
            "University of Oulu."
        )
        statements = self.render(narrative).findall(
            "./front/article-meta/funding-group/funding-statement"
        )
        self.assertEqual(len(statements), 2)
        self.assertEqual(list(statements[0]), [])
        self.assertEqual(statements[0].text, narrative)
        self.assertEqual([c.tag for c in statements[1]], ["italic"])
        self.assertEqual(statements[1].findtext("italic"), ROLE_STATEMENT)

    def test_funder_role_is_never_appended_to_grant_narrative(self) -> None:
        narrative = "Supported by Wellcome through grant 220540."
        statement = self.render(narrative).find(
            "./front/article-meta/funding-group/funding-statement"
        )
        self.assertNotIn(ROLE_STATEMENT, "".join(statement.itertext()))


if __name__ == "__main__":
    unittest.main()
