from __future__ import annotations

import subprocess
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET


REPO_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_PATH = REPO_ROOT / "templates" / "tol_jats_publishing.xml"


class CorrespondenceTemplateTests(unittest.TestCase):
    def render_contributor(self, field: str, marker: str | None) -> ET.Element:
        entry = (
            "  - name: Example Collective\n"
            if field == "collab"
            else "  - given-names: Example\n    surname: Author\n"
        )
        if marker is not None:
            entry += f"    corresp: {marker}\n"
        source = (
            f"---\ntitle: Example\n{field}:\n{entry}"
            "    email: example@example.org\n---\n\nExample body.\n"
        )
        contributors = self.render_contributors(source)
        self.assertEqual(len(contributors), 1)
        return contributors[0]

    def render_contributors(self, source: str) -> list[ET.Element]:
        completed = subprocess.run(
            [
                "pandoc",
                "--wrap=none",
                "--from=markdown",
                "--to=jats",
                f"--lua-filter={REPO_ROOT / 'filters' / 'normalize_pandoc_inputs.lua'}",
                f"--template={TEMPLATE_PATH}",
            ],
            input=source,
            check=True,
            capture_output=True,
            text=True,
        )
        root = ET.fromstring(completed.stdout)
        return root.findall(
            './front/article-meta/contrib-group/contrib[@contrib-type="author"]'
        )

    def test_collective_can_lead_the_ordered_author_list(self) -> None:
        contributors = self.render_contributors("""---
title: Example
author:
  - collab: 'Museum & Field Network'
    roles:
      - credit: Investigation
    affiliation: '1'
  - given-names: Example
    surname: Author
    email: example@example.org
    corresp: 'yes'
    affiliation: '1'
collab:
  - name: Legacy Collective
last-author:
  - given-names: Example
    surname: Senior
    email: senior@example.org
affiliation:
  - id: '1'
    organization: Example Institute
    city: London
    state: England
    country: GB
---

Example body.
""")
        self.assertEqual(
            [
                author.findtext("collab") or author.findtext("name/surname")
                for author in contributors
            ],
            ["Museum & Field Network", "Author", "Legacy Collective", "Senior"],
        )
        collective, corresponding_author, *_ = contributors
        self.assertIsNone(collective.find("name"))
        self.assertIsNone(collective.find("email"))
        self.assertIsNone(collective.get("corresp"))
        self.assertEqual(collective.findtext("role"), "Investigation")
        self.assertEqual(collective.findtext("xref[@ref-type='aff'][@rid='a1']"), "1")
        self.assertEqual(corresponding_author.get("corresp"), "yes")

    def test_personal_author_yes_is_preserved(self) -> None:
        for field in ("author", "last-author"):
            with self.subTest(field=field):
                self.assertEqual(
                    self.render_contributor(field, "'yes'").get("corresp"), "yes"
                )

    def test_personal_author_no_is_preserved(self) -> None:
        for field in ("author", "last-author"):
            with self.subTest(field=field):
                self.assertEqual(
                    self.render_contributor(field, "'no'").get("corresp"), "no"
                )

    def test_omitted_personal_author_marker_stays_absent(self) -> None:
        for field in ("author", "last-author"):
            with self.subTest(field=field):
                self.assertIsNone(self.render_contributor(field, None).get("corresp"))

    def test_invalid_personal_author_markers_are_not_promoted_to_yes(self) -> None:
        for field in ("author", "last-author"):
            for marker, expected in (
                ("true", "true"),
                ("'false'", "false"),
                ("'perhaps'", "perhaps"),
            ):
                with self.subTest(field=field, marker=marker):
                    self.assertEqual(
                        self.render_contributor(field, marker).get("corresp"), expected
                    )

    def test_collective_marker_is_preserved_for_validation(self) -> None:
        for marker, expected in (
            ("'yes'", "yes"),
            ("'no'", "no"),
            ("true", "yes"),
            ("yes", "yes"),
            ("false", "no"),
            ("no", "no"),
            ("'true'", "true"),
            ("'perhaps'", "perhaps"),
            (None, None),
        ):
            with self.subTest(marker=marker):
                self.assertEqual(
                    self.render_contributor("collab", marker).get("corresp"), expected
                )


if __name__ == "__main__":
    unittest.main()
