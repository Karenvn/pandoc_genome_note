from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
import zipfile
from unittest.mock import patch
from pathlib import Path
from xml.etree import ElementTree as ET


REPO_ROOT = Path(__file__).resolve().parents[1]
BATCH_PATH = REPO_ROOT / "workflow" / "batch.py"
INJECT_PATH = REPO_ROOT / "filters" / "inject-benchmarking.py"


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


batch = load_module("gn_batch", BATCH_PATH)
injector = load_module("inject_benchmarking", INJECT_PATH)


ACOMPSIA_CONTEXT = {
    "species": "Acompsia subpunctella",
    "tolid": "ilAcoSubp1",
    "bioproject": "PRJEB96678",
    "assemblies_type": "hap_asm",
    "assembly_name": "ilAcoSubp1.hap1.1",
    "hap1_assembly_name": "ilAcoSubp1.hap1.1",
    "hap2_assembly_name": "ilAcoSubp1.hap2.1",
    "sequencing_assembly_run_accessions": "ERR15499529; ERR15500488",
    "hap1_accession": "GCA_976986875.1",
    "hap2_accession": "GCA_976986855.1",
    "kingdom_taxid": 33208,
    "lineage": "Eukaryota; Metazoa; Arthropoda; Insecta; Lepidoptera",
    "ebp_metric": "7.C.Q69",
    "ebp_reference_standard": "6.C.Q40",
    "combined_kmer_completeness": "99.6",
    "hap1_kmer_completeness": "96.2",
    "hap2_kmer_completeness": "96.4",
    "hap1_BUSCO_c": 99.5,
    "hap1_BUSCO_s": 99.0,
    "hap1_BUSCO_d": 0.5,
    "hap1_BUSCO_lineage": "lepidoptera_odb10",
    "hap1_btk_busco_version": "5.7.1",
    "hap2_BUSCO_c": 99.4,
    "hap2_BUSCO_s": 98.9,
    "hap2_BUSCO_d": 0.5,
    "hap2_BUSCO_lineage": "lepidoptera_odb10",
    "hap2_btk_busco_version": "5.7.1",
}

ROSA_AGRESTIS_CONTEXT = {
    "species": "Rosa agrestis",
    "tolid": "drRosAgre1",
    "bioproject": "PRJEB79880",
    "assemblies_type": "hap_asm",
    "assembly_name": "drRosAgre1.hap1.1",
    "hap1_assembly_name": "drRosAgre1.hap1.1",
    "hap2_assembly_name": "drRosAgre1.hap2.1",
    "sequencing_assembly_run_accessions": (
        "ERR13660053; ERR13660054; ERR13660055; ERR13670011"
    ),
    "hap1_accession": "GCA_964662855.1",
    "hap2_accession": "GCA_964662835.1",
    "kingdom_taxid": 33090,
    "lineage": "Eukaryota; Viridiplantae; Streptophyta; Tracheophyta; Rosa; Rosa agrestis",
    "ebp_metric": "6.C.Q67",
    "ebp_reference_standard": "6.C.Q40",
    "combined_kmer_completeness": "98.8",
    "hap1_kmer_completeness": "85.0",
    "hap2_kmer_completeness": "86.0",
    "hap1_BUSCO_c": 98.9,
    "hap1_BUSCO_s": 1.2,
    "hap1_BUSCO_d": 97.7,
    "hap1_BUSCO_lineage": "eudicots_odb10",
    "hap1_btk_busco_version": "5.5.0",
    "hap2_BUSCO_c": 98.2,
    "hap2_BUSCO_s": 93.4,
    "hap2_BUSCO_d": 4.9,
    "hap2_BUSCO_lineage": "eudicots_odb10",
    "hap2_btk_busco_version": "5.5.0",
}


class BatchWorkflowTests(unittest.TestCase):
    def validate_author_source(self, frontmatter: str) -> None:
        with tempfile.TemporaryDirectory() as directory:
            markdown = Path(directory) / "example.md"
            markdown.write_text(
                f"---\n{frontmatter.strip()}\n---\n\nExample body.\n",
                encoding="utf-8",
            )
            batch.validate_personal_author_emails(markdown, "example-note")

    def test_all_personal_authors_have_valid_emails(self) -> None:
        self.validate_author_source(
            """
author:
  - given-names: First
    surname: Author
    email: first.author@example.org
  - given-names: Second
    surname: Author
    email: second+notes@example.ac.uk
last-author:
  - given-names: Final
    surname: Author
    email: final.author@example.com
"""
        )

    def test_personal_author_missing_email_field_is_rejected(self) -> None:
        with self.assertRaisesRegex(
            batch.WorkflowError, r'example-note:.*author #1 "Missing Email".*missing'
        ):
            self.validate_author_source(
                """
author:
  - given-names: Missing
    surname: Email
"""
            )

    def test_personal_author_null_email_is_rejected(self) -> None:
        with self.assertRaisesRegex(
            batch.WorkflowError, r'author #1 "Null Email".*missing'
        ):
            self.validate_author_source(
                """
author:
  - given-names: 'Null'
    surname: Email
    email: null
"""
            )

    def test_personal_author_empty_quoted_email_is_rejected(self) -> None:
        with self.assertRaisesRegex(
            batch.WorkflowError, r'author #1 "Empty Email".*missing'
        ):
            self.validate_author_source(
                """
author:
  - given-names: Empty
    surname: Email
    email: ''
"""
            )

    def test_personal_author_whitespace_only_email_is_rejected(self) -> None:
        with self.assertRaisesRegex(
            batch.WorkflowError, r'author #1 "Whitespace Email".*missing'
        ):
            self.validate_author_source(
                """
author:
  - given-names: Whitespace
    surname: Email
    email: '   '
"""
            )

    def test_personal_author_malformed_email_is_rejected(self) -> None:
        with self.assertRaisesRegex(
            batch.WorkflowError,
            r'author #1 "Malformed Email".*plausible local@domain',
        ):
            self.validate_author_source(
                """
author:
  - given-names: Malformed
    surname: Email
    email: not-an-email
"""
            )

    def test_personal_author_email_containing_whitespace_is_rejected(self) -> None:
        with self.assertRaisesRegex(
            batch.WorkflowError, r'author #1 "Spaced Email".*containing whitespace'
        ):
            self.validate_author_source(
                """
author:
  - given-names: Spaced
    surname: Email
    email: spaced @example.org
"""
            )

    def test_personal_author_email_containing_a_line_break_is_rejected(self) -> None:
        with self.assertRaisesRegex(
            batch.WorkflowError, r'author #1 "Broken Email".*containing whitespace'
        ):
            self.validate_author_source(
                """
author:
  - given-names: Broken
    surname: Email
    email: "first@example.org\\nsecond@example.org"
"""
            )

    def test_one_missing_email_among_several_authors_is_identified(self) -> None:
        with self.assertRaisesRegex(
            batch.WorkflowError, r'author #2 "Second Author".*missing'
        ):
            self.validate_author_source(
                """
author:
  - given-names: First
    surname: Author
    email: first@example.org
  - given-names: Second
    surname: Author
  - given-names: Third
    surname: Author
    email: third@example.org
"""
            )

    def test_last_author_without_an_email_is_rejected(self) -> None:
        with self.assertRaisesRegex(
            batch.WorkflowError, r'last-author #1 "Final Author".*missing'
        ):
            self.validate_author_source(
                """
author:
  - given-names: First
    surname: Author
    email: first@example.org
last-author:
  - given-names: Final
    surname: Author
"""
            )

    def test_collective_authors_remain_valid_without_emails(self) -> None:
        self.validate_author_source(
            """
collab:
  - name: Example Genome Collective
  - name: Another Collective
"""
        )

    def test_prepare_note_checks_author_emails_before_jats_or_packaging(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            note_dir = root / "Acompsia_subpunctella"
            note_dir.mkdir()
            (note_dir / "PRJEB96678_context.json").write_text(
                json.dumps(ACOMPSIA_CONTEXT), encoding="utf-8"
            )
            (note_dir / "ilAcoSubp1.md").write_text(
                """---
author:
  - given-names: Missing
    surname: Email
---
""",
                encoding="utf-8",
            )
            output = root / "_wor_output"
            with patch.object(batch, "run_command") as run_command:
                with self.assertRaisesRegex(
                    batch.WorkflowError,
                    r'Acompsia_subpunctella \(ilAcoSubp1\):.*"Missing Email"',
                ):
                    batch.prepare_note(
                        note_dir,
                        output,
                        {},
                        check_public=False,
                        gateway_area="Project Psyche",
                    )
            run_command.assert_not_called()
            self.assertFalse((output / "ilAcoSubp1").exists())

    def test_api_password_uses_environment_when_set(self) -> None:
        with patch.dict(batch.os.environ, {"TEST_WOR_PASSWORD": "from-env"}):
            with patch.object(batch.getpass, "getpass") as prompt:
                self.assertEqual(
                    batch.obtain_api_password("TEST_WOR_PASSWORD"),
                    "from-env",
                )
                prompt.assert_not_called()

    def test_api_password_prompts_securely_in_a_terminal(self) -> None:
        with patch.dict(batch.os.environ, {}, clear=True):
            with patch.object(batch.sys.stdin, "isatty", return_value=True):
                with patch.object(
                    batch.getpass,
                    "getpass",
                    side_effect=["typed-password", "typed-password"],
                ) as prompt:
                    self.assertEqual(
                        batch.obtain_api_password("TEST_WOR_PASSWORD"),
                        "typed-password",
                    )
                    self.assertEqual(
                        [call.args[0] for call in prompt.call_args_list],
                        [
                            "WOR API password (input hidden): ",
                            "Enter the same password again: ",
                        ],
                    )

    def test_api_password_reprompts_when_entries_do_not_match(self) -> None:
        with patch.dict(batch.os.environ, {}, clear=True):
            with patch.object(batch.sys.stdin, "isatty", return_value=True):
                with patch.object(
                    batch.getpass,
                    "getpass",
                    side_effect=["first", "second", "correct", "correct"],
                ) as prompt:
                    self.assertEqual(
                        batch.obtain_api_password("TEST_WOR_PASSWORD"),
                        "correct",
                    )
                    self.assertEqual(prompt.call_count, 4)

    def test_api_password_fails_without_a_terminal(self) -> None:
        with patch.dict(batch.os.environ, {}, clear=True):
            with patch.object(batch.sys.stdin, "isatty", return_value=False):
                with self.assertRaisesRegex(batch.WorkflowError, "Terminal"):
                    batch.obtain_api_password("TEST_WOR_PASSWORD")

    def test_batch_settings_require_an_explicit_gateway_area(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaisesRegex(batch.WorkflowError, "wor-batch.toml"):
                batch.load_batch_settings(root)
            (root / "wor-batch.toml").write_text(
                '[submission]\ngateway_area = "Project Psyche"\n',
                encoding="utf-8",
            )
            self.assertEqual(
                batch.load_batch_settings(root)["gateway_area"],
                "Project Psyche",
            )

    def test_batch_settings_reject_an_xml_comment_breakout(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "wor-batch.toml").write_text(
                '[submission]\ngateway_area = "Bad -- project"\n',
                encoding="utf-8",
            )
            with self.assertRaisesRegex(batch.WorkflowError, "not safe"):
                batch.load_batch_settings(root)

    def test_context_builds_expected_record(self) -> None:
        record = batch.build_record(ACOMPSIA_CONTEXT, {})
        self.assertEqual(record.species, "Acompsia subpunctella")
        self.assertEqual(record.run_accessions, ["ERR15499529", "ERR15500488"])
        self.assertEqual(
            record.assembly_accessions,
            ["GCA_976986875.1", "GCA_976986855.1"],
        )
        self.assertEqual(record.ebp_subject, "Haplotype 1")
        self.assertEqual(record.kmer_subject, "The combined haplotype assemblies")
        self.assertEqual(record.kmer_completeness, 99.6)
        self.assertTrue(batch.ebp_passes(record.ebp_metric, record.ebp_standard))
        result = batch.evaluate_reported_metrics(record)
        self.assertTrue(result["kmer_passed"])
        self.assertTrue(result["busco_passed"])

    def test_platform_specific_run_accessions_are_aggregated(self) -> None:
        context = dict(ACOMPSIA_CONTEXT)
        context.pop("sequencing_assembly_run_accessions")
        context["pacbio_run_accessions"] = "ERR13726003"
        context["hic_run_accessions"] = "ERR13731946"
        context["rna_run_accessions"] = ""
        record = batch.build_record(context, {})
        self.assertEqual(
            record.run_accessions,
            ["ERR13726003", "ERR13731946"],
        )

    def test_rendered_benchmark_matches_agreed_acompsia_wording(self) -> None:
        record = batch.build_record(ACOMPSIA_CONTEXT, {})
        rendered = batch.render_benchmarking(record)
        ET.fromstring(rendered)
        self.assertIn(
            "Automated Benchmarking has been used to determine whether the reported assembly passes four defined checks established by the Earth BioGenome Project",
            rendered,
        )
        self.assertIn(
            "Haplotype 1, which is proposed as the reference assembly for this species, has 99.5% complete BUSCOs (99.0% single-copy and 0.5% duplicated).",
            rendered,
        )
        self.assertIn(
            "It meets the target of greater than 90% complete and single-copy BUSCOs.",
            rendered,
        )
        self.assertIn(
            "BUSCO software version: 5.7.1; lineage dataset: lepidoptera_odb10.",
            rendered,
        )
        self.assertNotIn("haplotype 2 has", rendered)
        self.assertNotIn("less than 5% duplicated", rendered)
        self.assertIn(
            "Haplotype 1 is reported as 7.C.Q69",
            rendered,
        )
        self.assertIn(
            "The combined haplotype assemblies have 99.6% <italic>k</italic>-mer completeness",
            rendered,
        )
        self.assertIn(
            "This Automated Benchmarking peer-review report was generated automatically and relies on analyses performed by the Tree of Life programme, which also produced the Genome Note under review.",
            rendered,
        )
        self.assertNotIn("Zenodo", rendered)
        self.assertNotIn("10.5281", rendered)

    def test_single_copy_busco_at_threshold_is_blocked(self) -> None:
        context = dict(ACOMPSIA_CONTEXT)
        context["hap1_BUSCO_c"] = 90.5
        context["hap1_BUSCO_s"] = 90.0
        context["hap1_BUSCO_d"] = 0.5
        record = batch.build_record(context, {})
        with self.assertRaisesRegex(batch.WorkflowError, "passing Genome Notes only"):
            batch.evaluate_reported_metrics(record)

    def test_combined_kmer_completeness_controls_multiple_haplotypes(self) -> None:
        context = dict(ACOMPSIA_CONTEXT)
        context.update(
            combined_kmer_completeness="90.1",
            hap1_kmer_completeness="70.0",
            hap2_kmer_completeness="80.0",
        )
        record = batch.build_record(context, {})
        self.assertEqual(record.kmer_completeness, 90.1)
        self.assertTrue(batch.evaluate_reported_metrics(record)["kmer_passed"])

    def test_kmer_completeness_at_threshold_is_blocked_for_both_routes(self) -> None:
        for source in (ACOMPSIA_CONTEXT, ROSA_AGRESTIS_CONTEXT):
            with self.subTest(species=source["species"]):
                context = dict(source, combined_kmer_completeness="90.0")
                record = batch.build_record(context, {})
                with self.assertRaisesRegex(
                    batch.WorkflowError, "k-mer completeness 90% does not exceed 90%"
                ):
                    batch.evaluate_reported_metrics(record)

    def test_multiple_haplotypes_require_combined_kmer_completeness(self) -> None:
        context = dict(ACOMPSIA_CONTEXT)
        context.pop("combined_kmer_completeness")
        with self.assertRaisesRegex(
            batch.WorkflowError, "combined k-mer completeness"
        ):
            batch.build_record(context, {})

    def test_kmer_override_keeps_combined_subject_for_multiple_haplotypes(self) -> None:
        context = dict(ACOMPSIA_CONTEXT)
        context.pop("combined_kmer_completeness")
        record = batch.build_record(context, {"kmer_completeness": 96.5})
        self.assertEqual(record.kmer_subject, "The combined haplotype assemblies")
        self.assertEqual(record.kmer_completeness, 96.5)

    def test_complete_busco_does_not_rescue_low_single_copy_busco(self) -> None:
        context = dict(ACOMPSIA_CONTEXT)
        context["hap1_BUSCO_c"] = 96.0
        context["hap1_BUSCO_s"] = 84.0
        context["hap1_BUSCO_d"] = 12.0
        record = batch.build_record(context, {})
        self.assertEqual(record.busco_basis, "single_copy")
        with self.assertRaisesRegex(batch.WorkflowError, "passing Genome Notes only"):
            batch.evaluate_reported_metrics(record)

    def test_plantae_uses_complete_busco_for_benchmarking(self) -> None:
        record = batch.build_record(ROSA_AGRESTIS_CONTEXT, {})
        result = batch.evaluate_reported_metrics(record)
        rendered = batch.render_benchmarking(record)

        self.assertEqual(record.busco_basis, "complete")
        self.assertTrue(result["busco_passed"])
        self.assertIn(
            "98.9% complete BUSCOs (1.2% single-copy and 97.7% duplicated)",
            rendered,
        )
        self.assertIn(
            "It meets the plant-specific target of greater than 90% complete BUSCOs.",
            rendered,
        )
        self.assertIn(
            "BUSCO software version: 5.5.0; lineage dataset: eudicots_odb10.",
            rendered,
        )
        self.assertNotIn(
            "greater than 90% complete and single-copy BUSCOs", rendered
        )

    def test_plantae_complete_busco_at_threshold_is_blocked(self) -> None:
        context = dict(ROSA_AGRESTIS_CONTEXT)
        context["hap1_BUSCO_c"] = 90.0
        context["hap1_BUSCO_s"] = 1.0
        context["hap1_BUSCO_d"] = 89.0
        record = batch.build_record(context, {})
        with self.assertRaisesRegex(batch.WorkflowError, "passing Genome Notes only"):
            batch.evaluate_reported_metrics(record)

    def test_bryophytes_use_complete_busco_for_benchmarking(self) -> None:
        cases = (
            ("Bryophyta", "Thuidium delicatulum", "viridiplantae_odb12"),
            ("Marchantiophyta", "Riccia beyrichiana", "viridiplantae_odb12"),
            ("Anthocerotophyta", "Anthoceros agrestis", "embryophyta_odb12"),
        )
        for phylum, species, dataset in cases:
            with self.subTest(phylum=phylum):
                context = dict(
                    ROSA_AGRESTIS_CONTEXT,
                    species=species,
                    phylum="Streptophyta",
                    lineage=f"Eukaryota; Viridiplantae; Embryophyta; {phylum}; {species}",
                    hap1_BUSCO_c=97.2,
                    hap1_BUSCO_s=87.8,
                    hap1_BUSCO_d=9.4,
                    hap1_BUSCO_lineage=dataset,
                    hap1_busco_version="6.1.0",
                )
                record = batch.build_record(context, {})
                result = batch.evaluate_reported_metrics(record)
                self.assertEqual(record.busco_basis, "complete")
                self.assertTrue(result["busco_passed"])
                self.assertEqual(result["busco"][0]["lineage"], dataset)
                rendered = batch.render_benchmarking(record)
                self.assertIn(
                    f"BUSCO software version: 6.1.0; lineage dataset: {dataset}.", rendered
                )
                self.assertIn(
                    "It meets the plant-specific target of greater than 90% complete BUSCOs.",
                    rendered,
                )

                context.update(hap1_BUSCO_c=90.0, hap1_BUSCO_s=80.0, hap1_BUSCO_d=10.0)
                record = batch.build_record(context, {})
                result = batch.evaluate_reported_metrics(record, raise_on_failure=False)
                self.assertFalse(result["busco_passed"])

    def test_mosses_and_liverworts_require_viridiplantae_for_reference(self) -> None:
        for phylum in ("Bryophyta", "Marchantiophyta"):
            for lineage in (None, "embryophyta_odb12"):
                with self.subTest(phylum=phylum, lineage=lineage):
                    context = dict(
                        ROSA_AGRESTIS_CONTEXT,
                        lineage=f"Eukaryota; Viridiplantae; Streptophyta; Embryophyta; {phylum}",
                        hap1_BUSCO_lineage=lineage,
                        hap2_BUSCO_lineage="viridiplantae_odb12",
                    )
                    with self.assertRaisesRegex(
                        batch.WorkflowError, "requires viridiplantae_odb12"
                    ):
                        batch.build_record(context, {})

    def test_bryophyte_division_field_resolves_incomplete_lineage(self) -> None:
        context = dict(
            ROSA_AGRESTIS_CONTEXT,
            lineage="Eukaryota; Viridiplantae; Embryophyta",
            bryophyte_division="Bryophyta",
            hap1_BUSCO_lineage="viridiplantae_odb12",
        )
        self.assertEqual(batch.build_record(context, {}).busco_basis, "complete")

        context["hap1_BUSCO_lineage"] = "embryophyta_odb12"
        with self.assertRaisesRegex(batch.WorkflowError, "requires viridiplantae_odb12"):
            batch.build_record(context, {})

        override = {
            "busco": [{
                "label": "Haplotype 1",
                "single_copy": 91.6,
                "duplicated": 5.6,
                "lineage": "viridiplantae_odb12",
                "version": "6.1.0",
            }],
        }
        record = batch.build_record(context, override)
        self.assertTrue(batch.evaluate_reported_metrics(record)["busco_passed"])

    def test_legacy_plantae_context_retains_complete_busco_basis(self) -> None:
        context = dict(
            ROSA_AGRESTIS_CONTEXT,
            lineage="Eukaryota; Viridiplantae; Streptophyta; Rosa; Rosa agrestis",
        )
        self.assertEqual(batch.build_record(context, {}).busco_basis, "complete")
        self.assertEqual(
            batch.build_record(context, {"busco_basis": "single_copy"}).busco_basis,
            "single_copy",
        )

    def test_plantae_detection_uses_required_kingdom_taxid(self) -> None:
        self.assertTrue(batch.context_is_plantae({"kingdom_taxid": 33090}))
        self.assertTrue(batch.context_is_plantae({"kingdom_taxid": "33090"}))
        self.assertFalse(batch.context_is_plantae({"kingdom_taxid": 33208}))
        for context in ({}, {"kingdom_taxid": None}, {"kingdom_taxid": "Plantae"}):
            with self.subTest(context=context):
                with self.assertRaisesRegex(
                    batch.WorkflowError, "numeric kingdom_taxid"
                ):
                    batch.context_is_plantae(context)

    def test_high_duplication_does_not_fail_when_single_copy_busco_passes(self) -> None:
        context = dict(ACOMPSIA_CONTEXT)
        context["hap1_BUSCO_c"] = 99.0
        context["hap1_BUSCO_s"] = 91.0
        context["hap1_BUSCO_d"] = 8.0
        record = batch.build_record(context, {})
        self.assertTrue(batch.evaluate_reported_metrics(record)["busco_passed"])

    def test_non_reference_haplotype_does_not_control_busco_result(self) -> None:
        context = dict(ACOMPSIA_CONTEXT)
        context["hap2_BUSCO_c"] = 82.8
        context["hap2_BUSCO_s"] = 82.4
        context["hap2_BUSCO_d"] = 0.4
        record = batch.build_record(context, {})
        self.assertEqual([metric.label for metric in record.busco], ["Haplotype 1"])
        self.assertTrue(batch.evaluate_reported_metrics(record)["busco_passed"])

    def test_haplotype_2_can_be_the_proposed_reference_assembly(self) -> None:
        context = dict(ACOMPSIA_CONTEXT)
        context["assembly_name"] = context["hap2_assembly_name"]
        record = batch.build_record(context, {})
        self.assertEqual([metric.label for metric in record.busco], ["Haplotype 2"])
        self.assertEqual(record.busco[0].single_copy, 98.9)
        self.assertIn(
            "Haplotype 2, which is proposed as the reference assembly for this species",
            batch.render_benchmarking(record),
        )

    def test_ambiguous_reference_haplotype_is_blocked(self) -> None:
        context = dict(ACOMPSIA_CONTEXT)
        context["assembly_name"] = "unmatched assembly"
        with self.assertRaisesRegex(
            batch.WorkflowError, "exactly one proposed reference assembly"
        ):
            batch.build_record(context, {})

    def test_complete_busco_is_derived_for_older_contexts(self) -> None:
        context = dict(ACOMPSIA_CONTEXT)
        context["hap1_BUSCO_c"] = None
        context.pop("hap2_BUSCO_c")
        record = batch.build_record(context, {})
        self.assertEqual([metric.complete for metric in record.busco], [99.5])

    def test_generated_context_can_be_overridden(self) -> None:
        record = batch.build_record(
            ACOMPSIA_CONTEXT,
            {
                "ebp_metric": "8.C.Q70",
                "busco": [
                    {
                        "label": "The primary assembly",
                        "complete": 98,
                        "single_copy": 97,
                        "duplicated": 1,
                        "lineage": "metazoa_odb10",
                        "version": "5.8.3",
                    }
                ],
            },
        )
        self.assertEqual(record.ebp_metric, "8.C.Q70")
        self.assertEqual(len(record.busco), 1)
        rendered = batch.render_benchmarking(record)
        self.assertIn("version: 5.8.3; lineage dataset: metazoa_odb10.", rendered)
        self.assertNotIn("lepidoptera_odb10", rendered)

    def test_unphased_record_calls_ebp_subject_the_primary_assembly(self) -> None:
        context = {
            "species": "Example species",
            "tolid": "xxExaSpec1",
            "bioproject": "PRJEB1",
            "assemblies_type": "prim_alt",
            "sequencing_assembly_run_accessions": "ERR1",
            "prim_accession": "GCA_000000001.1",
            "alt_accession": "GCA_000000002.1",
            "kingdom_taxid": 33208,
            "ebp_metric": "6.C.Q40",
            "ebp_reference_standard": "6.C.Q40",
            "combined_kmer_completeness": 97.5,
            "BUSCO_c": 96.0,
            "BUSCO_s": 95.0,
            "BUSCO_d": 1.0,
            "BUSCO_lineage": "metazoa_odb10",
            "btk_busco_version": "5.7.1",
        }
        record = batch.build_record(context, {})
        rendered = batch.render_benchmarking(record)
        self.assertEqual(record.ebp_subject, "The primary assembly")
        self.assertIn("The primary assembly is reported as 6.C.Q40", rendered)
        self.assertIn(
            "The combined haplotype assemblies have 97.5% <italic>k</italic>-mer completeness",
            rendered,
        )
        self.assertIn("version: 5.7.1; lineage dataset: metazoa_odb10.", rendered)

    def test_reference_haplotype_metadata_is_read_directly(self) -> None:
        context = dict(ACOMPSIA_CONTEXT)
        context.update(
            assembly_name=context["hap2_assembly_name"],
            hap2_BUSCO_lineage="insecta_odb10",
            hap2_btk_busco_version="5.8.3",
        )
        record = batch.build_record(context, {})
        rendered = batch.render_benchmarking(record)
        self.assertIn("Haplotype 2, which is proposed as the reference assembly", rendered)
        self.assertIn("version: 5.8.3; lineage dataset: insecta_odb10.", rendered)
        self.assertNotIn("lepidoptera_odb10", rendered)
        evidence = batch.asdict(record)["busco"][0]
        self.assertEqual(evidence["lineage"], "insecta_odb10")
        self.assertEqual(evidence["version"], "5.8.3")
        checked = batch.evaluate_reported_metrics(record)["busco"][0]
        self.assertEqual(checked["lineage"], "insecta_odb10")
        self.assertEqual(checked["version"], "5.8.3")

    def test_missing_reference_metadata_is_reported_without_a_new_gate(self) -> None:
        context = dict(ACOMPSIA_CONTEXT)
        context.update(
            assembly_name=context["hap2_assembly_name"],
            hap2_BUSCO_lineage=None,
            hap2_btk_busco_version="N/A",
        )
        record = batch.build_record(context, {})
        self.assertTrue(batch.evaluate_reported_metrics(record)["busco_passed"])
        rendered = batch.render_benchmarking(record)
        self.assertIn("version: not reported; lineage dataset: not reported.", rendered)
        self.assertNotIn("lepidoptera_odb10", rendered)

    def test_overridden_scores_do_not_inherit_unrelated_metadata(self) -> None:
        record = batch.build_record(ACOMPSIA_CONTEXT, {"busco": [{
            "label": "The reference assembly", "single_copy": 95, "duplicated": 1,
        }]})
        self.assertIn(
            "version: not reported; lineage dataset: not reported.",
            batch.render_benchmarking(record),
        )

    def test_busco_metadata_is_xml_escaped(self) -> None:
        context = dict(ACOMPSIA_CONTEXT)
        context.update(hap1_BUSCO_lineage="custom<&>_odb10", hap1_btk_busco_version="5.7.1 & patch")
        rendered = batch.render_benchmarking(batch.build_record(context, {}))
        self.assertIn("custom&lt;&amp;&gt;_odb10", rendered)
        text = " ".join(ET.fromstring(rendered).itertext())
        self.assertIn("version: 5.7.1 & patch; lineage dataset: custom<&>_odb10.", text)

    def test_plant_complete_busco_below_95_still_passes(self) -> None:
        context = dict(ROSA_AGRESTIS_CONTEXT)
        context.update(hap1_BUSCO_c=94.5, hap1_BUSCO_s=87.0, hap1_BUSCO_d=7.5)
        record = batch.build_record(context, {})
        self.assertTrue(batch.evaluate_reported_metrics(record)["busco_passed"])
        self.assertIn("greater than 90% complete BUSCOs", batch.render_benchmarking(record))

    def test_report_metadata_passes_the_current_jats_profile(self) -> None:
        validator = load_module("metadata_profile_validator", REPO_ROOT / "validators" / "wellcome_jats.py")
        profile = json.loads(batch.PROFILE_PATH.read_text())
        fixture = (REPO_ROOT / "tests" / "fixtures" / "wellcome-genome-notes" / "minimal-valid.xml").read_text()
        start = fixture.index("<body>", fixture.index("<sub-article"))
        end = fixture.index("</body>", start) + len("</body>")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "article.xml"
            for context in (ACOMPSIA_CONTEXT, ROSA_AGRESTIS_CONTEXT):
                with self.subTest(species=context["species"]):
                    fragment = batch.render_benchmarking(batch.build_record(context, {}))
                    body = ET.tostring(ET.fromstring(fragment).find("body"), encoding="unicode")
                    path.write_text(fixture[:start] + body + fixture[end:])
                    findings = validator.check_xml_rules(path, profile)[2]
                    self.assertEqual([f for f in findings if f.severity == "ERROR"], [])

    def test_numeric_scaffold_metric_does_not_meet_chromosome_standard(self) -> None:
        self.assertFalse(batch.ebp_passes("6.7.Q55", "6.C.Q40"))

    def test_injector_replaces_only_benchmark_markers(self) -> None:
        article = (
            "<article><front/><sub-article><front-stub><author-notes><fn>"
            "<p><!-- GN_AUTOMATED_BENCHMARKING_CONFLICT --></p></fn>"
            "</author-notes></front-stub><body>"
            "<!-- GN_AUTOMATED_BENCHMARKING_BODY -->"
            "</body></sub-article></article>"
        )
        fragment = batch.render_benchmarking(
            batch.build_record(ACOMPSIA_CONTEXT, {})
        )
        result = injector.inject(article, fragment)
        ET.fromstring(result)
        self.assertNotIn("GN_AUTOMATED_BENCHMARKING", result)
        self.assertIn("all four checks passed", result)
        self.assertIn(
            "This Automated Benchmarking peer-review report was generated automatically",
            result,
        )

    def test_flat_zip_is_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            xml = root / "article.xml"
            gif = root / "figure.gif"
            tiff = root / "figure.tif"
            first = root / "first.zip"
            second = root / "second.zip"
            xml.write_text("<article/>", encoding="utf-8")
            gif.write_bytes(b"GIF89a")
            tiff.write_bytes(b"II*\x00")
            graphics = [(gif.name, gif), (tiff.name, tiff)]
            batch.build_flat_zip(xml, graphics, first)
            batch.build_flat_zip(xml, graphics, second)
            self.assertEqual(batch.sha256_file(first), batch.sha256_file(second))
            with zipfile.ZipFile(first) as archive:
                self.assertEqual(
                    archive.namelist(),
                    ["article.xml", "figure.gif", "figure.tif"],
                )

    def test_collect_graphics_includes_matching_gif_and_tiff(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            xml = root / "article.xml"
            xml.write_text(
                '<article xmlns:xlink="http://www.w3.org/1999/xlink">'
                '<fig><graphic xlink:href="figure.gif"/></fig></article>',
                encoding="utf-8",
            )
            (root / "figure.gif").write_bytes(b"GIF89a")
            (root / "figure.tif").write_bytes(b"II*\x00")
            self.assertEqual(
                [name for name, _ in batch.collect_graphics(xml, root)],
                ["figure.gif", "figure.tif"],
            )

    def test_collect_graphics_blocks_a_missing_tiff(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            xml = root / "article.xml"
            xml.write_text(
                '<article xmlns:xlink="http://www.w3.org/1999/xlink">'
                '<fig><graphic xlink:href="figure.gif"/></fig></article>',
                encoding="utf-8",
            )
            (root / "figure.gif").write_bytes(b"GIF89a")
            with self.assertRaisesRegex(batch.WorkflowError, "Matching TIFF is missing"):
                batch.collect_graphics(xml, root)

    def test_batch_discovery_is_one_level_and_context_driven(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            valid = root / "one"
            ignored = root / "two"
            valid.mkdir()
            ignored.mkdir()
            (valid / "PRJEB1_context.json").write_text(
                json.dumps({"tolid": "xxOneSpec1"}), encoding="utf-8"
            )
            self.assertEqual(batch.discover_note_dirs(root), [valid])

    def test_transport_error_still_creates_an_auditable_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            xml = root / "xxExaSpec1.xml"
            package = root / "xxExaSpec1.zip"
            xml.write_text(
                (REPO_ROOT / "tests/fixtures/wellcome-genome-notes/minimal-valid.xml")
                .read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            with zipfile.ZipFile(package, "w") as archive:
                archive.write(xml, xml.name)
                archive.writestr("figure1.gif", b"GIF89a")
                archive.writestr("figure1.tif", b"II*\x00")
            record = batch.build_record(ACOMPSIA_CONTEXT, {})
            prepared = batch.PreparedNote(
                source_dir=root,
                markdown=root / "note.md",
                context_json=root / "context.json",
                record=record,
                gateway_area="Project Psyche",
                output_dir=root,
                benchmark_xml=root / "benchmark.xml",
                benchmark_json=root / "benchmark.json",
                article_xml=xml,
                package_zip=package,
                preflight_json=root / "preflight.json",
                dtd_json=root / "dtd.json",
                profile_report={
                    "profile_id": "profile",
                    "profile_version": "1.4.0",
                    "profile_sha256": "abc",
                },
            )
            config = {
                "api": {
                    "endpoint": "https://example.invalid/api",
                    "username": "tol-genome-note@sanger.ac.uk",
                    "timeout_seconds": 1,
                }
            }
            original = batch.post_file
            batch.post_file = lambda *args, **kwargs: (_ for _ in ()).throw(
                batch.WorkflowError("response lost")
            )
            try:
                receipt, receipt_path = batch.submit_note(
                    prepared, "test-batch", config, "secret"
                )
            finally:
                batch.post_file = original
            self.assertEqual(receipt["outcome"], "unknown_transport_error")
            self.assertTrue(receipt_path.is_file())
            self.assertFalse(receipt["authorization_header_retained"])
            self.assertNotIn("secret", receipt_path.read_text(encoding="utf-8"))

    def test_tracker_row_contains_api_ids_and_no_credentials(self) -> None:
        class FakeWorksheet:
            def __init__(self):
                self.appended = []

            def col_values(self, column):
                return ["attempt_id"]

            def append_row(self, row, value_input_option):
                self.appended.append(row)

        tracker = batch.Tracker.__new__(batch.Tracker)
        tracker.headers = batch.TRACKER_HEADERS
        tracker.worksheet = FakeWorksheet()
        receipt = {
            "attempt_id": "attempt-1",
            "submitted_at_utc": "2026-08-31T12:00:00+00:00",
            "batch": "batch",
            "gateway_area": "Project Psyche",
            "tolid": "ilAcoSubp1",
            "species": "Acompsia subpunctella",
            "bioproject": "PRJEB96678",
            "assembly_accessions": ["GCA_976986875.1", "GCA_976986855.1"],
            "endpoint": "https://wellcomeopenresearch.org/api/article-import",
            "http_status": 200,
            "outcome": "accepted",
            "article_id": 18438,
            "version_id": 20399,
            "package_sha256": "package-hash",
            "xml_sha256": "xml-hash",
            "profile_id": "wellcome-open-research.genome-notes",
            "profile_version": "1.4.0",
            "profile_sha256": "profile-hash",
            "response": {"article": 18438, "versionId": 20399},
        }
        tracker.write(receipt, Path("/tmp/receipt.json"))
        row = dict(zip(batch.TRACKER_HEADERS, tracker.worksheet.appended[0]))
        self.assertEqual(row["article_id"], 18438)
        self.assertEqual(row["version_id"], 20399)
        self.assertEqual(row["gateway_area"], "Project Psyche")
        self.assertNotIn("Authorization", row["response_json"])


if __name__ == "__main__":
    unittest.main()
