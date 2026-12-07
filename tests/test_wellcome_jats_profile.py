from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
VALIDATOR_PATH = REPO_ROOT / "validators" / "wellcome_jats.py"
LEGACY_PROFILE_PATH = REPO_ROOT / "profiles" / "wellcome-genome-notes" / "1.0.0.json"
HISTORICAL_PROFILE_PATH = (
    REPO_ROOT / "profiles" / "wellcome-genome-notes" / "1.1.0.json"
)
HISTORICAL_PROFILE_1_2_PATH = (
    REPO_ROOT / "profiles" / "wellcome-genome-notes" / "1.2.0.json"
)
HISTORICAL_PROFILE_1_3_PATH = (
    REPO_ROOT / "profiles" / "wellcome-genome-notes" / "1.3.0.json"
)
HISTORICAL_PROFILE_1_4_PATH = (
    REPO_ROOT / "profiles" / "wellcome-genome-notes" / "1.4.0.json"
)
HISTORICAL_PROFILE_1_4_1_PATH = (
    REPO_ROOT / "profiles" / "wellcome-genome-notes" / "1.4.1.json"
)
HISTORICAL_PROFILE_1_4_2_PATH = (
    REPO_ROOT / "profiles" / "wellcome-genome-notes" / "1.4.2.json"
)
HISTORICAL_PROFILE_1_4_3_PATH = (
    REPO_ROOT / "profiles" / "wellcome-genome-notes" / "1.4.3.json"
)
HISTORICAL_PROFILE_1_4_5_PATH = (
    REPO_ROOT / "profiles" / "wellcome-genome-notes" / "1.4.5.json"
)
PROFILE_PATH = REPO_ROOT / "profiles" / "wellcome-genome-notes" / "1.4.8.json"
FIXTURE_PATH = (
    REPO_ROOT
    / "tests"
    / "fixtures"
    / "wellcome-genome-notes"
    / "minimal-valid.xml"
)
HISTORICAL_FIXTURE_PATH = FIXTURE_PATH.with_name("minimal-valid-1.1.0.xml")
HISTORICAL_FIXTURE_1_2_PATH = FIXTURE_PATH.with_name("minimal-valid-1.2.0.xml")
HISTORICAL_FIXTURE_1_3_PATH = FIXTURE_PATH.with_name("minimal-valid-1.3.0.xml")
HISTORICAL_FIXTURE_1_4_PATH = FIXTURE_PATH.with_name("minimal-valid-1.4.0.xml")
HISTORICAL_FIXTURE_1_4_1_PATH = FIXTURE_PATH.with_name("minimal-valid-1.4.1.xml")
HISTORICAL_FIXTURE_1_4_2_PATH = FIXTURE_PATH.with_name("minimal-valid-1.4.2.xml")
HISTORICAL_FIXTURE_1_4_3_PATH = FIXTURE_PATH.with_name("minimal-valid-1.4.3.xml")
TEMPLATE_PATH = REPO_ROOT / "templates" / "tol_jats_publishing.xml"
VALIDATOR_WRAPPER_PATH = REPO_ROOT / "bin" / "gn-jats-validate"

spec = importlib.util.spec_from_file_location("wellcome_jats", VALIDATOR_PATH)
assert spec and spec.loader
validator = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = validator
spec.loader.exec_module(validator)


class ProfileValidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.profile = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
        cls.historical_profile_1_4_5 = json.loads(
            HISTORICAL_PROFILE_1_4_5_PATH.read_text(encoding="utf-8")
        )
        cls.legacy_profile = json.loads(LEGACY_PROFILE_PATH.read_text(encoding="utf-8"))
        cls.historical_profile = json.loads(
            HISTORICAL_PROFILE_PATH.read_text(encoding="utf-8")
        )
        cls.historical_profile_1_2 = json.loads(
            HISTORICAL_PROFILE_1_2_PATH.read_text(encoding="utf-8")
        )
        cls.historical_profile_1_3 = json.loads(
            HISTORICAL_PROFILE_1_3_PATH.read_text(encoding="utf-8")
        )
        cls.historical_profile_1_4 = json.loads(
            HISTORICAL_PROFILE_1_4_PATH.read_text(encoding="utf-8")
        )
        cls.historical_profile_1_4_1 = json.loads(
            HISTORICAL_PROFILE_1_4_1_PATH.read_text(encoding="utf-8")
        )
        cls.historical_profile_1_4_2 = json.loads(
            HISTORICAL_PROFILE_1_4_2_PATH.read_text(encoding="utf-8")
        )
        cls.historical_profile_1_4_3 = json.loads(
            HISTORICAL_PROFILE_1_4_3_PATH.read_text(encoding="utf-8")
        )
        cls.valid_xml = FIXTURE_PATH.read_text(encoding="utf-8")
        cls.historical_valid_xml = HISTORICAL_FIXTURE_PATH.read_text(
            encoding="utf-8"
        )
        cls.historical_valid_xml_1_2 = HISTORICAL_FIXTURE_1_2_PATH.read_text(
            encoding="utf-8"
        )
        cls.historical_valid_xml_1_3 = HISTORICAL_FIXTURE_1_3_PATH.read_text(
            encoding="utf-8"
        )
        cls.historical_valid_xml_1_4 = HISTORICAL_FIXTURE_1_4_PATH.read_text(
            encoding="utf-8"
        )
        cls.historical_valid_xml_1_4_1 = HISTORICAL_FIXTURE_1_4_1_PATH.read_text(
            encoding="utf-8"
        )
        cls.historical_valid_xml_1_4_2 = HISTORICAL_FIXTURE_1_4_2_PATH.read_text(
            encoding="utf-8"
        )
        cls.historical_valid_xml_1_4_3 = HISTORICAL_FIXTURE_1_4_3_PATH.read_text(
            encoding="utf-8"
        )

    def findings_for(self, xml_text: str, profile=None):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test.xml"
            path.write_text(xml_text, encoding="utf-8")
            return validator.check_xml_rules(path, profile or self.profile)[2]

    def error_codes(self, xml_text: str, profile=None) -> set[str]:
        return {
            finding.code
            for finding in self.findings_for(xml_text, profile)
            if finding.severity == "ERROR"
        }

    def zip_error_codes(self, entries: dict[str, bytes]) -> set[str]:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            xml_path = root / "article.xml"
            zip_path = root / "article.zip"
            xml_path.write_text(self.valid_xml, encoding="utf-8")
            with zipfile.ZipFile(zip_path, "w") as archive:
                archive.writestr("article.xml", self.valid_xml.encode("utf-8"))
                for name, content in entries.items():
                    archive.writestr(name, content)
            findings = []
            validator.check_zip_rules(
                zip_path,
                xml_path,
                ["figure1.gif"],
                self.profile,
                findings,
            )
            return {
                finding.code
                for finding in findings
                if finding.severity == "ERROR"
            }

    def test_known_good_fixture_passes(self) -> None:
        self.assertEqual(self.error_codes(self.valid_xml), set())

    def test_submission_zip_accepts_matching_gif_and_tiff(self) -> None:
        self.assertEqual(
            self.zip_error_codes(
                {"figure1.gif": b"GIF89a", "figure1.tif": b"II*\x00"}
            ),
            set(),
        )

    def test_submission_zip_requires_matching_tiff(self) -> None:
        self.assertIn(
            "graphic-tiff-missing",
            self.zip_error_codes({"figure1.gif": b"GIF89a"}),
        )

    def test_validator_wrapper_uses_current_profile(self) -> None:
        completed = subprocess.run(
            [str(VALIDATOR_WRAPPER_PATH), str(FIXTURE_PATH)],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertIn("v1.4.8", completed.stdout)

    def test_validator_default_uses_current_profile(self) -> None:
        self.assertEqual(validator.parse_args([]).profile, PROFILE_PATH)

    def test_missing_corresponding_author_is_rejected(self) -> None:
        broken = self.valid_xml.replace(' corresp="yes"', "", 1)
        self.assertIn("profile-corresponding-author-missing", self.error_codes(broken))

    def test_corresp_no_does_not_satisfy_requirement(self) -> None:
        broken = self.valid_xml.replace('corresp="yes"', 'corresp="no"', 1)
        codes = self.error_codes(broken)
        self.assertIn("profile-corresponding-author-missing", codes)
        self.assertNotIn("profile-corresponding-author-marker", codes)

    def test_malformed_corresp_values_are_rejected(self) -> None:
        for marker in ("", "true", "false", "YES", "yes "):
            with self.subTest(marker=marker):
                broken = self.valid_xml.replace(
                    'corresp="yes"', f'corresp="{marker}"', 1
                )
                codes = self.error_codes(broken)
                self.assertIn("profile-corresponding-author-marker", codes)
                self.assertIn("profile-corresponding-author-missing", codes)

    def test_submitter_and_reviewer_flags_do_not_satisfy_requirement(self) -> None:
        unmarked = self.valid_xml.replace(' corresp="yes"', "", 1)
        misplaced_flags = (
            (
                '<contrib contrib-type="submitter">',
                '<contrib contrib-type="submitter" corresp="yes">',
            ),
            (
                '<contrib contrib-type="author"><name><surname>Benchmarking</surname>',
                '<contrib contrib-type="author" corresp="yes">'
                '<name><surname>Benchmarking</surname>',
            ),
        )
        for old, new in misplaced_flags:
            with self.subTest(contributor=old):
                self.assertIn(
                    "profile-corresponding-author-missing",
                    self.error_codes(unmarked.replace(old, new, 1)),
                )

    def collective_correspondence_xml(self) -> str:
        return self.valid_xml.replace(' corresp="yes"', "", 1).replace(
            '<contrib contrib-type="author"><collab>Example Collective Author</collab>',
            '<contrib contrib-type="author" corresp="yes">'
            '<collab>Example Collective Author</collab><email>group@example.org</email>',
            1,
        )

    def test_collective_correspondence_is_accepted(self) -> None:
        self.assertEqual(self.error_codes(self.collective_correspondence_xml()), set())

    def test_profile_1_4_4_preserves_personal_correspondence_requirement(self) -> None:
        historical = json.loads(PROFILE_PATH.with_name("1.4.4.json").read_text())
        codes = self.error_codes(self.collective_correspondence_xml(), historical)
        self.assertIn("profile-corresponding-author-name", codes)
        self.assertIn("profile-corresponding-author-missing", codes)

    def test_collective_correspondence_requires_nonempty_name(self) -> None:
        broken = self.collective_correspondence_xml().replace(
            '<collab>Example Collective Author</collab>', '<collab> </collab>', 1
        )
        self.assertIn("profile-corresponding-author-name", self.error_codes(broken))

    def test_collective_correspondence_requires_direct_plausible_email(self) -> None:
        for email in ("", "group", "group@example", "group @example.org", "group@example.org "):
            with self.subTest(email=email):
                broken = self.collective_correspondence_xml().replace(
                    '<email>group@example.org</email>', f'<email>{email}</email>', 1
                )
                codes = self.error_codes(broken)
                self.assertIn("profile-corresponding-author-email", codes)
                self.assertIn("profile-corresponding-author-missing", codes)

    def test_corresponding_author_requires_nonempty_personal_name(self) -> None:
        broken = self.valid_xml.replace(
            '<name><surname>Example</surname><given-names>Ada</given-names></name>',
            '<name><surname/><given-names/></name>',
            1,
        )
        self.assertIn("profile-corresponding-author-name", self.error_codes(broken))

    def test_corresponding_author_requires_direct_email(self) -> None:
        for replacement in ("", '<xref ref-type="corresp" rid="c1"/>'):
            with self.subTest(replacement=replacement):
                broken = self.valid_xml.replace(
                    '<email>ada@example.org</email>', replacement, 1
                ).replace(
                    '<custom-meta-group>',
                    '<author-notes><corresp id="c1"><email>ada@example.org</email>'
                    '</corresp></author-notes><custom-meta-group>',
                    1,
                )
                self.assertIn(
                    "profile-corresponding-author-email", self.error_codes(broken)
                )

    def test_corresponding_author_requires_plausible_email(self) -> None:
        for email in (
            "",
            "ada",
            "ada@example",
            "ada@-example.org",
            "ada@example..org",
            " ada@example.org",
            "ada@exam ple.org",
        ):
            with self.subTest(email=email):
                broken = self.valid_xml.replace("ada@example.org", email, 1)
                self.assertIn(
                    "profile-corresponding-author-email", self.error_codes(broken)
                )

    def test_multiple_corresponding_authors_are_accepted(self) -> None:
        changed = self.valid_xml.replace(
            '<aff id="a1">',
            '<contrib contrib-type="author" corresp="yes">'
            '<name><surname>Final</surname><given-names>Ben</given-names></name>'
            '<email>ben@example.org</email></contrib><aff id="a1">',
            1,
        )
        self.assertEqual(self.error_codes(changed), set())

    def test_final_author_after_collective_can_be_corresponding_author(self) -> None:
        changed = self.valid_xml.replace(' corresp="yes"', "", 1).replace(
            '<aff id="a1">',
            '<contrib contrib-type="author" corresp="yes">'
            '<name><surname>Final</surname><given-names>Ben</given-names></name>'
            '<email>ben@example.org</email></contrib><aff id="a1">',
            1,
        )
        self.assertEqual(self.error_codes(changed), set())

    def test_submitter_is_shared_team_identity(self) -> None:
        broken = self.valid_xml.replace(
            "<surname>Sanger</surname><given-names>Tree of Life Team</given-names>",
            "<surname>van Niekerk</surname><given-names>Karen</given-names>",
            1,
        )
        self.assertIn("profile-submitter", self.error_codes(broken))

    def test_template_places_last_author_after_collectives(self) -> None:
        source = """---
title: Example
author:
  - given-names: First
    surname: Author
collab:
  - name: Example Collective
last-author:
  - given-names: Final
    surname: Author
    email: final@example.org
    corresp: 'yes'
affiliation:
  - id: '1'
    organization: Example Institute
    country: GB
abstract: Example abstract.
keywords: [example]
---

Example body.
"""
        completed = subprocess.run(
            [
                "pandoc",
                "--wrap=none",
                "--from=markdown",
                "--to=jats",
                f"--template={TEMPLATE_PATH}",
            ],
            input=source,
            check=True,
            capture_output=True,
            text=True,
        )
        root = ET.fromstring(completed.stdout)
        contributors = root.findall(
            './front/article-meta/contrib-group/contrib[@contrib-type="author"]'
        )
        self.assertEqual(
            [
                contributor.findtext("name/given-names")
                or contributor.findtext("collab")
                for contributor in contributors
            ],
            ["First", "Example Collective", "Final"],
        )
        self.assertEqual(contributors[-1].attrib.get("corresp"), "yes")
        self.assertEqual(contributors[-1].findtext("email"), "final@example.org")
        findings = []
        validator.check_corresponding_authors(
            findings, root.find("front/article-meta"), self.profile
        )
        self.assertEqual(findings, [])

    def test_gateway_area_comment_is_required(self) -> None:
        broken = self.valid_xml.replace(
            "<!-- Gateway area: Example Project -->",
            "",
            1,
        )
        self.assertIn("profile-gateway-area", self.error_codes(broken))

    def test_article_type_is_exact(self) -> None:
        broken = self.valid_xml.replace('article-type="other"', 'article-type="data-article"', 1)
        self.assertIn("profile-article-type", self.error_codes(broken))

    def test_category_capitalisation_is_exact(self) -> None:
        broken = self.valid_xml.replace("Biological sciences", "Biological Sciences", 1)
        self.assertIn("profile-article-categories", self.error_codes(broken))

    def test_collective_author_line_break_is_rejected(self) -> None:
        broken = self.valid_xml.replace(
            "Example Collective Author", "Example Collective\nAuthor", 1
        )
        self.assertIn("profile-author-line-break", self.error_codes(broken))

    def test_new_credit_vocab_markup_is_rejected(self) -> None:
        broken = self.valid_xml.replace(
            '<role content-type="http://credit.niso.org/">Investigation</role>',
            '<role vocab="credit">Investigation</role>',
            1,
        )
        self.assertIn("profile-credit-markup", self.error_codes(broken))

    def test_every_affiliation_requires_a_nonblank_city(self) -> None:
        prior_profile = json.loads(PROFILE_PATH.with_name("1.4.6.json").read_text())
        for city in ("", "<city/>", "<city>   </city>"):
            with self.subTest(city=city):
                extra_affiliation = (
                    '<aff id="a2"><institution>Another Institute</institution>'
                    f'{city}<country country="DE"/></aff>'
                )
                xml = self.valid_xml.replace("</aff>", f"</aff>{extra_affiliation}", 1)
                errors = [
                    finding for finding in self.findings_for(xml) if finding.severity == "ERROR"
                ]
                self.assertEqual(
                    [finding.code for finding in errors],
                    ["profile-affiliation-city-missing"],
                )
                self.assertIn("'a2'", errors[0].message)
                self.assertEqual(self.error_codes(xml, prior_profile), set())

    def test_main_article_with_a_named_author_requires_an_affiliation(self) -> None:
        xml = re.sub(r"<aff\b.*?</aff>", "", self.valid_xml, count=1, flags=re.S)
        self.assertIn("profile-affiliation-missing", self.error_codes(xml))

    def test_collective_only_article_may_omit_affiliations(self) -> None:
        xml = re.sub(
            r'<contrib contrib-type="author">\s*<name>.*?</contrib>',
            "",
            self.collective_correspondence_xml(),
            count=1,
            flags=re.S,
        )
        without_affiliations = re.sub(
            r"<aff\b.*?</aff>", "", xml, count=1, flags=re.S
        )
        self.assertEqual(self.error_codes(without_affiliations), set())
        previous_profile = json.loads(PROFILE_PATH.with_name("1.4.7.json").read_text())
        self.assertEqual(
            self.error_codes(without_affiliations, previous_profile),
            {"profile-affiliation-missing"},
        )
        self.assertEqual(
            self.error_codes(xml.replace("<city>Hinxton</city>", "")),
            {"profile-affiliation-city-missing"},
        )

    def test_every_affiliation_requires_a_country_code(self) -> None:
        broken = self.valid_xml.replace('<country country="GB"/>', "", 1)
        self.assertIn(
            "profile-affiliation-country-missing", self.error_codes(broken)
        )

    def test_plain_text_funding_statement_is_accepted(self) -> None:
        funding = (
            "<funding-group>"
            "<funding-statement>Supported by grant ABC-123.</funding-statement>"
            "<funding-statement><italic>The funders had no role in study design, "
            "data collection and analysis, decision to publish, or preparation "
            "of the manuscript.</italic></funding-statement>"
            "</funding-group>"
        )
        xml_text = self.with_funding(funding)
        self.assertEqual(self.error_codes(xml_text), set())

    def with_funding(self, funding: str) -> str:
        return re.sub(
            r"<funding-group>.*?</funding-group>",
            lambda _: funding,
            self.valid_xml,
            count=1,
            flags=re.S,
        )

    def test_plain_role_statement_is_rejected(self) -> None:
        broken = self.valid_xml.replace("<italic>", "").replace("</italic>", "")
        self.assertIn("profile-funding-role-formatting", self.error_codes(broken))
        self.assertNotIn(
            "profile-funding-role-formatting",
            self.error_codes(broken, self.historical_profile_1_4_5),
        )

    def test_combined_grant_and_role_statement_is_rejected(self) -> None:
        broken = self.with_funding(
            "<funding-group><funding-statement>Supported by grant ABC-123. "
            f"{validator.STANDARD_FUNDER_ROLE_STATEMENT}"
            "</funding-statement></funding-group>"
        )
        self.assertIn("profile-funding-role-separate", self.error_codes(broken))

    def test_role_statement_must_follow_grant_narrative(self) -> None:
        broken = self.with_funding(
            "<funding-group><funding-statement><italic>"
            f"{validator.STANDARD_FUNDER_ROLE_STATEMENT}"
            "</italic></funding-statement>"
            "<funding-statement>Supported by grant ABC-123.</funding-statement>"
            "</funding-group>"
        )
        self.assertIn("profile-funding-statement-order", self.error_codes(broken))

    def test_no_role_statement_is_accepted_when_not_applicable(self) -> None:
        xml_text = self.with_funding(
            "<funding-group><funding-statement>Supported by grant ABC-123."
            "</funding-statement></funding-group>"
        )
        self.assertEqual(self.error_codes(xml_text), set())

    def test_duplicate_grant_statements_are_rejected(self) -> None:
        broken = self.with_funding(
            "<funding-group>"
            "<funding-statement>Supported by grant ABC-123.</funding-statement>"
            "<funding-statement>Supported by grant XYZ-456.</funding-statement>"
            "</funding-group>"
        )
        self.assertIn("profile-funding-statement-missing-grants", self.error_codes(broken))

    def test_missing_funding_statement_is_rejected(self) -> None:
        self.assertIn(
            "profile-funding-statement-count", self.error_codes(self.with_funding(""))
        )

    def test_funder_role_sentence_alone_is_rejected(self) -> None:
        for narrative in ("", validator.STANDARD_FUNDER_ROLE_STATEMENT):
            with self.subTest(narrative=narrative):
                broken = self.with_funding(
                    f"<funding-group><funding-statement>{narrative}"
                    "</funding-statement></funding-group>"
                )
                self.assertIn(
                    "profile-funding-statement-missing-grants", self.error_codes(broken)
                )

    def test_every_structured_award_must_appear_in_grant_text(self) -> None:
        broken = self.valid_xml.replace(
            "<award-id>ABC-123</award-id>",
            "<award-id>ABC-123</award-id><award-id>XYZ-456</award-id>",
            1,
        )
        self.assertIn("profile-funding-award-missing", self.error_codes(broken))
        repaired = broken.replace(
            "grant ABC-123.", "grants ABC-123 and XYZ-456.", 1
        )
        self.assertEqual(self.error_codes(repaired), set())

    def test_award_id_must_not_only_match_part_of_another_id(self) -> None:
        broken = self.valid_xml.replace("grant ABC-123.", "grant ABC-1234.", 1)
        self.assertIn("profile-funding-award-missing", self.error_codes(broken))

    def test_italic_in_author_funding_statement_is_rejected(self) -> None:
        funding = (
            "<funding-group><funding-statement>Supported by "
            "<italic>Project Example</italic> (ABC-123)."
            "</funding-statement></funding-group>"
        )
        broken = self.with_funding(funding)
        self.assertIn(
            "profile-funding-statement-formatting", self.error_codes(broken)
        )

    def test_link_in_author_funding_statement_is_rejected(self) -> None:
        funding = (
            "<funding-group><funding-statement>Supported by grant ABC-123 "
            "(<ext-link xlink:href=\"https://doi.org/10.1234/example\">"
            "doi: 10.1234/example</ext-link>)."
            "</funding-statement></funding-group>"
        )
        broken = self.with_funding(funding)
        self.assertIn(
            "profile-funding-statement-formatting", self.error_codes(broken)
        )

    def test_main_body_wrapper_is_rejected(self) -> None:
        broken = self.valid_xml.replace(
            "<body>\n    <fig id=\"f1\">",
            '<body>\n    <sec id="main-body"><title>Main body</title></sec>\n    <fig id="f1">',
            1,
        )
        self.assertIn("profile-main-body-wrapper", self.error_codes(broken))

    def test_third_level_section_is_rejected(self) -> None:
        broken = self.valid_xml.replace(
            "<p>Example.</p></sec></sec>",
            '<sec id="third"><title>Third level</title><p>Example.</p></sec></sec></sec>',
            1,
        )
        self.assertIn("profile-section-depth", self.error_codes(broken))

    def test_reference_identifier_order_is_exact(self) -> None:
        broken = self.valid_xml.replace(
            '<pub-id pub-id-type="pmid">12345</pub-id> <pub-id pub-id-type="doi">10.1234/example</pub-id>',
            '<pub-id pub-id-type="doi">10.1234/example</pub-id> <pub-id pub-id-type="pmid">12345</pub-id>',
            1,
        )
        self.assertIn("profile-pub-id-order", self.error_codes(broken))

    def test_reference_author_display_is_limited_to_three_entries(self) -> None:
        original = (
            "<person-group person-group-type=\"author\">"
            "<name><surname>Example</surname><given-names>A</given-names></name>"
            "</person-group>"
        )
        four_authors = (
            "<person-group person-group-type=\"author\">"
            "<name><surname>Example</surname><given-names>A</given-names></name>"
            "<name><surname>Second</surname><given-names>B</given-names></name>"
            "<collab>Third Consortium</collab>"
            "<name><surname>Fourth</surname><given-names>D</given-names></name>"
            "</person-group>"
        )
        broken = self.valid_xml.replace(original, four_authors, 1)
        self.assertIn("profile-reference-author-count", self.error_codes(broken))

    def test_reference_etal_must_be_terminal(self) -> None:
        original = (
            "<person-group person-group-type=\"author\">"
            "<name><surname>Example</surname><given-names>A</given-names></name>"
            "</person-group>"
        )
        misplaced = (
            "<person-group person-group-type=\"author\"><etal/>"
            "<name><surname>Example</surname><given-names>A</given-names></name>"
            "</person-group>"
        )
        broken = self.valid_xml.replace(original, misplaced, 1)
        self.assertIn("profile-reference-etal", self.error_codes(broken))

    def test_reference_etal_requires_three_retained_entries(self) -> None:
        original = (
            "<person-group person-group-type=\"author\">"
            "<name><surname>Example</surname><given-names>A</given-names></name>"
            "</person-group>"
        )
        two_plus_etal = (
            "<person-group person-group-type=\"author\">"
            "<name><surname>Example</surname><given-names>A</given-names></name>"
            "<collab>Second Consortium</collab><etal/></person-group>"
        )
        broken = self.valid_xml.replace(original, two_plus_etal, 1)
        self.assertIn("profile-reference-etal", self.error_codes(broken))

    def test_three_reference_authors_are_valid_with_or_without_etal(self) -> None:
        original = (
            "<person-group person-group-type=\"author\">"
            "<name><surname>Example</surname><given-names>A</given-names></name>"
            "</person-group>"
        )
        entries = (
            "<name><surname>Example</surname><given-names>A</given-names></name>"
            "<name><surname>Second</surname><given-names>B</given-names></name>"
            "<collab>Third Consortium</collab>"
        )
        without_etal = self.valid_xml.replace(
            original,
            f'<person-group person-group-type="author">{entries}</person-group>',
            1,
        )
        with_etal = self.valid_xml.replace(
            original,
            f'<person-group person-group-type="author">{entries}<etal/></person-group>',
            1,
        )
        self.assertNotIn("profile-reference-etal", self.error_codes(without_etal))
        self.assertNotIn("profile-reference-etal", self.error_codes(with_etal))

    def test_editor_group_is_not_subject_to_author_limit(self) -> None:
        insertion = (
            '<person-group person-group-type="editor">'
            "<name><surname>One</surname></name><name><surname>Two</surname></name>"
            "<name><surname>Three</surname></name><name><surname>Four</surname></name>"
            "</person-group>"
        )
        changed = self.valid_xml.replace("<article-title>Example article</article-title>", insertion + "<article-title>Example article</article-title>", 1)
        self.assertNotIn("profile-reference-author-count", self.error_codes(changed))

    def test_figure_caption_title_must_not_contain_bold(self) -> None:
        broken = self.valid_xml.replace(
            "<title>Example figure.</title>",
            "<title><bold>Example figure.</bold></title>",
            1,
        )
        self.assertIn("profile-figure-caption-bold", self.error_codes(broken))

    def test_figure_explanatory_prose_must_not_remain_in_title(self) -> None:
        broken = self.valid_xml.replace(
            "<title>Example figure.</title>",
            "<title>Example figure. Explanatory text.</title>",
            1,
        )
        self.assertIn("profile-figure-caption-prose", self.error_codes(broken))

    def test_automated_review_personal_name_is_required(self) -> None:
        broken = self.valid_xml.replace(
            "<name><surname>Benchmarking</surname><given-names>Automated</given-names></name>",
            "<collab>Automated Benchmarking</collab>",
            1,
        )
        self.assertIn(
            "profile-automated-review-contributor", self.error_codes(broken)
        )

    def test_automated_review_surname_is_exact(self) -> None:
        broken = self.valid_xml.replace(
            "<surname>Benchmarking</surname>",
            "<surname>Benchmark</surname>",
            1,
        )
        self.assertIn(
            "profile-automated-review-contributor", self.error_codes(broken)
        )

    def test_automated_review_given_names_are_exact(self) -> None:
        broken = self.valid_xml.replace(
            "<given-names>Automated</given-names>",
            "<given-names>Automation</given-names>",
            1,
        )
        self.assertIn(
            "profile-automated-review-contributor", self.error_codes(broken)
        )

    def test_automated_review_rejects_both_personal_and_collective_names(self) -> None:
        broken = self.valid_xml.replace(
            "</name></contrib>",
            "</name><collab>Automated Benchmarking</collab></contrib>",
            1,
        )
        self.assertIn(
            "profile-automated-review-contributor", self.error_codes(broken)
        )

    def test_automated_review_body_must_not_be_empty(self) -> None:
        broken = re.sub(
            r'(<sub-article article-type="reviewer-report" id="auto">.*?<front-stub>.*?</front-stub>)\s*<body>.*?</body>',
            r"\1<body><p></p></body>",
            self.valid_xml,
            count=1,
            flags=re.S,
        )
        self.assertIn("profile-automated-review-body", self.error_codes(broken))

    def test_automated_review_table_xref_is_rejected(self) -> None:
        broken = self.valid_xml.replace(
            "stated threshold.",
            'stated threshold. <xref rid="T5" ref-type="table">Table 5</xref>.',
            1,
        )
        codes = self.error_codes(broken)
        self.assertIn("profile-automated-review-table-xref", codes)
        self.assertIn("profile-automated-review-table-text", codes)

    def test_automated_review_plain_table_reference_is_rejected(self) -> None:
        broken = self.valid_xml.replace(
            "stated threshold.",
            "stated threshold. Results are reported in the table above.",
            1,
        )
        codes = self.error_codes(broken)
        self.assertNotIn("profile-automated-review-table-xref", codes)
        self.assertIn("profile-automated-review-table-text", codes)

    def test_profile_1_1_preserves_historical_table_4_rule(self) -> None:
        self.assertEqual(
            self.error_codes(self.historical_valid_xml, self.historical_profile),
            set(),
        )
        broken = self.historical_valid_xml.replace(
            "provided in Table 4.",
            'provided in <xref rid="T4" ref-type="table">Table 4</xref>.',
            1,
        )
        codes = self.error_codes(broken, self.historical_profile)
        self.assertIn("profile-automated-review-table-xref", codes)
        self.assertIn("profile-automated-review-table-text", codes)

    def test_profile_1_2_preserves_historical_collective_reviewer_rule(self) -> None:
        self.assertEqual(
            self.error_codes(
                self.historical_valid_xml_1_2, self.historical_profile_1_2
            ),
            set(),
        )
        broken = self.historical_valid_xml_1_2.replace(
            "<collab>Automated Benchmarking</collab>",
            "<name><surname>Benchmarking</surname><given-names>Automated</given-names></name>",
            1,
        )
        self.assertIn(
            "profile-automated-review-contributor",
            self.error_codes(broken, self.historical_profile_1_2),
        )

    def test_profile_1_3_preserves_historical_personal_submitter(self) -> None:
        self.assertEqual(
            self.error_codes(
                self.historical_valid_xml_1_3, self.historical_profile_1_3
            ),
            set(),
        )

    def test_profile_1_4_preserves_published_competing_interests_wording(self) -> None:
        self.assertEqual(
            self.error_codes(
                self.historical_valid_xml_1_4, self.historical_profile_1_4
            ),
            set(),
        )

    def test_profile_1_4_2_preserves_historical_three_check_wording(self) -> None:
        self.assertEqual(
            self.error_codes(
                self.historical_valid_xml_1_4_2,
                self.historical_profile_1_4_2,
            ),
            set(),
        )

    def test_profile_1_4_3_preserves_pre_corresponding_author_contract(self) -> None:
        self.assertEqual(
            self.error_codes(
                self.historical_valid_xml_1_4_3,
                self.historical_profile_1_4_3,
            ),
            set(),
        )
        self.assertIn(
            "profile-corresponding-author-missing",
            self.error_codes(self.historical_valid_xml_1_4_3),
        )

    def test_agreed_automated_review_wording_is_required(self) -> None:
        broken = self.valid_xml.replace(
            "Automated Benchmarking has been used",
            "Automated Benchmarking was used",
            1,
        )
        self.assertIn("profile-automated-review-wording", self.error_codes(broken))

    def test_automated_review_competing_interests_are_exact(self) -> None:
        broken = self.valid_xml.replace(
            "This Automated Benchmarking peer-review report was generated automatically and relies on analyses performed by the Tree of Life programme, which also produced the Genome Note under review.",
            "No competing interests were disclosed.",
            1,
        )
        self.assertIn(
            "profile-automated-review-competing-interests",
            self.error_codes(broken),
        )

    def test_automated_review_zenodo_linkout_is_rejected(self) -> None:
        broken = self.valid_xml.replace(
            "public accession records.",
            'public accession records. <ext-link xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="https://doi.org/10.5281/zenodo.1">Zenodo</ext-link>.',
            1,
        )
        codes = self.error_codes(broken)
        self.assertIn("profile-automated-review-linkout", codes)
        self.assertIn("profile-automated-review-forbidden-text", codes)

    def test_canonical_template_uses_team_submitter_and_benchmark_markers(self) -> None:
        template = TEMPLATE_PATH.read_text(encoding="utf-8")
        automated_review = template.split(
            '<sub-article article-type="reviewer-report" id="auto">', 1
        )[1]
        self.assertIn("<surname>Benchmarking</surname>", automated_review)
        self.assertIn("<given-names>Automated</given-names>", automated_review)
        self.assertNotIn("<collab>Automated Benchmarking</collab>", automated_review)
        self.assertNotRegex(automated_review.lower(), r"\btables?\b")
        self.assertIn("<surname>Sanger</surname>", template)
        self.assertIn("<given-names>Tree of Life Team</given-names>", template)
        self.assertIn("<!-- Gateway area: $gateway_area$ -->", template)
        self.assertNotIn("Gateway area:  Darwin Tree of Life", template)
        self.assertIn("GN_AUTOMATED_BENCHMARKING_BODY", automated_review)
        self.assertIn("GN_AUTOMATED_BENCHMARKING_CONFLICT", automated_review)

    def test_renderer_unsafe_spacing_characters_are_rejected(self) -> None:
        literal = self.valid_xml.replace("Example.", "1\u202f000.", 1)
        entity = self.valid_xml.replace("Example.", "1&#160;000.", 1)
        self.assertIn(
            "profile-renderer-unsafe-character", self.error_codes(literal)
        )
        self.assertIn(
            "profile-renderer-unsafe-character", self.error_codes(entity)
        )

    def test_new_rules_are_gated_off_for_historical_profile(self) -> None:
        broken = self.valid_xml.replace(
            "<title>Example figure.</title>",
            "<title><bold>Example figure. More text.</bold></title>",
            1,
        ).replace(
            "stated threshold.",
            'stated threshold. <xref rid="T5" ref-type="table">Table 5</xref>.',
            1,
        ).replace("Example.</p>", "1\u202f000.</p>", 1)
        self.assertNotIn(
            "profile-figure-caption-bold",
            self.error_codes(broken, self.legacy_profile),
        )
        self.assertNotIn(
            "profile-automated-review-table-xref",
            self.error_codes(broken, self.legacy_profile),
        )
        self.assertNotIn(
            "profile-renderer-unsafe-character",
            self.error_codes(broken, self.legacy_profile),
        )


if __name__ == "__main__":
    unittest.main()
