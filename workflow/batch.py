#!/usr/bin/env python3
"""Prepare, validate, submit, and track a batch of Genome Notes."""

from __future__ import annotations

import argparse
import base64
import csv
import getpass
import hashlib
import http.client
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
import tomllib
import uuid
import zipfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from typing import Any, Iterable
from urllib.error import HTTPError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET
from xml.parsers import expat


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = REPO_ROOT / "config" / "batch.toml"
BENCHMARK_TEMPLATE = REPO_ROOT / "templates" / "automated_benchmarking.xml"
GN_JATS = REPO_ROOT / "bin" / "gn-jats"
GN_JATS_VALIDATE = REPO_ROOT / "bin" / "gn-jats-validate"
PROFILE_PATH = REPO_ROOT / "profiles" / "wellcome-genome-notes" / "1.4.8.json"
ENA_ACCESSION_URL = "https://www.ebi.ac.uk/ena/browser/api/xml/{accession}"
ENA_PORTAL_REPORT_URL = "https://www.ebi.ac.uk/ena/portal/api/filereport"
NCBI_ASSEMBLY_REPORT_URL = (
    "https://api.ncbi.nlm.nih.gov/datasets/v2/genome/accession/{accession}"
    "/dataset_report?filters.assembly_version=all_assemblies"
)
EXPECTED_API_USERNAME = "tol-genome-note@sanger.ac.uk"
JATS_DTD_PUBLIC_ID = (
    "-//NLM//DTD JATS (Z39.96) Journal Publishing DTD v1.2 20190208//EN"
)
JATS_DTD_SYSTEM_IDS = {
    f"{scheme}://jats.nlm.nih.gov/publishing/1.2/JATS-journalpublishing1.dtd"
    for scheme in ("http", "https")
}
DEFAULT_EBP_STANDARD = "6.C.Q40"
ULI_EBP_STANDARD = "5.C.Q40"
EBP_POLICY_VERSION = "2026-12-03"
VIRIDIPLANTAE_EBP_PHYLA = frozenset({"bryophyta", "marchantiophyta"})
BRYOPHYTE_PHYLA = VIRIDIPLANTAE_EBP_PHYLA | {"anthocerotophyta"}
VIRIDIPLANTAE_EBP_LINEAGE = "viridiplantae_odb12"
XLINK_HREF = "{http://www.w3.org/1999/xlink}href"
EMAIL_PATTERN = re.compile(
    r"^[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+"
    r"(?:\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*@"
    r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+"
    r"[A-Za-z](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$"
)

TRACKER_HEADERS = [
    "attempt_id",
    "submitted_at_utc",
    "batch",
    "gateway_area",
    "tolid",
    "species",
    "bioproject",
    "assembly_accessions",
    "endpoint",
    "http_status",
    "outcome",
    "article_id",
    "version_id",
    "package_sha256",
    "xml_sha256",
    "profile_id",
    "profile_version",
    "profile_sha256",
    "response_json",
    "local_receipt",
]


class WorkflowError(RuntimeError):
    """An operator-actionable batch failure."""


@dataclass(frozen=True)
class BuscoMetric:
    label: str
    complete: float
    single_copy: float
    duplicated: float
    lineage: str = ""
    version: str = ""


@dataclass(frozen=True)
class EbpPolicy:
    default_standard: str = DEFAULT_EBP_STANDARD
    selected_standard: str = DEFAULT_EBP_STANDARD
    version: str = EBP_POLICY_VERSION
    reason: str = "The built-in reference standard applies."
    failure: str = ""
    uli_evidence: list[dict[str, str]] = field(default_factory=list)
    dna_yield_evidence: list[dict[str, Any]] = field(default_factory=list)
    ignored_standard_values: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class BenchmarkRecord:
    species: str
    tolid: str
    study_accession: str
    run_accessions: list[str]
    assembly_accessions: list[str]
    ebp_subject: str
    ebp_metric: str
    ebp_standard: str
    kmer_subject: str
    kmer_completeness: float
    busco_basis: str
    busco: list[BuscoMetric]
    ebp_policy: EbpPolicy


@dataclass
class PreparedNote:
    source_dir: Path
    markdown: Path
    context_json: Path
    record: BenchmarkRecord
    gateway_area: str
    output_dir: Path
    benchmark_xml: Path
    benchmark_json: Path
    article_xml: Path
    package_zip: Path
    preflight_json: Path
    dtd_json: Path
    profile_report: dict[str, Any]


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def compact_timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def unique(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for raw in values:
        value = str(raw).strip()
        if value and value not in seen:
            seen.add(value)
            result.append(value)
    return result


def split_accessions(value: Any, pattern: str) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        text = " ".join(str(item) for item in value)
    else:
        text = str(value)
    return unique(re.findall(pattern, text, flags=re.I))


def load_config(path: Path) -> dict[str, Any]:
    try:
        config = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise WorkflowError(f"Could not read batch config {path}: {exc}") from exc
    for section in ("api", "validation", "tracker"):
        if section not in config:
            raise WorkflowError(f"Batch config is missing [{section}]")
    username = str(config["api"].get("username", ""))
    if username != EXPECTED_API_USERNAME:
        raise WorkflowError(
            "API username must be tol-genome-note@sanger.ac.uk so the request "
            "authentication matches the XML submitter email"
        )
    return config


def load_batch_settings(batch_dir: Path) -> dict[str, str]:
    path = batch_dir / "wor-batch.toml"
    if not path.is_file():
        raise WorkflowError(
            f"Batch gateway-area file not found: {path}. Copy "
            "examples/wor-batch.toml into the batch folder and set "
            "submission.gateway_area."
        )
    try:
        parsed = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise WorkflowError(f"Could not read batch settings {path}: {exc}") from exc
    submission = parsed.get("submission")
    if not isinstance(submission, dict):
        raise WorkflowError(f"{path}: missing [submission] table")
    gateway_area = str(submission.get("gateway_area", "")).strip()
    if not gateway_area:
        raise WorkflowError(f"{path}: submission.gateway_area must not be empty")
    if "\n" in gateway_area or "\r" in gateway_area or "--" in gateway_area:
        raise WorkflowError(
            f"{path}: submission.gateway_area is not safe for an XML comment"
        )
    return {"gateway_area": gateway_area, "source": str(path.resolve())}


def discover_note_dirs(batch_dir: Path) -> list[Path]:
    if not batch_dir.is_dir():
        raise WorkflowError(f"Batch folder not found: {batch_dir}")
    if list(batch_dir.glob("PRJEB*_context.json")):
        return [batch_dir]
    candidates = [
        item
        for item in sorted(batch_dir.iterdir(), key=lambda path: path.name.lower())
        if item.is_dir()
        and not item.name.startswith(".")
        and item.name != "_wor_output"
        and list(item.glob("PRJEB*_context.json"))
    ]
    if not candidates:
        raise WorkflowError(
            "No notes found. Put each note in an immediate subfolder containing "
            "<ToLID>.md and PRJEB..._context.json."
        )
    return candidates


def load_note_context(note_dir: Path) -> tuple[Path, dict[str, Any]]:
    candidates = sorted(note_dir.glob("PRJEB*_context.json"))
    if not candidates:
        raise WorkflowError(f"{note_dir.name}: missing PRJEB..._context.json")
    parsed: list[tuple[Path, dict[str, Any]]] = []
    for path in candidates:
        try:
            value = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError) as exc:
            raise WorkflowError(f"Could not read {path}: {exc}") from exc
        if isinstance(value, dict):
            parsed.append((path, value))
    if len(parsed) != 1:
        raise WorkflowError(
            f"{note_dir.name}: expected one context JSON, found {len(parsed)}"
        )
    return parsed[0]


def select_markdown(note_dir: Path, tolid: str) -> Path:
    exact = note_dir / f"{tolid}.md"
    if exact.is_file():
        return exact
    candidates = [
        path
        for path in sorted(note_dir.glob("*.md"))
        if path.name.lower() != "intro.md"
        and "metagenome" not in path.name.lower()
    ]
    if len(candidates) != 1:
        raise WorkflowError(
            f"{note_dir.name}: expected {tolid}.md or exactly one Genome Note "
            f"Markdown file; found {[path.name for path in candidates]}"
        )
    return candidates[0]


def pandoc_meta_text(value: Any) -> str:
    """Return plain text from the subset of Pandoc metadata used for authors."""
    if not isinstance(value, dict):
        return "" if value is None else str(value)
    kind = value.get("t")
    content = value.get("c")
    if kind == "MetaString":
        return str(content or "")
    if kind == "MetaInlines" and isinstance(content, list):
        parts: list[str] = []
        for inline in content:
            if not isinstance(inline, dict):
                continue
            inline_kind = inline.get("t")
            inline_content = inline.get("c")
            if inline_kind == "Str":
                parts.append(str(inline_content))
            elif inline_kind == "Space":
                parts.append(" ")
            elif inline_kind in {"SoftBreak", "LineBreak"}:
                parts.append("\n")
            elif inline_kind == "Code" and isinstance(inline_content, list):
                parts.append(str(inline_content[-1]))
            elif inline_kind in {"Emph", "Strong", "Strikeout", "SmallCaps"}:
                parts.append(
                    pandoc_meta_text({"t": "MetaInlines", "c": inline_content})
                )
            elif inline_kind in {"Link", "Image"} and isinstance(
                inline_content, list
            ):
                parts.append(
                    pandoc_meta_text({"t": "MetaInlines", "c": inline_content[1]})
                )
        return "".join(parts)
    return ""


def load_pandoc_metadata(markdown: Path, note_label: str) -> dict[str, Any]:
    """Parse source metadata with the same Markdown reader used for conversion."""
    try:
        completed = subprocess.run(
            ["pandoc", "--from=markdown", "--to=json", str(markdown)],
            cwd=markdown.parent,
            text=True,
            capture_output=True,
            check=False,
        )
    except OSError as exc:
        raise WorkflowError(
            f"{note_label}: could not run Pandoc for source metadata validation: {exc}"
        ) from exc
    if completed.returncode:
        detail = (completed.stderr or completed.stdout).strip()
        raise WorkflowError(
            f"{note_label}: could not parse source metadata with Pandoc"
            + (f": {detail}" if detail else "")
        )
    try:
        document = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise WorkflowError(
            f"{note_label}: Pandoc returned invalid JSON while validating source metadata"
        ) from exc
    metadata = document.get("meta")
    if not isinstance(metadata, dict):
        raise WorkflowError(f"{note_label}: Pandoc source metadata is not a mapping")
    return metadata


def personal_author_entries(
    metadata: dict[str, Any], field: str
) -> list[Any]:
    value = metadata.get(field)
    if value is None:
        return []
    if isinstance(value, dict) and value.get("t") == "MetaList":
        entries = value.get("c")
        return entries if isinstance(entries, list) else []
    return [value]


def validate_personal_author_emails(
    markdown: Path, note_label: str | None = None
) -> None:
    """Require a plausible email for each personal source author."""
    label = note_label or markdown.stem
    metadata = load_pandoc_metadata(markdown, label)
    errors: list[str] = []
    for field in ("author", "last-author"):
        for index, entry in enumerate(personal_author_entries(metadata, field), 1):
            author_data = (
                entry.get("c", {})
                if isinstance(entry, dict) and entry.get("t") == "MetaMap"
                else {}
            )
            if field == "author" and "collab" in author_data:
                continue
            author_name = " ".join(
                part
                for part in (
                    pandoc_meta_text(author_data.get("given-names")),
                    pandoc_meta_text(author_data.get("surname")),
                )
                if part
            )
            if not author_name:
                author_name = pandoc_meta_text(author_data.get("name"))
            if not author_name:
                author_name = pandoc_meta_text(entry)
            author_name = author_name or f"unnamed {field} #{index}"
            email_value = author_data.get("email")
            email = pandoc_meta_text(email_value)
            author_ref = f'{field} #{index} "{author_name}"'
            if email_value is None or not email.strip():
                errors.append(f"{author_ref} is missing a non-empty email")
            elif re.search(r"\s", email):
                errors.append(f"{author_ref} has an email containing whitespace")
            elif not EMAIL_PATTERN.fullmatch(email):
                errors.append(
                    f"{author_ref} has an email without a plausible local@domain structure"
                )
    if errors:
        raise WorkflowError(
            f"{label}: personal author email validation failed: " + "; ".join(errors)
        )


def validate_corresponding_author(
    markdown: Path, note_label: str | None = None
) -> None:
    """Require a named personal or collective corresponding author with an email."""
    label = note_label or markdown.stem
    metadata = load_pandoc_metadata(markdown, label)
    corresponding = 0
    errors: list[str] = []
    for field in ("author", "last-author", "collab"):
        for index, entry in enumerate(personal_author_entries(metadata, field), 1):
            if not isinstance(entry, dict) or entry.get("t") != "MetaMap":
                continue
            author = entry.get("c", {})
            ordered_collective = field == "author" and "collab" in author
            if ordered_collective and not pandoc_meta_text(author.get("collab")).strip():
                errors.append(f"{field} #{index} has no collective name")
                continue
            marker = author.get("corresp")
            if marker is None:
                continue
            if field == "collab" and marker.get("t") == "MetaBool":
                value = "yes" if marker.get("c") else "no"
            else:
                value = pandoc_meta_text(marker)
            if value not in {"yes", "no"}:
                errors.append(
                    f"{field} #{index} has an invalid corresp value; "
                    "use the quoted string 'yes' or 'no'"
                )
            elif value == "yes":
                if field == "collab" or ordered_collective:
                    name_field = "collab" if ordered_collective else "name"
                    name = pandoc_meta_text(author.get(name_field)).strip()
                    name_kind = "collective"
                else:
                    name = " ".join(
                        pandoc_meta_text(author.get(key)).strip()
                        for key in ("given-names", "surname")
                    ).strip()
                    name_kind = "personal"
                email = pandoc_meta_text(author.get("email"))
                valid_email = bool(EMAIL_PATTERN.fullmatch(email))
                if not name:
                    errors.append(
                        f"{field} #{index} is marked corresponding but has no {name_kind} name"
                    )
                if not valid_email:
                    errors.append(
                        f"{field} #{index} is marked corresponding but must have a "
                        "plausible email without whitespace"
                    )
                if name and valid_email:
                    corresponding += 1
    if not corresponding:
        errors.append(
            "at least one personal or collective author in author:, last-author: "
            "or collab: must have corresp: 'yes' and an email; submitter entries do not count"
        )
    if errors:
        raise WorkflowError(
            f"{label}: corresponding author validation failed: " + "; ".join(errors)
        )


def context_run_accessions(context: dict[str, Any]) -> list[str]:
    runs = split_accessions(
        context.get("sequencing_assembly_run_accessions"), r"ERR\d+"
    )
    if runs:
        return runs

    platform_keys = (
        "pacbio_run_accessions",
        "ont_run_accessions",
        "hic_run_accessions",
        "chromium_run_accessions",
        "rna_run_accessions",
        "isoseq_run_accessions",
    )
    found = unique(
        accession
        for key in platform_keys
        for accession in split_accessions(context.get(key), r"ERR\d+")
    )
    other_run_keys = sorted(
        key
        for key in context
        if key.endswith("_run_accessions") and key not in platform_keys
    )
    found = unique(
        [*found]
        + [
            accession
            for key in other_run_keys
            for accession in split_accessions(context.get(key), r"ERR\d+")
        ]
    )
    if found:
        return found

    seq_data = context.get("seq_data", {})
    if isinstance(seq_data, dict):
        found = []
        for records in seq_data.values():
            if isinstance(records, list):
                for record in records:
                    if isinstance(record, dict):
                        found.extend(
                            split_accessions(record.get("read_accession"), r"ERR\d+")
                        )
        return unique(found)
    return []


def context_assembly_accessions(context: dict[str, Any]) -> list[str]:
    preferred_keys = [
        "assembly_accession",
        "prim_accession",
        "primary_accession",
        "hap1_accession",
        "hap2_accession",
        "alt_accession",
        "alternate_accession",
    ]
    values = [context.get(key) for key in preferred_keys]
    for key, value in context.items():
        if re.fullmatch(r"(?:prim|primary|hap\d+|alt|alternate)_accession", key):
            values.append(value)
    return unique(
        accession
        for value in values
        for accession in split_accessions(value, r"GC[AF]_\d+\.\d+")
    )


def percentage(value: Any, label: str) -> float:
    """Parse a reported percentage and reject missing or impossible values."""
    text = str(value).strip().removesuffix("%").strip() if value is not None else ""
    try:
        result = float(text)
    except (TypeError, ValueError) as exc:
        raise WorkflowError(f"Missing or invalid {label}: {value!r}") from exc
    if not math.isfinite(result) or not 0 <= result <= 100:
        raise WorkflowError(f"Missing or invalid {label}: {value!r}")
    return result


def context_kmer_layout(context: dict[str, Any]) -> tuple[list[int], bool]:
    """Return reported haplotype numbers and whether they require combining."""
    assemblies_type = str(context.get("assemblies_type", "")).strip().lower()
    haplotype_numbers = sorted({
        int(match.group(1))
        for key, value in context.items()
        if (match := re.fullmatch(r"hap(\d+)_(?:accession|assembly_name|kmer_completeness)", key))
        and value is not None
        and str(value).strip()
    })
    has_alternate = any(
        value is not None and str(value).strip()
        for key, value in context.items()
        if re.fullmatch(r"(?:alt|alternate)_(?:accession|assembly_name|kmer_completeness)", key)
    )
    return haplotype_numbers, len(haplotype_numbers) >= 2 or (
        assemblies_type == "prim_alt" and has_alternate
    )


def context_kmer_subject(context: dict[str, Any]) -> str:
    """Describe the assembly set whose k-mer completeness must be used."""
    haplotype_numbers, multiple_haplotypes = context_kmer_layout(context)
    if multiple_haplotypes:
        return "The combined haplotype assemblies"
    if context.get("is_haploid"):
        return "The haploid assembly"
    if haplotype_numbers:
        return f"Haplotype {haplotype_numbers[0]}"
    return "The primary assembly"


def context_kmer_completeness(context: dict[str, Any]) -> tuple[str, float]:
    """Read the Genome Note's EBP k-mer completeness value.

    When a note reports two or more haplotype assemblies, the combined value
    is the biologically relevant EBP completeness measure. Individual
    haplotype values must not be substituted when that combined value is
    absent.
    """
    haplotype_numbers, multiple_haplotypes = context_kmer_layout(context)
    subject = context_kmer_subject(context)
    if multiple_haplotypes:
        return (
            subject,
            percentage(
                context.get("combined_kmer_completeness"),
                "combined k-mer completeness",
            ),
        )

    candidates: list[tuple[str, str]] = []
    if subject == "The haploid assembly":
        candidates.extend(
            [
                ("The haploid assembly", "prim_kmer_completeness"),
                ("The haploid assembly", "primary_kmer_completeness"),
            ]
        )
    for number in haplotype_numbers:
        candidates.append(
            (f"Haplotype {number}", f"hap{number}_kmer_completeness")
        )
    candidates.extend(
        [
            ("The primary assembly", "prim_kmer_completeness"),
            ("The primary assembly", "primary_kmer_completeness"),
            ("The assembly", "kmer_completeness"),
            ("The assembly", "combined_kmer_completeness"),
        ]
    )
    for subject, key in candidates:
        value = context.get(key)
        if value is not None and str(value).strip():
            return subject, percentage(value, "k-mer completeness")
    raise WorkflowError(
        "Context JSON does not contain usable k-mer completeness for the "
        "reported assembly"
    )


def complete_busco_percentage(
    complete: Any, single_copy: Any, duplicated: Any
) -> float:
    if complete is not None and str(complete).strip():
        return float(complete)
    return float(single_copy) + float(duplicated)


def context_is_plantae(context: dict[str, Any]) -> bool:
    """Return whether the context belongs to the Plantae benchmarking group."""
    kingdom_taxid = str(context.get("kingdom_taxid", "")).strip()
    if not re.fullmatch(r"\d+", kingdom_taxid):
        raise WorkflowError("Context JSON must contain a numeric kingdom_taxid")
    return kingdom_taxid == "33090"


def context_bryophyte_division(context: dict[str, Any]) -> str:
    """Read the bryophyte division from NCBI ancestry or GNB's resolved field."""
    for name in str(context.get("lineage") or "").split(";"):
        taxon = name.strip().casefold()
        if taxon in BRYOPHYTE_PHYLA:
            return taxon
        if taxon == "tracheophyta":
            return ""
    division = str(context.get("bryophyte_division") or "").strip().casefold()
    return division if division in BRYOPHYTE_PHYLA else ""


def context_busco_basis(context: dict[str, Any]) -> str:
    """Select the BUSCO component used for Automated Benchmarking."""
    return "complete" if context_is_plantae(context) else "single_copy"


def busco_metadata_text(value: Any) -> str:
    """Keep absent metadata explicit without printing Python/legacy placeholders."""
    text = str(value).strip() if value is not None else ""
    return "" if text.casefold() in {"", "none", "null", "n/a", "unknown"} else text


def context_busco_metadata(
    context: dict[str, Any], prefix: str = ""
) -> dict[str, str]:
    """Read lineage and version recorded for the selected BUSCO assessment."""
    return {
        "lineage": busco_metadata_text(context.get(f"{prefix}BUSCO_lineage")),
        "version": busco_metadata_text(
            # Scores may come from a newer assessment than the BlobToolKit run.
            # Use the legacy field only when assessment metadata is absent;
            # an explicitly unknown assessment version must stay unknown.
            context.get(
                f"{prefix}busco_version", context.get(f"{prefix}btk_busco_version")
            )
        ),
    }


def context_busco(context: dict[str, Any]) -> list[BuscoMetric]:
    assemblies_type = str(context.get("assemblies_type", "")).strip().lower()
    if assemblies_type == "hap_asm":
        reference_name = str(context.get("assembly_name", "")).strip()
        matches = sorted(
            {
                match.group(1)
                for key, value in context.items()
                if (match := re.fullmatch(r"(hap\d+)_assembly_name", key))
                and str(value).strip()
                and str(value).strip() == reference_name
            },
            key=lambda value: int(re.search(r"\d+", value).group()),
        )
        if not reference_name or len(matches) != 1:
            raise WorkflowError(
                "Could not identify exactly one proposed reference assembly from "
                "assembly_name and the haplotype assembly names"
            )
        prefix = matches[0]
        single_copy = context.get(f"{prefix}_BUSCO_s")
        duplicated = context.get(f"{prefix}_BUSCO_d")
        if single_copy is None or duplicated is None:
            raise WorkflowError(
                f"Context JSON does not contain usable BUSCO S and D values for {prefix}"
            )
        return [
            BuscoMetric(
                label=f"Haplotype {re.search(r'\d+', prefix).group()}",
                complete=complete_busco_percentage(
                    context.get(f"{prefix}_BUSCO_c"),
                    single_copy,
                    duplicated,
                ),
                single_copy=float(single_copy),
                duplicated=float(duplicated),
                **context_busco_metadata(context, f"{prefix}_"),
            )
        ]
    if assemblies_type == "prim_alt" and (
        context.get("BUSCO_s") is not None and context.get("BUSCO_d") is not None
    ):
        label = "The haploid assembly" if context.get("is_haploid") else "The primary assembly"
        return [
            BuscoMetric(
                label=label,
                complete=complete_busco_percentage(
                    context.get("BUSCO_c"),
                    context["BUSCO_s"],
                    context["BUSCO_d"],
                ),
                single_copy=float(context["BUSCO_s"]),
                duplicated=float(context["BUSCO_d"]),
                **context_busco_metadata(context),
            )
        ]
    raise WorkflowError(
        "Context JSON does not identify a supported reference assembly with usable "
        "BUSCO S and D values"
    )


def context_ebp_subject(context: dict[str, Any]) -> str:
    """Describe the assembly whose EBP metric is reported."""
    assemblies_type = str(context.get("assemblies_type", "")).strip().lower()
    if assemblies_type == "hap_asm":
        return "Haplotype 1"
    if assemblies_type == "prim_alt":
        return "The primary assembly"
    has_haplotype_1 = bool(
        context.get("hap1_accession") or context.get("hap1_BUSCO_s") is not None
    )
    has_haplotype_2 = bool(
        context.get("hap2_accession") or context.get("hap2_BUSCO_s") is not None
    )
    if has_haplotype_1 and has_haplotype_2:
        return "Haplotype 1"
    return "The primary assembly"


def load_overrides(note_dir: Path) -> dict[str, Any]:
    path = note_dir / "benchmarking.toml"
    if not path.exists():
        return {}
    try:
        parsed = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise WorkflowError(f"Could not read {path}: {exc}") from exc
    section = parsed.get("benchmarking", parsed)
    if not isinstance(section, dict):
        raise WorkflowError(f"{path}: [benchmarking] must be a TOML table")
    return section


def select_ebp_policy(
    context: dict[str, Any], overrides: dict[str, Any], metric: str
) -> EbpPolicy:
    """Choose the EBP reference standard using documented PacBio evidence."""
    ignored = {
        f"context.{key}": context[key]
        for key in ("ebp_reference_standard", "ebp_reference_standard_override")
        if key in context
    }
    if "ebp_standard" in overrides:
        ignored["benchmarking.ebp_standard"] = overrides["ebp_standard"]
    evidence: dict[str, Any] = {"ignored_standard_values": ignored}

    def blocked(message: str) -> EbpPolicy:
        return EbpPolicy(
            **evidence,
            reason="The ULI exception could not be established.",
            failure="Automated submission blocked: " + message,
        )

    is_bryophyte = bool(context_bryophyte_division(context)) and context_is_plantae(context)
    if not is_bryophyte:
        # Other taxa must show that contig continuity alone needs relaxation.
        match = re.fullmatch(r"(\d+)\.C\.Q(\d+)", metric, flags=re.I)
        if match is None or int(match[1]) != 5 or int(match[2]) < 40:
            return EbpPolicy(**evidence)

    def text(value: Any) -> str:
        return "" if value is None else str(value).strip()

    uli: list[dict[str, str]] = []

    def add_protocol(source: str, value: Any) -> None:
        values = value if isinstance(value, list) else [value]
        for item in values:
            for protocol in text(item).split(";"):
                normal = re.sub(r"[^a-z0-9]+", " ", protocol.lower()).strip()
                if normal in {
                    "uli", "ultra low input", "pacbio ultra low input",
                    "pacbio hifi uli", "pacbio uli", "uli pacbio",
                }:
                    uli.append({"source": source, "value": protocol.strip()})

    for key in ("pacbio_protocols", "pacbio_mlwh_pipeline_id_lims",
                "pacbio_library_construction_protocol"):
        add_protocol(key, context.get(key))

    seq_data = context.get("seq_data") or {}
    if not isinstance(seq_data, dict):
        return blocked("PacBio sequencing metadata are malformed.")
    runs = seq_data.get("PacBio", [])
    workflows = context.get("pacbio_library_workflows") or []
    if not isinstance(runs, list) or not isinstance(workflows, list):
        return blocked("PacBio extraction relationships are malformed.")
    for index, row in enumerate(runs):
        if not isinstance(row, dict):
            return blocked("PacBio run metadata are malformed.")
        for key in ("mlwh_pipeline_id_lims", "library_construction_protocol"):
            add_protocol(f"seq_data.PacBio[{index}].{key}", row.get(key))
    for index, row in enumerate(workflows):
        if not isinstance(row, dict):
            return blocked("PacBio workflow metadata are malformed.")
        add_protocol(f"pacbio_library_workflows[{index}].library_protocol", row.get("library_protocol"))
    evidence["uli_evidence"] = uli

    yields: list[dict[str, Any]] = []
    for source, row in [("context", context), *[
        (f"pacbio_library_workflows[{i}]", row) for i, row in enumerate(workflows)
    ]]:
        raw = row.get("extraction_container_yield_ng")
        if raw is None or text(raw) == "":
            continue
        yields.append({
            "source": f"{source}.extraction_container_yield_ng",
            "raw_value": str(raw) if isinstance(raw, float) and not math.isfinite(raw) else raw,
            "units": "ng", "stage": "DNA extraction",
            "extraction_uid": text(row.get("extraction_uid")),
            "extraction_name": text(row.get("extraction_name")),
            "container_uid": text(row.get("extraction_container_uid")),
        })
    evidence["dna_yield_evidence"] = yields
    if is_bryophyte:
        if not uli:
            return EbpPolicy(**evidence)
        return EbpPolicy(
            **evidence,
            selected_standard=ULI_EBP_STANDARD,
            reason="Documented PacBio ULI sequencing selects the 5.C.Q40 standard for bryophytes.",
        )

    if not yields:
        return blocked(
            "DNA yield is required for the ULI exception. Supply a documented "
            "extraction_container_yield_ng linked to the PacBio extraction; "
            "library input, RNA yield and generic dna_yield_ng cannot substitute."
        )
    if not uli:
        return blocked("ULI sequencing is not documented in the PacBio metadata.")

    for item in yields:
        raw = item["raw_value"]
        # Accept properly comma-grouped numbers, but not units, booleans,
        # malformed commas, unknown-value sentinels or non-finite numbers.
        if isinstance(raw, bool) or not isinstance(raw, (str, int, float)):
            return blocked("DNA extraction yield must be a positive finite number in ng.")
        if isinstance(raw, str) and not re.fullmatch(
            r"(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?", raw.strip()
        ):
            return blocked("DNA extraction yield is invalid or has ambiguous units.")
        value = float(str(raw).replace(",", ""))
        if not math.isfinite(value) or value <= 0:
            return blocked("DNA extraction yield must be a positive finite number in ng.")
        item["yield_ng"] = value

    def same_extraction(left: dict[str, Any], right: dict[str, Any]) -> bool:
        compared = False
        for key in ("extraction_uid", "extraction_name"):
            if left.get(key) and right.get(key):
                if left[key] != right[key]:
                    return False
                compared = True
        return compared

    first = yields[0]
    if not first["extraction_uid"] and not first["extraction_name"]:
        return blocked("DNA yield has no extraction identifier linking it to PacBio data.")
    for key in ("extraction_uid", "extraction_name", "container_uid"):
        if len({item[key] for item in yields if item[key]}) > 1:
            return blocked("Multiple or conflicting DNA extraction identities or containers require review.")
    for item in yields[1:]:
        if not same_extraction(first, item):
            return blocked("Multiple or conflicting DNA extraction identities require review.")
        if item["yield_ng"] != first["yield_ng"]:
            return blocked("Conflicting DNA extraction yields require review.")

    links: list[dict[str, Any]] = []
    top_link = {
        "extraction_uid": text(context.get("pacbio_portal_extraction_uid")),
        "extraction_name": text(context.get("pacbio_portal_extraction_name")),
    }
    if any(top_link.values()):
        links.append(top_link)
    for row in runs:
        links.append({
            "extraction_uid": text(row.get("portal_extraction_uid")),
            "extraction_name": text(row.get("portal_extraction_name")),
        })
    for row in workflows:
        if row.get("_review_warnings"):
            return blocked("PacBio extraction metadata contain unresolved review warnings.")
        links.append({key: text(row.get(key)) for key in ("extraction_uid", "extraction_name")})
    for key in ("extraction_uid", "extraction_name"):
        if len({row[key] for row in [*yields, *links] if row.get(key)}) > 1:
            return blocked("Multiple or conflicting PacBio extraction identities require review.")
    if not links or any(not same_extraction(first, link) for link in links):
        return blocked("DNA yield cannot be linked unambiguously to every PacBio extraction.")
    if context.get("pacbio_tolid") and context.get("tolid") != context["pacbio_tolid"]:
        return blocked("DNA yield and assembly specimen identifiers are inconsistent.")
    extraction_types = [context.get("extraction_type"), context.get("pacbio_portal_extraction_type")]
    extraction_types.extend(row.get("portal_extraction_type") for row in runs)
    extraction_types.extend(row.get("extraction_type") for row in workflows)
    if any(text(value).lower() not in {"", "dna"} for value in extraction_types):
        return blocked("Yield evidence must describe a DNA extraction.")
    value = first["yield_ng"]
    if value >= 100:
        return blocked(f"DNA extraction yield {value:g} ng is not below 100 ng.")
    return EbpPolicy(
        **evidence, selected_standard=ULI_EBP_STANDARD,
        reason=f"ULI sequencing and a linked DNA extraction yield of {value:g} ng support the exception.",
    )


def build_record(context: dict[str, Any], overrides: dict[str, Any]) -> BenchmarkRecord:
    def chosen(key: str, fallback: Any) -> Any:
        return overrides[key] if key in overrides else fallback

    busco_override = overrides.get("busco")
    if busco_override is not None:
        if not isinstance(busco_override, list) or len(busco_override) != 1:
            raise WorkflowError(
                "benchmarking.busco must contain exactly one table for the proposed "
                "reference assembly"
            )
        busco = [
            BuscoMetric(
                label=str(item["label"]),
                complete=complete_busco_percentage(
                    item.get("complete"),
                    item["single_copy"],
                    item["duplicated"],
                ),
                single_copy=float(item["single_copy"]),
                duplicated=float(item["duplicated"]),
                # An override can describe a different assessment, so never
                # borrow its missing provenance from the generated scores.
                lineage=busco_metadata_text(item.get("lineage")),
                version=busco_metadata_text(item.get("version")),
            )
            for item in busco_override
        ]
    else:
        busco = context_busco(context)

    if (
        context_bryophyte_division(context) in VIRIDIPLANTAE_EBP_PHYLA
        and busco[0].lineage != VIRIDIPLANTAE_EBP_LINEAGE
    ):
        raise WorkflowError(
            f"Moss and liverwort benchmarking requires {VIRIDIPLANTAE_EBP_LINEAGE} "
            f"for the proposed reference assembly (found {busco[0].lineage or 'no lineage'}). "
            "Refresh the Genome Note context and check any BUSCO override."
        )

    if "kmer_completeness" in overrides:
        default_kmer_subject = context_kmer_subject(context)
        kmer_completeness = percentage(
            overrides["kmer_completeness"], "benchmarking.kmer_completeness"
        )
    else:
        default_kmer_subject, kmer_completeness = context_kmer_completeness(context)

    ebp_metric = str(chosen("ebp_metric", context.get("ebp_metric", ""))).strip()
    ebp_policy = select_ebp_policy(context, overrides, ebp_metric)
    record = BenchmarkRecord(
        species=str(chosen("species", context.get("species", ""))).strip(),
        tolid=str(chosen("tolid", context.get("tolid", ""))).strip(),
        study_accession=str(
            chosen("study_accession", context.get("bioproject", ""))
        ).strip(),
        run_accessions=unique(
            str(value)
            for value in chosen("run_accessions", context_run_accessions(context))
        ),
        assembly_accessions=unique(
            str(value)
            for value in chosen(
                "assembly_accessions", context_assembly_accessions(context)
            )
        ),
        ebp_subject=str(
            chosen("ebp_subject", context_ebp_subject(context))
        ).strip(),
        ebp_metric=ebp_metric,
        ebp_standard=ebp_policy.selected_standard,
        kmer_subject=str(
            chosen("kmer_subject", default_kmer_subject)
        ).strip(),
        kmer_completeness=kmer_completeness,
        busco_basis=str(
            chosen("busco_basis", context_busco_basis(context))
        ).strip().lower(),
        busco=busco,
        ebp_policy=ebp_policy,
    )
    missing = [
        name
        for name, value in (
            ("species", record.species),
            ("tolid", record.tolid),
            ("study_accession", record.study_accession),
            ("run_accessions", record.run_accessions),
            ("assembly_accessions", record.assembly_accessions),
            ("ebp_subject", record.ebp_subject),
            ("ebp_metric", record.ebp_metric),
            ("ebp_standard", record.ebp_standard),
            ("kmer_subject", record.kmer_subject),
            ("busco_basis", record.busco_basis),
            ("busco", record.busco),
        )
        if not value
    ]
    if missing:
        raise WorkflowError(
            "Missing benchmarking values: "
            + ", ".join(missing)
            + ". Add benchmarking.toml only when the generated context needs correction."
        )
    if record.busco_basis not in {"complete", "single_copy"}:
        raise WorkflowError(
            "benchmarking.busco_basis must be 'complete' or 'single_copy'"
        )
    if not re.fullmatch(r"PRJEB\d+", record.study_accession, flags=re.I):
        raise WorkflowError(f"Unexpected ENA study accession: {record.study_accession}")
    for accession in record.run_accessions:
        if not re.fullmatch(r"ERR\d+", accession, flags=re.I):
            raise WorkflowError(f"Unexpected raw-read accession: {accession}")
    for accession in record.assembly_accessions:
        if not re.fullmatch(r"GC[AF]_\d+\.\d+", accession, flags=re.I):
            raise WorkflowError(f"Unexpected assembly accession: {accession}")
    return record


def ebp_passes(metric: str, standard: str) -> bool:
    pattern = re.compile(r"^(\d+)\.([A-Za-z]|\d+)\.Q(\d+)$")
    observed = pattern.fullmatch(metric)
    required = pattern.fullmatch(standard)
    if observed is None or required is None:
        raise WorkflowError(
            f"Could not parse EBP metric/standard {metric!r} and {standard!r}"
        )
    observed_contig, observed_class, observed_qv = observed.groups()
    required_contig, required_class, required_qv = required.groups()
    if observed_class.isdigit() and required_class.isdigit():
        class_passes = int(observed_class) >= int(required_class)
    else:
        class_passes = observed_class.upper() == required_class.upper()
    return (
        int(observed_contig) >= int(required_contig)
        and class_passes
        and int(observed_qv) >= int(required_qv)
    )


def evaluate_reported_metrics(
    record: BenchmarkRecord, *, raise_on_failure: bool = True
) -> dict[str, Any]:
    ebp_ok = ebp_passes(record.ebp_metric, record.ebp_standard)
    kmer_ok = record.kmer_completeness > 90
    busco_field = (
        "complete" if record.busco_basis == "complete" else "single_copy"
    )
    busco_results = [
        {
            **asdict(metric),
            "basis": record.busco_basis,
            "passed": getattr(metric, busco_field) > 90,
        }
        for metric in record.busco
    ]
    busco_ok = all(item["passed"] for item in busco_results)
    failures = []
    if not ebp_ok or not kmer_ok or not busco_ok:
        if record.ebp_policy.failure:
            failures.append(record.ebp_policy.failure)
        if not ebp_ok:
            failures.append(
                f"EBP {record.ebp_metric} does not meet {record.ebp_standard}"
            )
        if not kmer_ok:
            failures.append(
                f"{record.kmer_subject} k-mer completeness "
                f"{record.kmer_completeness:g}% does not exceed 90%"
            )
        failures.extend(
            f"{item['label']} BUSCO C={item['complete']}, "
            f"S={item['single_copy']}, D={item['duplicated']}"
            for item in busco_results
            if not item["passed"]
        )
    error = (
        "This workflow submits passing Genome Notes only: " + "; ".join(failures)
    ) if failures else ""
    if error and raise_on_failure:
        raise WorkflowError(error)
    return {
        "ebp_passed": ebp_ok,
        "ebp_policy": asdict(record.ebp_policy),
        "kmer_completeness": record.kmer_completeness,
        "kmer_passed": kmer_ok,
        "busco_passed": busco_ok,
        "busco": busco_results,
        "error": error,
    }


def check_ncbi_assembly(accession: str, timeout: int) -> dict[str, Any]:
    expected = accession.upper()
    url = NCBI_ASSEMBLY_REPORT_URL.format(accession=expected)
    pattern = re.escape(expected) + (r"\.\d+" if "." not in expected else "")
    request = Request(url, headers={"User-Agent": "tol-genome-note-batch/1.0"})
    report = {
        "accession": accession,
        "url": url,
        "http_status": None,
        "record_type": "NCBI Datasets/assembly",
        "public": False,
    }
    try:
        with urlopen(request, timeout=timeout) as response:
            report["http_status"] = response.status
            payload = json.loads(response.read())
        rows = payload.get("reports", []) if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            raise ValueError("NCBI Datasets did not return an assembly report")
        for row in rows:
            if not isinstance(row, dict) or not re.fullmatch(pattern, str(row.get("accession", ""))):
                continue
            info = row.get("assembly_info")
            if (
                report["http_status"] == 200
                and isinstance(info, dict)
                and info.get("assembly_status") in ("current", "previous")
            ):
                return {**report, "public": True}
        report["error"] = "No public NCBI record for the requested assembly"
    except HTTPError as exc:
        report.update(http_status=exc.code, error=f"HTTP {exc.code}")
    except (OSError, http.client.HTTPException, ValueError) as exc:
        report["error"] = str(exc)
    return report


def check_public_accession(accession: str, timeout: int = 15) -> dict[str, Any]:
    portal_result = ""
    accession_field = ""
    requested_accession = accession.upper()
    expected_accession = requested_accession
    expected_version = ""
    browser_assembly_pattern = ""
    if re.fullmatch(r"GCA_\d+(?:\.\d+)?", expected_accession):
        portal_result, accession_field = "assembly", "assembly_accession"
        expected_accession, _, expected_version = expected_accession.partition(".")
        browser_assembly_pattern = re.escape(requested_accession)
        if not expected_version:
            browser_assembly_pattern += r"\.\d+"
    elif re.fullmatch(r"[EDS]RR\d+", expected_accession):
        portal_result, accession_field = "read_run", "run_accession"
    elif re.fullmatch(r"(?:PRJ[EDN][AB]\d+|[EDS]RP\d+)", expected_accession):
        portal_result, accession_field = "study", "study_accession"
    browser_accession = requested_accession if portal_result else accession
    browser_url = ENA_ACCESSION_URL.format(accession=quote(browser_accession, safe="._"))
    portal_url = ""
    if portal_result:
        fields = accession_field
        if portal_result == "assembly":
            fields += ",version,status"
        portal_url = ENA_PORTAL_REPORT_URL + "?" + urlencode({
            "accession": expected_accession,
            "result": portal_result,
            "fields": fields,
            "format": "json",
        })
    last_error = ""
    ncbi_report = None
    for attempt in range(3):
        # Try the Portal as the alternate route after the first Browser lookup.
        use_portal = bool(portal_url) and attempt == 1
        url = portal_url if use_portal else browser_url
        request = Request(url, headers={"User-Agent": "tol-genome-note-batch/1.0"})
        try:
            with urlopen(request, timeout=timeout) as response:
                body = response.read()
                if use_portal:
                    rows = json.loads(body)
                    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
                        raise ValueError("ENA Portal did not return a list of records")
                    matches = [
                        row for row in rows
                        if str(row.get(accession_field, "")).upper() == expected_accession
                        and (
                            portal_result != "assembly"
                            or (
                                str(row.get("status", "")).lower() == "public"
                                and (not expected_version or str(row.get("version", "")) == expected_version)
                            )
                        )
                    ]
                    present = bool(matches)
                    record_type = "ENA Portal/" + portal_result
                else:
                    root = ET.fromstring(body)
                    if browser_assembly_pattern:
                        present = any(
                            re.fullmatch(
                                browser_assembly_pattern, element.get("accession", "").upper()
                            )
                            for element in root.iter("ASSEMBLY")
                        )
                    else:
                        present = any(
                            element.get("accession", "").upper() == requested_accession
                            for element in root.iter()
                        )
                    record_type = root.tag
                public = response.status == 200 and present
                if not public and portal_url and attempt == 0:
                    continue
                return {
                    "accession": accession,
                    "url": url,
                    "http_status": response.status,
                    "record_type": record_type,
                    "public": public,
                }
        except HTTPError as exc:
            last_error = f"HTTP {exc.code}"
            if 400 <= exc.code < 500 and (use_portal or not portal_url):
                break
        except (OSError, http.client.HTTPException, ET.ParseError, ValueError) as exc:
            last_error = str(exc)
        if use_portal and portal_result == "assembly":
            ncbi_report = check_ncbi_assembly(accession, timeout)
            if ncbi_report["public"]:
                return ncbi_report
        if attempt < 2:
            time.sleep(0.5 * (attempt + 1))
    if ncbi_report is not None:
        last_error = f"ENA: {last_error}. NCBI Datasets: {ncbi_report['error']}"
    return {
        "accession": accession,
        "url": url,
        "http_status": None,
        "record_type": None,
        "public": False,
        "error": last_error,
    }


def check_public_records(record: BenchmarkRecord) -> list[dict[str, Any]]:
    accessions = [
        record.study_accession,
        *record.run_accessions,
        *record.assembly_accessions,
    ]
    results = []
    for index, accession in enumerate(accessions, 1):
        print(f"  Public accession {index}/{len(accessions)}: {accession}", flush=True)
        results.append(check_public_accession(accession))
    failures = [item for item in results if not item["public"]]
    if failures:
        detail = ", ".join(
            f"{item['accession']} ({item.get('error') or item.get('http_status')})"
            for item in failures
        )
        raise WorkflowError(f"Public accession check failed: {detail}")
    return results


def joined(values: list[str]) -> str:
    if len(values) == 1:
        return values[0]
    if len(values) == 2:
        return f"{values[0]} and {values[1]}"
    return ", ".join(values[:-1]) + f", and {values[-1]}"


def busco_prose(
    metrics: list[BuscoMetric], busco_basis: str
) -> tuple[str, str]:
    if len(metrics) != 1:
        raise WorkflowError(
            "Automated Benchmarking requires exactly one BUSCO result for the "
            "proposed reference assembly"
        )
    metric = metrics[0]
    details = (
        f"{metric.label}, which is proposed as the reference assembly for this "
        f"species, has {metric.complete:.1f}% complete BUSCOs "
        f"({metric.single_copy:.1f}% single-copy and "
        f"{metric.duplicated:.1f}% duplicated)."
    )
    if busco_basis == "complete":
        summary = (
            "It meets the plant-specific target of greater than 90% complete "
            "BUSCOs."
        )
    else:
        summary = (
            "It meets the target of greater than 90% complete and single-copy "
            "BUSCOs."
        )
    return details, summary


def render_benchmarking(record: BenchmarkRecord) -> str:
    # A blocked record must never produce an approved automated report.
    evaluate_reported_metrics(record)
    try:
        template = BENCHMARK_TEMPLATE.read_text(encoding="utf-8")
    except OSError as exc:
        raise WorkflowError(f"Could not read {BENCHMARK_TEMPLATE}: {exc}") from exc
    busco_details, busco_summary = busco_prose(
        record.busco, record.busco_basis
    )
    replacements = {
        "species": record.species,
        "tolid": record.tolid,
        "study_accession": record.study_accession,
        "run_accessions_clause": (
            "raw-read accession " if len(record.run_accessions) == 1 else "raw-read accessions "
        )
        + joined(record.run_accessions),
        "assembly_accessions_clause": (
            "assembly accession "
            if len(record.assembly_accessions) == 1
            else "assembly accessions "
        )
        + joined(record.assembly_accessions),
        "ebp_subject": (
            "The assembly" if record.ebp_standard == ULI_EBP_STANDARD else record.ebp_subject
        ),
        "ebp_metric": record.ebp_metric,
        "ebp_standard": record.ebp_standard,
        "ebp_standard_qualifier": (
            " for ultra-low input sequencing"
            if record.ebp_standard == ULI_EBP_STANDARD else ""
        ),
        "kmer_subject": record.kmer_subject,
        "kmer_verb": (
            "have"
            if record.kmer_subject.casefold().endswith("assemblies")
            else "has"
        ),
        "kmer_completeness": f"{record.kmer_completeness:g}",
        "busco_details": busco_details,
        "busco_metadata": (
            f"BUSCO software version: {record.busco[0].version or 'not reported'}; "
            f"lineage dataset: {record.busco[0].lineage or 'not reported'}."
        ),
        "busco_threshold_summary": busco_summary,
    }
    rendered = template
    for key, value in replacements.items():
        rendered = rendered.replace("{{" + key + "}}", escape(value, quote=False))
    leftovers = sorted(set(re.findall(r"\{\{[^{}]+\}\}", rendered)))
    if leftovers:
        raise WorkflowError(
            "Unresolved placeholders in benchmarking template: " + ", ".join(leftovers)
        )
    try:
        ET.fromstring(rendered)
    except ET.ParseError as exc:
        raise WorkflowError(f"Rendered benchmarking XML is not well formed: {exc}") from exc
    return rendered


def run_command(command: list[str], cwd: Path, log_path: Path) -> None:
    completed = subprocess.run(
        command,
        cwd=cwd,
        text=True,
        capture_output=True,
        check=False,
    )
    log_path.write_text(
        completed.stdout + ("\nSTDERR\n" + completed.stderr if completed.stderr else ""),
        encoding="utf-8",
    )
    if completed.returncode:
        tail = (completed.stderr or completed.stdout).strip().splitlines()[-8:]
        raise WorkflowError(
            f"Command failed ({completed.returncode}): {' '.join(command)}\n"
            + "\n".join(tail)
            + f"\nFull log: {log_path}"
        )


def collect_graphics(article_xml: Path, source_dir: Path) -> list[tuple[str, Path]]:
    try:
        root = ET.parse(article_xml).getroot()
    except (OSError, ET.ParseError) as exc:
        raise WorkflowError(f"Could not parse generated JATS {article_xml}: {exc}") from exc
    graphics: list[tuple[str, Path]] = []
    seen: set[str] = set()
    for element in root.iter():
        if element.tag.rsplit("}", 1)[-1] != "graphic":
            continue
        href = element.attrib.get(XLINK_HREF) or element.attrib.get("xlink:href")
        if not href or re.match(r"^(?:https?|ftp)://", href, flags=re.I):
            continue
        if Path(href).name != href:
            raise WorkflowError(
                f"Graphic reference must be a flat filename for submission: {href}"
            )
        if Path(href).suffix.lower() != ".gif":
            raise WorkflowError(
                f"Submission figures must be referenced as GIF files: {href}"
            )
        if href in seen:
            continue
        gif_path = source_dir / href
        if not gif_path.is_file():
            raise WorkflowError(f"Referenced GIF is missing: {gif_path}")

        stem = Path(href).stem
        tiff_candidates = [
            source_dir / f"{stem}{suffix}"
            for suffix in (".tif", ".tiff", ".TIF", ".TIFF")
        ]
        tiff_path = next((path for path in tiff_candidates if path.is_file()), None)
        if tiff_path is None:
            raise WorkflowError(
                f"Matching TIFF is missing for {href}; expected {stem}.tif "
                f"(or {stem}.tiff) in {source_dir}"
            )

        for path in (gif_path, tiff_path):
            if path.name in seen:
                continue
            seen.add(path.name)
            graphics.append((path.name, path))
    return graphics


def build_flat_zip(
    article_xml: Path, graphics: list[tuple[str, Path]], package_zip: Path
) -> None:
    entries = [(article_xml.name, article_xml), *graphics]
    names = [name for name, _ in entries]
    if len(names) != len(set(names)):
        raise WorkflowError(f"Duplicate flat ZIP names: {names}")
    with zipfile.ZipFile(
        package_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
    ) as archive:
        for name, path in entries:
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, path.read_bytes())
        corrupt = archive.testzip()
        if corrupt:
            raise WorkflowError(f"ZIP integrity failed at {corrupt}")


def post_file(
    endpoint: str,
    field_name: str,
    file_path: Path,
    timeout: int,
    username: str | None = None,
    password: str | None = None,
    content_type: str = "application/zip",
) -> tuple[int, dict[str, str], bytes]:
    parsed = urlsplit(endpoint)
    if parsed.scheme != "https" or not parsed.hostname:
        raise WorkflowError(f"Endpoint must be an https URL: {endpoint}")
    boundary = f"----tolgenomenote{uuid.uuid4().hex}"
    safe_name = file_path.name.replace('"', "")
    prefix = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{field_name}"; filename="{safe_name}"\r\n'
        f"Content-Type: {content_type}\r\n\r\n"
    ).encode("utf-8")
    suffix = f"\r\n--{boundary}--\r\n".encode("ascii")
    content_length = len(prefix) + file_path.stat().st_size + len(suffix)
    target = parsed.path or "/"
    if parsed.query:
        target += "?" + parsed.query
    connection = http.client.HTTPSConnection(parsed.hostname, parsed.port, timeout=timeout)
    try:
        connection.putrequest("POST", target)
        connection.putheader("Content-Type", f"multipart/form-data; boundary={boundary}")
        connection.putheader("Content-Length", str(content_length))
        connection.putheader("User-Agent", "tol-genome-note-batch/1.0")
        if username is not None and password is not None:
            token = base64.b64encode(f"{username}:{password}".encode("utf-8")).decode(
                "ascii"
            )
            connection.putheader("Authorization", f"Basic {token}")
        connection.endheaders()
        connection.send(prefix)
        with file_path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                connection.send(chunk)
        connection.send(suffix)
        response = connection.getresponse()
        body = response.read()
        headers = {key.lower(): value for key, value in response.getheaders()}
        return response.status, headers, body
    except (OSError, http.client.HTTPException) as exc:
        raise WorkflowError(f"POST to {endpoint} failed: {exc}") from exc
    finally:
        connection.close()


def local_dtd_resources(config: dict[str, Any]) -> tuple[Path, dict[str, Any], str]:
    """Require the complete, checksummed local schema before preparing a batch."""
    directory = Path(config["validation"].get(
        "jats4r_directory", ".deps/jats4r-validator"
    ))
    if not directory.is_absolute():
        directory = REPO_ROOT / directory
    schema_dir = directory / "jats/src/niso-jats/publishing/1.2"
    hint = "Run bin/gn-setup-dtd to install the local JATS 1.2 DTD files."
    try:
        manifest = json.loads((schema_dir / "gn-dtd-manifest.json").read_text())
        files = manifest["files"]
        if manifest["jats_version"] != "1.2" or not files:
            raise ValueError("missing JATS 1.2 schema inventory")
        for name, expected in files.items():
            path = (schema_dir / name).resolve()
            if not path.is_relative_to(schema_dir.resolve()):
                raise ValueError(f"invalid schema path: {name}")
            if sha256_file(path) != expected:
                raise ValueError(f"schema checksum mismatch: {name}")
        for required in ("JATS-journalpublishing1.dtd", "gn-catalog.xml"):
            if required not in files:
                raise ValueError(f"schema inventory is missing {required}")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise WorkflowError(f"Local DTD setup is missing or damaged: {exc}. {hint}") from exc
    executable = shutil.which("xmllint")
    if not executable:
        raise WorkflowError("Local DTD validation requires xmllint (libxml2) on PATH.")
    return schema_dir.resolve(), manifest, executable


def check_jats_doctype(article_xml: Path) -> None:
    """Read the real XML declaration, ignoring DOCTYPE text inside comments."""
    class HeaderRead(Exception):
        pass

    declaration: tuple[str, str | None, str | None, int] | None = None

    def doctype(name: str, system: str | None, public: str | None, internal: int):
        nonlocal declaration
        declaration = (name, system, public, internal)
        raise HeaderRead

    def root(*_args):
        raise HeaderRead

    parser = expat.ParserCreate()
    parser.StartDoctypeDeclHandler = doctype
    parser.StartElementHandler = root
    try:
        with article_xml.open("rb") as handle:
            parser.ParseFile(handle)
    except HeaderRead:
        pass
    except expat.ExpatError as exc:
        raise WorkflowError(f"Malformed XML header: {exc}") from exc
    if declaration is None:
        raise WorkflowError("JATS DTD validation requires a DOCTYPE declaration.")
    name, system, public, internal = declaration
    if name != "article" or public != JATS_DTD_PUBLIC_ID or system not in JATS_DTD_SYSTEM_IDS:
        raise WorkflowError("Unsupported DOCTYPE: expected JATS Journal Publishing 1.2 (MathML 2).")
    if internal:
        raise WorkflowError("Internal DTD subsets are not supported; use the unmodified JATS 1.2 DTD.")


def validate_dtd(article_xml: Path, config: dict[str, Any], output: Path) -> dict[str, Any]:
    schema_dir, manifest, executable = local_dtd_resources(config)
    timeout = int(config["validation"].get("timeout_seconds", 180))
    report = {
        "generated_at": utc_now(),
        "mode": "local",
        "validator": "xmllint",
        "validator_executable": executable,
        "schema_directory": str(schema_dir),
        "schema_provenance": manifest,
        "xml": str(article_xml.resolve()),
        "xml_sha256": sha256_file(article_xml),
        "exit_code": None,
        "passed": False,
        "errors": [],
    }
    try:
        check_jats_doctype(article_xml)
        environment = os.environ.copy()
        environment["XML_CATALOG_FILES"] = (schema_dir / "gn-catalog.xml").as_uri()
        completed = subprocess.run(
            [executable, "--nonet", "--noout", "--valid", str(article_xml.resolve())],
            env=environment, capture_output=True, text=True, timeout=timeout, check=False,
        )
        report["exit_code"] = completed.returncode
        report["diagnostics"] = completed.stdout + completed.stderr
        if completed.returncode:
            report["errors"] = [completed.stderr.strip() or completed.stdout.strip()
                                or f"xmllint exited with status {completed.returncode}"]
        else:
            report["passed"] = True
    except (WorkflowError, OSError, subprocess.TimeoutExpired) as exc:
        report["errors"] = [str(exc)]
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if not report["passed"]:
        raise WorkflowError(
            f"Local JATS DTD validation failed: {report['errors'][0]}\nSee {output}"
        )
    return report


def prepare_note(
    note_dir: Path,
    batch_output: Path,
    config: dict[str, Any],
    check_public: bool,
    gateway_area: str,
) -> PreparedNote:
    context_path, context = load_note_context(note_dir)
    record = build_record(context, load_overrides(note_dir))
    markdown = select_markdown(note_dir, record.tolid)
    validate_personal_author_emails(
        markdown, f"{note_dir.name} ({record.tolid})"
    )
    validate_corresponding_author(markdown, f"{note_dir.name} ({record.tolid})")
    output_dir = batch_output / record.tolid
    output_dir.mkdir(parents=True, exist_ok=True)
    benchmark_xml = output_dir / f"{record.tolid}.benchmarking.xml"
    benchmark_json = output_dir / f"{record.tolid}.benchmarking.json"
    article_xml = output_dir / f"{record.tolid}.xml"
    package_zip = output_dir / f"{record.tolid}.zip"
    preflight_json = output_dir / f"{record.tolid}.preflight.json"
    dtd_json = output_dir / f"{record.tolid}.dtd-validation.json"

    metric_report = evaluate_reported_metrics(record, raise_on_failure=False)
    benchmark_report = {
        "generated_at": utc_now(),
        "gateway_area": gateway_area,
        "source_markdown": str(markdown.resolve()),
        "source_context": str(context_path.resolve()),
        "template": str(BENCHMARK_TEMPLATE.resolve()),
        "template_sha256": sha256_file(BENCHMARK_TEMPLATE),
        "record": {
            **asdict(record),
            "busco": [asdict(metric) for metric in record.busco],
        },
        "reported_metric_checks": metric_report,
        "public_accession_checks": [],
        "all_four_checks_passed": False,
    }
    benchmark_json.write_text(
        json.dumps(benchmark_report, indent=2) + "\n", encoding="utf-8"
    )
    if metric_report["error"]:
        raise WorkflowError(metric_report["error"])
    public_report = check_public_records(record) if check_public else []
    benchmark_report.update(
        public_accession_checks=public_report,
        all_four_checks_passed=bool(check_public),
    )
    benchmark_json.write_text(
        json.dumps(benchmark_report, indent=2) + "\n", encoding="utf-8"
    )
    benchmark_xml.write_text(render_benchmarking(record), encoding="utf-8")

    run_command(
        [
            str(GN_JATS),
            str(markdown),
            str(article_xml),
            str(benchmark_xml),
            gateway_area,
        ],
        note_dir,
        output_dir / "jats-build.log",
    )
    expected_gateway_comment = f"<!-- Gateway area: {gateway_area} -->"
    article_text = article_xml.read_text(encoding="utf-8")
    if article_text.count(expected_gateway_comment) != 1:
        raise WorkflowError(
            f"Generated JATS does not contain exactly one expected gateway-area "
            f"comment: {expected_gateway_comment}"
        )
    graphics = collect_graphics(article_xml, note_dir)
    build_flat_zip(article_xml, graphics, package_zip)
    run_command(
        [
            str(GN_JATS_VALIDATE),
            str(article_xml),
            str(package_zip),
            "--json-out",
            str(preflight_json),
        ],
        note_dir,
        output_dir / "package-preflight.log",
    )
    profile_report = json.loads(preflight_json.read_text(encoding="utf-8"))
    validate_dtd(article_xml, config, dtd_json)
    return PreparedNote(
        source_dir=note_dir,
        markdown=markdown,
        context_json=context_path,
        record=record,
        gateway_area=gateway_area,
        output_dir=output_dir,
        benchmark_xml=benchmark_xml,
        benchmark_json=benchmark_json,
        article_xml=article_xml,
        package_zip=package_zip,
        preflight_json=preflight_json,
        dtd_json=dtd_json,
        profile_report=profile_report,
    )


class Tracker:
    def __init__(self, config: dict[str, Any]):
        tracker_config = config["tracker"]
        if not tracker_config.get("enabled", True):
            raise WorkflowError(
                "Tracker is disabled. Live submission requires result tracking."
            )
        credentials_env = str(tracker_config.get("credentials_env", ""))
        credentials = os.environ.get(credentials_env)
        if not credentials:
            raise WorkflowError(
                f"Set {credentials_env} to the Google service-account JSON path "
                "before live submission"
            )
        try:
            import gspread
            from gspread.exceptions import WorksheetNotFound
        except ImportError as exc:
            raise WorkflowError("gspread is required for live tracker updates") from exc
        try:
            client = gspread.service_account(filename=credentials)
            spreadsheet_id = tracker_config.get("spreadsheet_id")
            if spreadsheet_id:
                spreadsheet = client.open_by_key(str(spreadsheet_id))
            else:
                spreadsheet = client.open(str(tracker_config["spreadsheet_title"]))
            title = str(tracker_config["worksheet_title"])
            try:
                worksheet = spreadsheet.worksheet(title)
            except WorksheetNotFound:
                worksheet = spreadsheet.add_worksheet(
                    title=title, rows=1000, cols=len(TRACKER_HEADERS)
                )
                worksheet.update([TRACKER_HEADERS], range_name="A1")
            headers = worksheet.row_values(1)
            if not headers:
                worksheet.update([TRACKER_HEADERS], range_name="A1")
                headers = TRACKER_HEADERS
            missing = [header for header in TRACKER_HEADERS if header not in headers]
            if missing:
                headers = [*headers, *missing]
                worksheet.resize(cols=len(headers))
                worksheet.update([headers], range_name="A1")
        except WorkflowError:
            raise
        except Exception as exc:
            raise WorkflowError(f"Could not open submission tracker: {exc}") from exc
        self.worksheet = worksheet
        self.headers = headers

    def write(self, receipt: dict[str, Any], receipt_path: Path) -> None:
        response_json = json.dumps(receipt.get("response", {}), separators=(",", ":"))
        values = {
            "attempt_id": receipt["attempt_id"],
            "submitted_at_utc": receipt["submitted_at_utc"],
            "batch": receipt["batch"],
            "gateway_area": receipt.get("gateway_area", ""),
            "tolid": receipt["tolid"],
            "species": receipt["species"],
            "bioproject": receipt["bioproject"],
            "assembly_accessions": "; ".join(receipt["assembly_accessions"]),
            "endpoint": receipt["endpoint"],
            "http_status": receipt["http_status"],
            "outcome": receipt["outcome"],
            "article_id": receipt.get("article_id", ""),
            "version_id": receipt.get("version_id", ""),
            "package_sha256": receipt["package_sha256"],
            "xml_sha256": receipt["xml_sha256"],
            "profile_id": receipt["profile_id"],
            "profile_version": receipt["profile_version"],
            "profile_sha256": receipt["profile_sha256"],
            "response_json": response_json[:20000],
            "local_receipt": str(receipt_path.resolve()),
        }
        row = [values.get(header, "") for header in self.headers]
        try:
            attempt_ids = self.worksheet.col_values(
                self.headers.index("attempt_id") + 1
            )
            if receipt["attempt_id"] in attempt_ids:
                row_number = attempt_ids.index(receipt["attempt_id"]) + 1
                self.worksheet.update(
                    [row], range_name=f"A{row_number}", value_input_option="RAW"
                )
            else:
                self.worksheet.append_row(row, value_input_option="RAW")
        except Exception as exc:
            raise WorkflowError(
                f"API receipt is local but tracker update failed: {exc}"
            ) from exc


def parse_response(body: bytes) -> dict[str, Any]:
    text = body.decode("utf-8", errors="replace")
    try:
        value = json.loads(text)
        return value if isinstance(value, dict) else {"value": value}
    except json.JSONDecodeError:
        return {"raw": text[:20000]}


def submit_note(
    prepared: PreparedNote,
    batch_name: str,
    config: dict[str, Any],
    password: str,
) -> tuple[dict[str, Any], Path]:
    # Validate the bytes about to be uploaded, even if an older report passed.
    # Keep failures outside the transport try: no request or API receipt exists yet.
    run_command(
        [
            str(GN_JATS_VALIDATE),
            str(prepared.article_xml),
            str(prepared.package_zip),
            "--json-out",
            str(prepared.preflight_json),
        ],
        prepared.source_dir,
        prepared.output_dir / "pre-submit-preflight.log",
    )
    prepared.profile_report = json.loads(
        prepared.preflight_json.read_text(encoding="utf-8")
    )
    api = config["api"]
    endpoint = str(api["endpoint"])
    username = str(api["username"])
    transport_error = None
    try:
        status, _, body = post_file(
            endpoint,
            "zipFile",
            prepared.package_zip,
            int(api.get("timeout_seconds", 180)),
            username=username,
            password=password,
        )
        response = parse_response(body)
    except WorkflowError as exc:
        status = None
        response = {"transport_error": str(exc)}
        transport_error = str(exc)
    article_id = response.get("article")
    version_id = response.get("versionId")
    accepted = (
        status is not None
        and 200 <= status < 300
        and article_id is not None
        and version_id is not None
    )
    attempt_id = f"{compact_timestamp()}-{prepared.record.tolid}-{uuid.uuid4().hex[:8]}"
    receipt = {
        "attempt_id": attempt_id,
        "submitted_at_utc": utc_now(),
        "batch": batch_name,
        "gateway_area": prepared.gateway_area,
        "tolid": prepared.record.tolid,
        "species": prepared.record.species,
        "bioproject": prepared.record.study_accession,
        "assembly_accessions": prepared.record.assembly_accessions,
        "endpoint": endpoint,
        "auth_username": username,
        "http_status": status,
        "outcome": (
            "unknown_transport_error"
            if transport_error
            else ("accepted" if accepted else "rejected")
        ),
        "article_id": article_id,
        "version_id": version_id,
        "response": response,
        "package": str(prepared.package_zip.resolve()),
        "package_sha256": sha256_file(prepared.package_zip),
        "xml": str(prepared.article_xml.resolve()),
        "xml_sha256": sha256_file(prepared.article_xml),
        "profile_id": prepared.profile_report["profile_id"],
        "profile_version": prepared.profile_report["profile_version"],
        "profile_sha256": prepared.profile_report["profile_sha256"],
        "authorization_header_retained": False,
    }
    receipt_dir = prepared.output_dir / "receipts"
    receipt_dir.mkdir(exist_ok=True)
    receipt_path = receipt_dir / f"{attempt_id}.json"
    receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return receipt, receipt_path


def load_receipts(output_dir: Path) -> list[tuple[Path, dict[str, Any]]]:
    receipts: list[tuple[Path, dict[str, Any]]] = []
    for path in sorted((output_dir / "receipts").glob("*.json")):
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        receipts.append((path, value))
    return receipts


def write_summary(path: Path, rows: list[dict[str, Any]]) -> None:
    headers = [
        "tolid",
        "species",
        "gateway_area",
        "status",
        "http_status",
        "article_id",
        "version_id",
        "package",
        "receipt",
        "message",
    ]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Benchmark, build, validate, optionally submit, and track every "
            "Genome Note in a batch folder."
        )
    )
    parser.add_argument("batch", type=Path, help="Batch folder")
    parser.add_argument(
        "--config", type=Path, default=DEFAULT_CONFIG, help="Batch TOML config"
    )
    parser.add_argument(
        "--submit",
        action="store_true",
        help="Submit validated packages to the configured live endpoint",
    )
    parser.add_argument(
        "--resubmit",
        action="store_true",
        help="Allow a new submission when an accepted receipt already exists",
    )
    parser.add_argument(
        "--skip-public-checks",
        action="store_true",
        help="Development only: build without querying ENA; cannot be used with --submit",
    )
    return parser.parse_args(argv)


def obtain_api_password(password_env: str) -> str:
    """Read the API password without retaining it when an env var is absent."""
    password = os.environ.get(password_env)
    if password:
        return password
    if not sys.stdin.isatty():
        raise WorkflowError(
            f"set {password_env}, or run this command in a Terminal to enter "
            "the WOR password securely"
        )
    while True:
        try:
            password = getpass.getpass("WOR API password (input hidden): ")
            confirmation = getpass.getpass("Enter the same password again: ")
        except (EOFError, KeyboardInterrupt) as exc:
            raise WorkflowError("WOR password entry was cancelled") from exc
        if not password:
            print("Password cannot be empty; please try again.", file=sys.stderr)
            continue
        if password == confirmation:
            return password
        print("Passwords did not match; please try again.", file=sys.stderr)


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    if args.submit and args.skip_public_checks:
        print("--submit cannot be combined with --skip-public-checks", file=sys.stderr)
        return 2
    try:
        config = load_config(args.config.resolve())
        batch_dir = args.batch.resolve()
        batch_settings = load_batch_settings(batch_dir)
        note_dirs = discover_note_dirs(batch_dir)
        local_dtd_resources(config)
    except WorkflowError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    batch_output = batch_dir / "_wor_output"
    batch_output.mkdir(exist_ok=True)
    print(f"Batch: {batch_dir}")
    print(f"Notes found: {len(note_dirs)}")
    print(f"Gateway area: {batch_settings['gateway_area']}")
    print(f"Mode: {'LIVE SUBMISSION' if args.submit else 'build and validate only'}")

    prepared_notes: list[PreparedNote] = []
    summary_rows: list[dict[str, Any]] = []
    prepare_failed = False
    for note_dir in note_dirs:
        print(f"\n[{note_dir.name}] benchmarking, JATS, package, validation")
        try:
            prepared = prepare_note(
                note_dir,
                batch_output,
                config,
                check_public=not args.skip_public_checks,
                gateway_area=batch_settings["gateway_area"],
            )
            prepared_notes.append(prepared)
            summary_rows.append(
                {
                    "tolid": prepared.record.tolid,
                    "species": prepared.record.species,
                    "gateway_area": prepared.gateway_area,
                    "status": "validated",
                    "package": str(prepared.package_zip),
                }
            )
            print(f"  PASS {prepared.package_zip}")
        except (WorkflowError, OSError, json.JSONDecodeError) as exc:
            prepare_failed = True
            summary_rows.append(
                {
                    "tolid": note_dir.name,
                    "species": "",
                    "gateway_area": batch_settings["gateway_area"],
                    "status": "failed",
                    "message": str(exc),
                }
            )
            print(f"  FAIL {exc}", file=sys.stderr)

    summary_path = batch_output / "batch_results.csv"
    if prepare_failed:
        write_summary(summary_path, summary_rows)
        print(
            f"\nNo submissions were sent because at least one note failed. See {summary_path}",
            file=sys.stderr,
        )
        return 1
    if not args.submit:
        write_summary(summary_path, summary_rows)
        print(f"\nAll notes validated. Nothing was submitted. Summary: {summary_path}")
        print("Re-run with --submit when you are ready for live submission.")
        return 0

    password_env = str(config["api"].get("password_env", "WOR_API_PASSWORD"))
    try:
        password = obtain_api_password(password_env)
    except WorkflowError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    try:
        tracker = Tracker(config)
    except WorkflowError as exc:
        print(f"ERROR: tracker preflight failed; nothing submitted: {exc}", file=sys.stderr)
        return 1

    any_failed = False
    for index, prepared in enumerate(prepared_notes):
        row = summary_rows[index]
        prior_receipts = load_receipts(prepared.output_dir)
        existing = [
            item for item in prior_receipts if item[1].get("outcome") == "accepted"
        ]
        uncertain = [
            item
            for item in prior_receipts
            if item[1].get("outcome") == "unknown_transport_error"
        ]
        current_hash = sha256_file(prepared.package_zip)
        if uncertain and not args.resubmit:
            any_failed = True
            receipt_path, _ = uncertain[-1]
            row.update(
                status="blocked",
                receipt=str(receipt_path),
                message=(
                    "A prior request lost its response, so acceptance is uncertain. "
                    "Check WOR before using --resubmit."
                ),
            )
            print(
                f"[{prepared.record.tolid}] BLOCKED prior API outcome is uncertain"
            )
            continue
        if existing and not args.resubmit:
            matching = [
                item for item in existing if item[1].get("package_sha256") == current_hash
            ]
            if not matching:
                any_failed = True
                row.update(
                    status="blocked",
                    message=(
                        "An accepted receipt exists for a different package. Review the "
                        "change and use --resubmit only if a new version is intended."
                    ),
                )
                print(f"[{prepared.record.tolid}] BLOCKED accepted prior package differs")
                continue
            receipt_path, receipt = matching[-1]
            try:
                tracker.write(receipt, receipt_path)
                row.update(
                    status="already_submitted",
                    http_status=receipt.get("http_status", ""),
                    article_id=receipt.get("article_id", ""),
                    version_id=receipt.get("version_id", ""),
                    receipt=str(receipt_path),
                )
                print(f"[{prepared.record.tolid}] already accepted; tracker synchronized")
            except WorkflowError as exc:
                any_failed = True
                row.update(status="tracker_failed", message=str(exc), receipt=str(receipt_path))
                print(f"[{prepared.record.tolid}] {exc}", file=sys.stderr)
            continue

        print(f"[{prepared.record.tolid}] submitting to {config['api']['endpoint']}")
        try:
            receipt, receipt_path = submit_note(
                prepared, batch_dir.name, config, password
            )
            row.update(
                status=receipt["outcome"],
                http_status=receipt["http_status"],
                article_id=receipt.get("article_id", ""),
                version_id=receipt.get("version_id", ""),
                receipt=str(receipt_path),
            )
        except WorkflowError as exc:
            any_failed = True
            row.update(status="failed", message=str(exc))
            print(f"  FAIL {exc}", file=sys.stderr)
            continue
        try:
            tracker.write(receipt, receipt_path)
        except WorkflowError as exc:
            any_failed = True
            row.update(status="tracker_failed", message=str(exc))
            print(f"  {exc}", file=sys.stderr)
        if receipt["outcome"] != "accepted":
            any_failed = True
        print(
            f"  {receipt['outcome'].upper()} HTTP {receipt['http_status']} "
            f"article={receipt.get('article_id')} version={receipt.get('version_id')}"
        )

    write_summary(summary_path, summary_rows)
    print(f"\nBatch results: {summary_path}")
    return 1 if any_failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
