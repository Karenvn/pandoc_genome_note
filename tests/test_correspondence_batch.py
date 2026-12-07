from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURE = REPO_ROOT / "tests" / "fixtures" / "wellcome-genome-notes" / "minimal-valid.xml"


def load_batch():
    name = "gn_batch_correspondence_tests"
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / "workflow" / "batch.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


batch = load_batch()


class CorrespondenceBatchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def source(self, frontmatter: str) -> Path:
        markdown = self.root / "example.md"
        markdown.write_text(
            f"---\n{frontmatter.strip()}\n---\n\nExample body.\n", encoding="utf-8"
        )
        return markdown

    def test_either_personal_author_field_can_supply_corresponding_author(self) -> None:
        for field in ("author", "last-author"):
            with self.subTest(field=field):
                batch.validate_corresponding_author(
                    self.source(
                        f"""{field}:
  - given-names: Ada
    surname: Example
    email: ada@example.org
    corresp: 'yes'
"""
                    )
                )

    def test_unmarked_and_explicit_no_other_authors_are_allowed(self) -> None:
        batch.validate_corresponding_author(
            self.source(
                """author:
  - given-names: First
    surname: Example
    email: first@example.org
  - given-names: Second
    surname: Example
    email: second@example.org
    corresp: 'no'
last-author:
  - given-names: Final
    surname: Example
    email: final@example.org
    corresp: 'yes'
"""
            )
        )

    def test_multiple_personal_corresponding_authors_are_allowed(self) -> None:
        batch.validate_corresponding_author(
            self.source(
                """author:
  - given-names: First
    surname: Example
    email: first@example.org
    corresp: 'yes'
last-author:
  - given-names: Final
    surname: Example
    email: final@example.org
    corresp: 'yes'
"""
            )
        )

    def test_collective_only_correspondence_is_accepted(self) -> None:
        batch.validate_corresponding_author(
            self.source(
                """author:
  - given-names: Ada
    surname: Example
    email: ada@example.org
collab:
  - name: Darwin Tree of Life Consortium
    corresp: 'yes'
    email: collective@example.org
"""
            )
        )

    def test_ordered_collective_without_email_is_allowed(self) -> None:
        markdown = self.source(
            """author:
  - collab: oreina (Papillons de France)
  - given-names: Ada
    surname: Example
    email: ada@example.org
    corresp: 'yes'
"""
        )
        batch.validate_personal_author_emails(markdown)
        batch.validate_corresponding_author(markdown)

    def test_ordered_collective_can_supply_correspondence(self) -> None:
        markdown = self.source(
            """author:
  - collab: Example Collective
    email: collective@example.org
    corresp: 'yes'
"""
        )
        batch.validate_personal_author_emails(markdown)
        batch.validate_corresponding_author(markdown)

    def test_ordered_collective_correspondent_requires_name_and_email(self) -> None:
        for entry, message in (
            ("collab: ''\n    email: collective@example.org", "no collective name"),
            ("collab: Example Collective", "plausible email"),
            ("collab: Example Collective\n    email: invalid", "plausible email"),
        ):
            with self.subTest(entry=entry):
                markdown = self.source(f"author:\n  - {entry}\n    corresp: 'yes'\n")
                with self.assertRaisesRegex(batch.WorkflowError, message):
                    batch.validate_corresponding_author(markdown)

    def test_missing_or_explicit_no_correspondence_is_rejected(self) -> None:
        for marker in ("", "    corresp: 'no'\n"):
            with self.subTest(marker=marker):
                markdown = self.source(
                    "author:\n  - given-names: Ada\n    surname: Example\n"
                    "    email: ada@example.org\n" + marker +
                    "collab:\n  - name: Example Collective\n    corresp: 'no'\n"
                )
                with self.assertRaisesRegex(
                    batch.WorkflowError, "example-note:.*corresponding author"
                ):
                    batch.validate_corresponding_author(markdown, "example-note")

    def test_collective_yaml_boolean_correspondence_is_accepted(self) -> None:
        for marker in ("yes", "true"):
            with self.subTest(marker=marker):
                batch.validate_corresponding_author(self.source(
                    "collab:\n  - name: Example Collective\n"
                    f"    corresp: {marker}\n    email: group@example.org\n"
                ))

    def test_collective_yaml_boolean_no_does_not_count(self) -> None:
        for marker in ("no", "false"):
            with self.subTest(marker=marker):
                with self.assertRaisesRegex(batch.WorkflowError, "corresponding author"):
                    batch.validate_corresponding_author(self.source(
                        "collab:\n  - name: Example Collective\n"
                        f"    corresp: {marker}\n    email: group@example.org\n"
                    ))

    def test_collective_correspondent_requires_name_and_email(self) -> None:
        for name in ("", "    name: Example Collective\n"):
            for email in ("", "    email: invalid\n", "    email: group@example.org\n"):
                if name and email == "    email: group@example.org\n":
                    continue
                with self.subTest(name=name, email=email):
                    with self.assertRaises(batch.WorkflowError):
                        batch.validate_corresponding_author(
                            self.source("collab:\n  - corresp: 'yes'\n" + name + email)
                        )

    def test_submitter_cannot_supply_correspondence(self) -> None:
        with self.assertRaisesRegex(batch.WorkflowError, "corresponding author"):
            batch.validate_corresponding_author(
                self.source(
                    "submitter:\n  - given-names: Example\n    surname: Submitter\n"
                    "    email: submitter@example.org\n    corresp: 'yes'\n"
                )
            )

    def test_malformed_marker_is_rejected_even_with_another_corresponding_author(self) -> None:
        for field in ("author", "last-author", "collab"):
            for marker in ("true", "false", "'perhaps'", "'YES'", "''", "null", "1", "[yes]"):
                if field == "collab" and marker in {"true", "false"}:
                    continue
                with self.subTest(field=field, marker=marker):
                    other_field = "last-author" if field == "author" else "author"
                    markdown = self.source(
                        f"""{other_field}:
  - given-names: Valid
    surname: Correspondent
    email: valid@example.org
    corresp: 'yes'
{field}:
  - given-names: Invalid
    surname: Correspondent
    name: Example Collective
    email: invalid@example.org
    corresp: {marker}
"""
                    )
                    with self.assertRaisesRegex(batch.WorkflowError, "invalid corresp"):
                        batch.validate_corresponding_author(markdown)

    def test_named_collective_in_personal_field_is_not_a_corresponding_person(self) -> None:
        markdown = self.source(
            """author:
  - name: Example Collective
    email: collective@example.org
    corresp: 'yes'
"""
        )
        with self.assertRaisesRegex(batch.WorkflowError, "no personal name"):
            batch.validate_corresponding_author(markdown)

    def test_prepare_blocks_before_build_output_or_public_checks(self) -> None:
        markdown = self.source(
            """author:
  - given-names: Ada
    surname: Example
    email: ada@example.org
"""
        )
        output = self.root / "_wor_output"
        record = SimpleNamespace(tolid="xxExaSpec1")
        with (
            patch.object(batch, "load_note_context", return_value=(self.root / "context.json", {})),
            patch.object(batch, "build_record", return_value=record),
            patch.object(batch, "select_markdown", return_value=markdown),
            patch.object(batch, "check_public_records") as public_checks,
            patch.object(batch, "run_command") as build,
            patch.object(batch, "build_flat_zip") as packaging,
        ):
            with self.assertRaisesRegex(batch.WorkflowError, "corresponding author"):
                batch.prepare_note(self.root, output, {}, True, "Example Project")
        public_checks.assert_not_called()
        build.assert_not_called()
        packaging.assert_not_called()
        self.assertFalse(output.exists())

    def prepared(self, article_text: str, archived_text: str | None = None):
        xml = self.root / "xxExaSpec1.xml"
        xml.write_text(article_text, encoding="utf-8")
        package = self.root / "xxExaSpec1.zip"
        with zipfile.ZipFile(package, "w") as archive:
            archive.writestr(xml.name, archived_text if archived_text is not None else article_text)
            archive.writestr("figure1.gif", b"GIF89a")
            archive.writestr("figure1.tif", b"II*\x00")
        previous_report = {
            "profile_id": "obsolete-profile",
            "profile_version": "1.4.3",
            "profile_sha256": "old-profile-hash",
            "passed": True,
            "errors": 0,
        }
        preflight = self.root / "preflight.json"
        preflight.write_text(json.dumps(previous_report), encoding="utf-8")
        return batch.PreparedNote(
            source_dir=self.root,
            markdown=self.root / "note.md",
            context_json=self.root / "context.json",
            record=SimpleNamespace(
                tolid="xxExaSpec1",
                species="Example species",
                study_accession="PRJEB1",
                assembly_accessions=["GCA_000000001.1"],
            ),
            gateway_area="Example Project",
            output_dir=self.root,
            benchmark_xml=self.root / "benchmark.xml",
            benchmark_json=self.root / "benchmark.json",
            article_xml=xml,
            package_zip=package,
            preflight_json=preflight,
            dtd_json=self.root / "dtd.json",
            profile_report=previous_report,
        )

    def config(self):
        return {
            "api": {
                "endpoint": "https://example.invalid/api",
                "username": "tol-genome-note@sanger.ac.uk",
                "timeout_seconds": 1,
            }
        }

    def test_submit_rechecks_current_missing_correspondent_despite_old_passing_report(self) -> None:
        article = FIXTURE.read_text(encoding="utf-8").replace(' corresp="yes"', "")
        prepared = self.prepared(article)
        with patch.object(batch, "post_file") as post:
            with self.assertRaises(batch.WorkflowError):
                batch.submit_note(prepared, "example-batch", self.config(), "secret")
        post.assert_not_called()
        self.assertFalse((self.root / "receipts").exists())
        self.assertFalse(json.loads(prepared.preflight_json.read_text())["passed"])
        self.assertTrue((self.root / "pre-submit-preflight.log").is_file())

    def test_submit_blocks_missing_city_despite_old_passing_report(self) -> None:
        article = FIXTURE.read_text(encoding="utf-8").replace("<city>Hinxton</city>", "")
        prepared = self.prepared(article)
        with patch.object(batch, "post_file") as post:
            with self.assertRaises(batch.WorkflowError):
                batch.submit_note(prepared, "example-batch", self.config(), "secret")
        post.assert_not_called()
        self.assertFalse((self.root / "receipts").exists())
        report = json.loads(prepared.preflight_json.read_text())
        self.assertFalse(report["passed"])
        self.assertIn(
            "profile-affiliation-city-missing", {finding["code"] for finding in report["findings"]}
        )

    def test_submit_rejects_stale_zip_when_sidecar_xml_is_corrected(self) -> None:
        current = FIXTURE.read_text(encoding="utf-8")
        stale = current.replace(' corresp="yes"', "")
        prepared = self.prepared(current, archived_text=stale)
        with patch.object(batch, "post_file") as post:
            with self.assertRaises(batch.WorkflowError):
                batch.submit_note(prepared, "example-batch", self.config(), "secret")
        post.assert_not_called()
        self.assertFalse((self.root / "receipts").exists())
        report = json.loads(prepared.preflight_json.read_text())
        self.assertIn("zip-xml-mismatch", {finding["code"] for finding in report["findings"]})

    def test_collective_current_package_reaches_post(self) -> None:
        article = FIXTURE.read_text(encoding="utf-8").replace(' corresp="yes"', "", 1).replace(
            '<contrib contrib-type="author"><collab>Example Collective Author</collab>',
            '<contrib contrib-type="author" corresp="yes">'
            '<collab>Example Collective Author</collab><email>group@example.org</email>',
            1,
        )
        prepared = self.prepared(article)
        with patch.object(
            batch, "post_file", return_value=(200, {}, b'{"article": 123, "versionId": 456}')
        ) as post:
            batch.submit_note(prepared, "example-batch", self.config(), "secret")
        post.assert_called_once()
        self.assertTrue(prepared.profile_report["passed"])

    def test_valid_current_package_reaches_post_and_refreshes_profile_evidence(self) -> None:
        prepared = self.prepared(FIXTURE.read_text(encoding="utf-8"))
        with patch.object(
            batch, "post_file", return_value=(200, {}, b'{"article": 123, "versionId": 456}')
        ) as post:
            receipt, receipt_path = batch.submit_note(
                prepared, "example-batch", self.config(), "secret"
            )
        post.assert_called_once()
        self.assertEqual(receipt["outcome"], "accepted")
        self.assertEqual(receipt["article_id"], 123)
        self.assertTrue(receipt_path.is_file())
        report = json.loads(prepared.preflight_json.read_text())
        self.assertTrue(report["passed"])
        self.assertEqual(prepared.profile_report, report)
        self.assertNotEqual(receipt["profile_sha256"], "old-profile-hash")
        self.assertEqual(receipt["profile_sha256"], report["profile_sha256"])
        self.assertNotIn("secret", receipt_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
