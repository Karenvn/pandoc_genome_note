"""Regression tests for evidence-based selection of the ULI benchmark."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET

from tests.test_batch_workflow import ACOMPSIA_CONTEXT, batch


def uli_context(**changes):
    context = dict(
        ACOMPSIA_CONTEXT,
        ebp_metric="5.C.Q64",
        ebp_reference_standard="5.C.Q40",
        ebp_reference_standard_reason="uli",
        pacbio_protocols=["PacBio - HiFi (ULI)"],
        extraction_container_yield_ng="42.50",
        extraction_uid="extraction-1",
        extraction_name="DNAExt_example",
        extraction_type="dna",
        pacbio_portal_extraction_uid="extraction-1",
        pacbio_portal_extraction_name="DNAExt_example",
    )
    context.update(changes)
    return context


class UliBenchmarkPolicyTests(unittest.TestCase):
    def assert_blocked(self, context, message, overrides=None):
        record = batch.build_record(context, overrides or {})
        self.assertEqual(record.ebp_standard, "6.C.Q40")
        with self.assertRaisesRegex(batch.WorkflowError, message):
            batch.evaluate_reported_metrics(record)
        with self.assertRaises(batch.WorkflowError):
            batch.render_benchmarking(record)
        return record

    def test_normal_pass_needs_no_yield_and_ignores_saved_lower_standards(self):
        context = dict(ACOMPSIA_CONTEXT, ebp_reference_standard="5.C.Q40")
        record = batch.build_record(context, {"ebp_standard": "5.C.Q40"})
        self.assertEqual(record.ebp_standard, "6.C.Q40")
        self.assertTrue(batch.evaluate_reported_metrics(record)["ebp_passed"])
        self.assertEqual(record.ebp_policy.dna_yield_evidence, [])
        self.assertIn("benchmarking.ebp_standard", record.ebp_policy.ignored_standard_values)

    def test_documented_uli_and_linked_yield_apply_exception(self):
        record = batch.build_record(uli_context(), {})
        result = batch.evaluate_reported_metrics(record)
        self.assertEqual(record.ebp_standard, "5.C.Q40")
        policy = result["ebp_policy"]
        self.assertEqual(policy["default_standard"], "6.C.Q40")
        self.assertEqual(policy["dna_yield_evidence"][0]["yield_ng"], 42.5)
        self.assertEqual(policy["dna_yield_evidence"][0]["extraction_uid"], "extraction-1")
        rendered = batch.render_benchmarking(record)
        ET.fromstring(rendered)
        self.assertIn("linked DNA extraction yield is 42.5 ng, below 100 ng", rendered)

    def test_only_positive_yields_strictly_below_100_qualify(self):
        for value in (0.1, "10", 99, "99.999"):
            with self.subTest(value=value):
                record = batch.build_record(uli_context(extraction_container_yield_ng=value), {})
                self.assertTrue(batch.evaluate_reported_metrics(record)["ebp_passed"])
        for value in (100, "100.00", 100.01, "4,524.00"):
            with self.subTest(value=value):
                self.assert_blocked(uli_context(extraction_container_yield_ng=value), "not below 100 ng")

    def test_missing_yield_cannot_be_replaced_by_other_measurements_or_overrides(self):
        for missing in (None, "", "   "):
            with self.subTest(missing=missing):
                context = uli_context(
                    extraction_container_yield_ng=missing,
                    dna_yield_ng=20,
                    rna_yield=20,
                    pacbio_library_input_ng=20,
                    ebp_reference_standard_override="5.C.Q40",
                )
                self.assert_blocked(context, "DNA yield is required", {
                    "ebp_standard": "5.C.Q40", "extraction_container_yield_ng": 20,
                })

    def test_invalid_yields_block(self):
        for value in (0, -1, True, False, float("nan"), float("inf"),
                      "NaN", "unknown", "42 ng", "4,2", [], {}):
            with self.subTest(value=value):
                self.assert_blocked(uli_context(extraction_container_yield_ng=value), "yield")

    def test_uli_must_be_explicit_and_not_a_substring_or_saved_reason(self):
        for value in (None, [], ["PacBio - HiFi"], ["not ULI"], ["ULI uncertain"]):
            with self.subTest(value=value):
                self.assert_blocked(uli_context(pacbio_protocols=value), "ULI sequencing is not documented")

    def test_run_level_pipeline_can_establish_uli(self):
        context = uli_context(pacbio_protocols=[], seq_data={"PacBio": [{
            "mlwh_pipeline_id_lims": "PacBio_Ultra_Low_Input",
            "portal_extraction_uid": "extraction-1",
            "read_accession": "ERR15499529",
        }]})
        record = batch.build_record(context, {})
        self.assertTrue(batch.evaluate_reported_metrics(record)["ebp_passed"])
        self.assertIn("seq_data.PacBio", record.ebp_policy.uli_evidence[0]["source"])

    def test_missing_or_conflicting_extraction_links_block(self):
        for changes in (
            {"extraction_uid": "", "extraction_name": ""},
            {"pacbio_portal_extraction_uid": "", "pacbio_portal_extraction_name": ""},
            {"pacbio_portal_extraction_uid": "different"},
            {"seq_data": {"PacBio": [{"portal_extraction_uid": "different"}]}},
            {"seq_data": {"PacBio": [{}]}},
        ):
            with self.subTest(changes=changes):
                self.assert_blocked(uli_context(**changes), "(link|extraction)")

    def test_per_library_extraction_yield_can_be_used(self):
        context = uli_context(extraction_container_yield_ng=None)
        context["pacbio_library_workflows"] = [{
            "library_id": "library-1",
            "library_protocol": "PacBio - HiFi (ULI)",
            "extraction_uid": "extraction-1",
            "extraction_container_yield_ng": 42.5,
        }]
        record = batch.build_record(context, {})
        self.assertTrue(batch.evaluate_reported_metrics(record)["ebp_passed"])
        self.assertIn("pacbio_library_workflows[0]", record.ebp_policy.dna_yield_evidence[0]["source"])

    def test_name_only_yield_does_not_hide_conflicting_run_identifiers(self):
        context = uli_context(extraction_uid="", pacbio_portal_extraction_uid="", seq_data={
            "PacBio": [
                {"portal_extraction_uid": uid, "portal_extraction_name": "DNAExt_example"}
                for uid in ("one", "two")
            ],
        })
        self.assert_blocked(context, "conflicting PacBio extraction")

    def test_malformed_and_unreviewed_metadata_block_the_exception(self):
        for changes in (
            {"seq_data": ["not a mapping"]},
            {"seq_data": {"PacBio": ["not a run"]}},
            {"pacbio_library_workflows": ["not a workflow"]},
            {"pacbio_library_workflows": [{
                "extraction_uid": "extraction-1", "_review_warnings": ["link is uncertain"],
            }]},
        ):
            with self.subTest(changes=changes):
                self.assert_blocked(uli_context(**changes), "(malformed|unresolved)")

    def test_conflicting_yields_and_multiple_extractions_block(self):
        for uid, value in (("extraction-1", 21), ("extraction-2", 42.5)):
            with self.subTest(uid=uid, value=value):
                context = uli_context(pacbio_library_workflows=[{
                    "extraction_uid": uid,
                    "extraction_container_yield_ng": value,
                }])
                self.assert_blocked(context, "(Conflicting|conflicting)")

    def test_matching_duplicate_records_are_not_summed_as_extra_dna(self):
        context = uli_context(extraction_container_yield_ng=60, pacbio_library_workflows=[{
            "extraction_uid": "extraction-1", "extraction_container_yield_ng": 60,
        }])
        self.assertTrue(batch.evaluate_reported_metrics(batch.build_record(context, {}))["ebp_passed"])

    def test_rna_extraction_and_specimen_mismatch_block(self):
        self.assert_blocked(uli_context(extraction_type="rna"), "DNA extraction")
        self.assert_blocked(uli_context(pacbio_tolid="other-specimen"), "specimen identifiers")

    def test_exception_does_not_relax_other_checks_or_lower_contig_target(self):
        for metric in ("4.C.Q64", "5.5.Q64", "5.C.Q39"):
            with self.subTest(metric=metric):
                self.assert_blocked(uli_context(ebp_metric=metric), "does not meet")
        for changes, message in (
            ({"combined_kmer_completeness": 90}, "k-mer completeness"),
            ({"hap1_BUSCO_s": 90}, "BUSCO"),
        ):
            record = batch.build_record(uli_context(**changes), {})
            with self.assertRaisesRegex(batch.WorkflowError, message):
                batch.evaluate_reported_metrics(record)

    def test_hericium_saved_uli_standard_without_yield_is_blocked(self):
        context = uli_context(
            species="Hericium coralloides", tolid="gfHerCora1",
            ebp_metric="5.C.Q64", extraction_container_yield_ng=None,
            pacbio_protocols=["PacBio - HiFi", "PacBio - HiFi (ULI)"],
        )
        self.assert_blocked(context, "DNA yield is required")

    def test_failure_evidence_is_saved_before_network_or_package_generation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            note = root / "note"
            note.mkdir()
            (note / "PRJEB96678_context.json").write_text(json.dumps(
                uli_context(extraction_container_yield_ng=None)
            ))
            (note / "ilAcoSubp1.md").write_text(
                "---\ntitle: Test\nauthor:\n  - given-names: Test\n"
                "    surname: Author\n    email: test@example.org\n"
                "    corresp: 'yes'\n---\n"
            )
            with patch.object(batch, "validate_personal_author_emails"), \
                    patch.object(batch, "check_public_records") as public, \
                    patch.object(batch, "run_command") as command, \
                    patch.object(batch, "post_file") as post:
                with self.assertRaisesRegex(batch.WorkflowError, "DNA yield is required"):
                    batch.prepare_note(note, root / "output", {}, True, "Darwin Tree of Life")
                public.assert_not_called()
                command.assert_not_called()
                post.assert_not_called()
            out = root / "output" / "ilAcoSubp1"
            evidence = json.loads((out / "ilAcoSubp1.benchmarking.json").read_text())
            self.assertFalse(evidence["all_four_checks_passed"])
            self.assertFalse(evidence["reported_metric_checks"]["ebp_passed"])
            self.assertIn("DNA yield is required", evidence["record"]["ebp_policy"]["failure"])
            self.assertFalse((out / "ilAcoSubp1.benchmarking.xml").exists())
            self.assertFalse((out / "ilAcoSubp1.zip").exists())


if __name__ == "__main__":
    unittest.main()
