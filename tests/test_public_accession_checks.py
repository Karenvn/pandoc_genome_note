from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit


PATH = Path(__file__).resolve().parents[1] / "workflow" / "batch.py"
spec = importlib.util.spec_from_file_location("gn_batch_public_checks", PATH)
assert spec and spec.loader
batch = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = batch
spec.loader.exec_module(batch)


def response(payload):
    result = MagicMock()
    result.__enter__.return_value = result
    result.status = 200
    result.read.return_value = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    return result


class PublicAccessionTests(unittest.TestCase):
    def test_study_and_run_use_the_exact_browser_xml_accession_first(self):
        for accession, tag in [("PRJEB79589", "STUDY"), ("ERR13649992", "RUN")]:
            with self.subTest(accession=accession):
                xml = response(f'<{tag}_SET><{tag} accession="{accession}"/></{tag}_SET>'.encode())
                with patch.object(batch, "urlopen", return_value=xml) as opener:
                    result = batch.check_public_accession(accession)
                self.assertTrue(result["public"])
                self.assertEqual(result["record_type"], f"{tag}_SET")
                opener.assert_called_once()
                self.assertEqual(
                    urlsplit(opener.call_args.args[0].full_url).path,
                    f"/ena/browser/api/xml/{accession}",
                )

    def test_study_and_run_fall_back_to_the_exact_portal_accession(self):
        wrong_xml = response(b'<STUDY_SET><STUDY accession="PRJEB795890"/></STUDY_SET>')
        for first_result in [
            TimeoutError("timed out"),
            HTTPError("https://example.invalid", 404, "Not Found", None, None),
            HTTPError("https://example.invalid", 503, "Service Unavailable", None, None),
            wrong_xml,
        ]:
            for accession, field, result_type in [
                ("PRJEB79589", "study_accession", "study"),
                ("ERR13649992", "run_accession", "read_run"),
            ]:
                with self.subTest(first_result=first_result, accession=accession):
                    with (
                        patch.object(batch, "urlopen", side_effect=[
                            first_result, response([{field: accession}]),
                        ]) as opener,
                        patch.object(batch.time, "sleep"),
                    ):
                        result = batch.check_public_accession(accession)
                    self.assertTrue(result["public"])
                    self.assertEqual(result["record_type"], f"ENA Portal/{result_type}")
                    browser_url, portal_url = [
                        urlsplit(call.args[0].full_url) for call in opener.call_args_list
                    ]
                    self.assertEqual(browser_url.path, f"/ena/browser/api/xml/{accession}")
                    self.assertEqual(portal_url.path, "/ena/portal/api/filereport")
                    query = parse_qs(portal_url.query)
                    self.assertEqual(query["result"], [result_type])
                    self.assertEqual(query["accession"], [accession])
                    self.assertEqual(query["fields"], [field])

    def test_portal_fallback_rejects_nonmatching_study_and_run(self):
        for accession, field in [
            ("PRJEB79589", "study_accession"),
            ("ERR13649992", "run_accession"),
        ]:
            with self.subTest(accession=accession):
                wrong_xml = response(b'<STUDY_SET><STUDY accession="OTHER"/></STUDY_SET>')
                with (
                    patch.object(batch, "urlopen", side_effect=[
                        wrong_xml, response([{field: "OTHER"}]),
                    ]) as opener,
                    patch.object(batch.time, "sleep"),
                ):
                    result = batch.check_public_accession(accession)
                self.assertFalse(result["public"])
                self.assertEqual(opener.call_count, 2)

    def test_retryable_portal_error_retries_the_browser(self):
        accession = "PRJEB79589"
        xml = response(b'<STUDY_SET><STUDY accession="PRJEB79589"/></STUDY_SET>')
        with (
            patch.object(batch, "urlopen", side_effect=[
                TimeoutError("Browser timed out"),
                HTTPError("https://example.invalid", 503, "Service Unavailable", None, None),
                xml,
            ]) as opener,
            patch.object(batch.time, "sleep"),
        ):
            result = batch.check_public_accession(accession)
        self.assertTrue(result["public"])
        browser_path = f"/ena/browser/api/xml/{accession}"
        self.assertEqual(
            [urlsplit(call.args[0].full_url).path for call in opener.call_args_list],
            [browser_path, "/ena/portal/api/filereport", browser_path],
        )

    def test_assembly_uses_browser_for_exact_and_unversioned_accessions(self):
        xml = response(b'<ASSEMBLY_SET><ASSEMBLY accession="GCA_965641495.1"/></ASSEMBLY_SET>')
        for accession in ["GCA_965641495.1", "GCA_965641495"]:
            with self.subTest(accession=accession):
                with patch.object(batch, "urlopen", return_value=xml) as opener:
                    result = batch.check_public_accession(accession)
                self.assertTrue(result["public"])
                self.assertEqual(result["record_type"], "ASSEMBLY_SET")
                opener.assert_called_once()
                self.assertEqual(
                    urlsplit(opener.call_args.args[0].full_url).path,
                    f"/ena/browser/api/xml/{accession}",
                )

    def test_assembly_portal_verifies_the_requested_version_among_historical_records(self):
        wrong_version = response(b'<ASSEMBLY_SET><ASSEMBLY accession="GCA_965641495.2"/></ASSEMBLY_SET>')
        rows = [
            {"assembly_accession": "GCA_965641495", "version": "2", "status": "public"},
            {"assembly_accession": "GCA_965641495", "version": "1", "status": "public"},
        ]
        with (
            patch.object(batch, "urlopen", side_effect=[wrong_version, response(rows)]) as opener,
            patch.object(batch.time, "sleep"),
        ):
            result = batch.check_public_accession("GCA_965641495.1")
        self.assertTrue(result["public"])
        self.assertEqual(result["record_type"], "ENA Portal/assembly")
        browser_url, portal_url = [
            urlsplit(call.args[0].full_url) for call in opener.call_args_list
        ]
        self.assertEqual(browser_url.path, "/ena/browser/api/xml/GCA_965641495.1")
        self.assertEqual(portal_url.path, "/ena/portal/api/filereport")
        query = parse_qs(portal_url.query)
        self.assertEqual(query["accession"], ["GCA_965641495"])
        self.assertEqual(query["fields"], ["assembly_accession,version,status"])

    def test_a_different_assembly_version_cannot_satisfy_the_check(self):
        wrong_version = response(b'<ASSEMBLY_SET><ASSEMBLY accession="GCA_965641495.2"/></ASSEMBLY_SET>')
        row = {"assembly_accession": "GCA_965641495", "version": "2", "status": "public"}
        with (
            patch.object(batch, "urlopen", side_effect=[wrong_version, response([row])]),
            patch.object(batch.time, "sleep"),
        ):
            self.assertFalse(batch.check_public_accession("GCA_965641495.1")["public"])

    def test_suppressed_or_unspecified_assembly_status_is_rejected(self):
        for status in ["suppressed", "private", ""]:
            with self.subTest(status=status):
                row = {"assembly_accession": "GCA_965641495", "version": "1", "status": status}
                with (
                    patch.object(batch, "urlopen", side_effect=[
                        response(b"<ASSEMBLY_SET/>"), response([row]),
                    ]),
                    patch.object(batch.time, "sleep"),
                ):
                    self.assertFalse(batch.check_public_accession("GCA_965641495.1")["public"])

    def test_empty_successful_response_is_not_evidence_of_a_public_record(self):
        for accession in ["PRJEB79589", "ERR13649992", "GCA_965641495.1"]:
            with self.subTest(accession=accession):
                with (
                    patch.object(batch, "urlopen", side_effect=[
                        response(b"<EMPTY_SET/>"), response([]),
                    ]),
                    patch.object(batch.time, "sleep"),
                ):
                    self.assertFalse(batch.check_public_accession(accession)["public"])

    def test_unexpected_response_shape_and_invalid_json_fail_closed(self):
        for payload in [{"error": "unavailable"}, ["PRJEB79589"], b"<html>Service unavailable</html>"]:
            with self.subTest(payload=payload):
                empty_xml = response(b"<STUDY_SET/>")
                with (
                    patch.object(batch, "urlopen", side_effect=[
                        empty_xml, response(payload), empty_xml,
                    ]),
                    patch.object(batch.time, "sleep"),
                ):
                    self.assertFalse(batch.check_public_accession("PRJEB79589")["public"])

    def test_connection_timeout_is_reported_after_bounded_retries(self):
        with (
            patch.object(batch, "urlopen", side_effect=TimeoutError("timed out")) as opener,
            patch.object(batch.time, "sleep"),
        ):
            result = batch.check_public_accession("PRJEB79589")
        self.assertFalse(result["public"])
        self.assertIn("timed out", result["error"])
        self.assertEqual(opener.call_count, 3)
        self.assertEqual([call.kwargs["timeout"] for call in opener.call_args_list], [15, 15, 15])

    def test_assembly_timeout_falls_back_to_the_exact_ncbi_accession(self):
        accession = "GCA_978021445.1"
        for status in ("current", "previous"):
            with self.subTest(status=status):
                ncbi = response({"reports": [
                    {"accession": accession, "assembly_info": {"assembly_status": status}},
                ]})
                with (
                    patch.object(batch, "urlopen", side_effect=[
                        TimeoutError("Browser timed out"),
                        TimeoutError("Portal timed out"),
                        ncbi,
                    ]) as opener,
                    patch.object(batch.time, "sleep"),
                ):
                    result = batch.check_public_accession(accession)
                self.assertTrue(result["public"])
                self.assertEqual(result["record_type"], "NCBI Datasets/assembly")
                browser_url, portal_url, ncbi_url = [
                    urlsplit(call.args[0].full_url) for call in opener.call_args_list
                ]
                self.assertEqual(browser_url.path, f"/ena/browser/api/xml/{accession}")
                self.assertEqual(portal_url.path, "/ena/portal/api/filereport")
                self.assertEqual(ncbi_url.path, f"/datasets/v2/genome/accession/{accession}/dataset_report")
                query = parse_qs(ncbi_url.query)
                self.assertEqual(query["filters.assembly_version"], ["all_assemblies"])

    def test_ncbi_cannot_pass_an_unverified_assembly(self):
        accession = "GCA_978021445.1"
        for returned, status in [("GCA_978021445.2", "current"), (accession, "suppressed"), (accession, "")]:
            with self.subTest(returned=returned, status=status):
                ncbi = response({"reports": [
                    {"accession": returned, "assembly_info": {"assembly_status": status}},
                ]})
                timeout = TimeoutError("timed out")
                with (
                    patch.object(batch, "urlopen", side_effect=[timeout, timeout, ncbi, timeout]) as opener,
                    patch.object(batch.time, "sleep"),
                ):
                    result = batch.check_public_accession(accession)
                self.assertFalse(result["public"])
                self.assertIn("timed out", result["error"])
                self.assertIn("NCBI Datasets", result["error"])
                self.assertEqual(opener.call_count, 4)
                self.assertEqual(
                    urlsplit(opener.call_args.args[0].full_url).path,
                    f"/ena/browser/api/xml/{accession}",
                )

    def test_other_accession_types_keep_exact_xml_matching(self):
        xml = response(b'<SAMPLE_SET><SAMPLE accession="SAMEA114437918"/></SAMPLE_SET>')
        with patch.object(batch, "urlopen", return_value=xml):
            self.assertTrue(batch.check_public_accession("SAMEA114437918")["public"])

    def test_any_failed_public_check_still_blocks_the_note(self):
        record = SimpleNamespace(study_accession="PRJEB79589", run_accessions=["ERR13649992"], assembly_accessions=["GCA_965641495.1"])
        reports = [
            {"accession": "PRJEB79589", "public": True},
            {"accession": "ERR13649992", "public": False, "error": "absent"},
            {"accession": "GCA_965641495.1", "public": True},
        ]
        with patch.object(batch, "check_public_accession", side_effect=reports), patch("builtins.print"):
            with self.assertRaisesRegex(batch.WorkflowError, "ERR13649992.*absent"):
                batch.check_public_records(record)


if __name__ == "__main__":
    unittest.main()
