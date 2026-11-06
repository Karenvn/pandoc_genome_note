from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "gn_batch_busco_provenance", REPO_ROOT / "workflow" / "batch.py"
)
assert spec and spec.loader
batch = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = batch
spec.loader.exec_module(batch)


class BuscoProvenanceTests(unittest.TestCase):
    def test_primary_scores_keep_their_assessment_version(self):
        context = {
            "assemblies_type": "prim_alt", "BUSCO_c": 99.3,
            "BUSCO_s": 98.8, "BUSCO_d": 0.5,
            "BUSCO_lineage": "mollusca_odb12",
            "busco_version": "6.1.0", "btk_busco_version": "5.5.0",
        }
        metric = batch.context_busco(context)[0]
        self.assertEqual((metric.version, metric.lineage), ("6.1.0", "mollusca_odb12"))
        self.assertEqual((metric.complete, metric.single_copy, metric.duplicated), (99.3, 98.8, 0.5))

    def test_selected_haplotype_uses_its_own_assessment_version(self):
        context = {
            "assemblies_type": "hap_asm", "assembly_name": "example.hap2",
            "hap1_assembly_name": "example.hap1", "hap2_assembly_name": "example.hap2",
            "hap2_BUSCO_c": 99.2, "hap2_BUSCO_s": 98.8, "hap2_BUSCO_d": 0.4,
            "hap2_BUSCO_lineage": "lepidoptera_odb12", "hap2_busco_version": "6.1.0",
            "busco_version": "5.7.1", "hap1_busco_version": "5.8.3",
            "btk_busco_version": "6.0.0",
        }
        metric = batch.context_busco(context)[0]
        self.assertEqual((metric.label, metric.version), ("Haplotype 2", "6.1.0"))

    def test_legacy_contexts_keep_their_recorded_version(self):
        for prefix in ("", "hap1_"):
            with self.subTest(prefix=prefix):
                context = {f"{prefix}btk_busco_version": "5.7.1"}
                self.assertEqual(batch.context_busco_metadata(context, prefix)["version"], "5.7.1")

    def test_explicitly_unknown_assessment_does_not_borrow_older_version(self):
        for value in (None, "", "N/A", "unknown"):
            with self.subTest(value=value):
                context = {"busco_version": value, "btk_busco_version": "5.5.0"}
                self.assertEqual(batch.context_busco_metadata(context)["version"], "")


if __name__ == "__main__":
    unittest.main()
