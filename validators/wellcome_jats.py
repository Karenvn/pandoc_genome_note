#!/usr/bin/env python3
"""Validate the Wellcome Open Research Genome Notes importer contract."""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import re
import sys
import zipfile
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable
from xml.etree import ElementTree as ET


VALIDATOR_VERSION = "1.4.8"
REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PROFILE = (
    REPO_ROOT / "profiles" / "wellcome-genome-notes" / "1.4.8.json"
)
XLINK_HREF = "{http://www.w3.org/1999/xlink}href"
EMAIL_PATTERN = re.compile(
    r"^[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+"
    r"(?:\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*@"
    r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+"
    r"[A-Za-z](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$"
)
STANDARD_FUNDER_ROLE_STATEMENT = (
    "The funders had no role in study design, data collection and analysis, "
    "decision to publish, or preparation of the manuscript."
)


@dataclass
class Finding:
    severity: str
    code: str
    message: str
    line: int | None = None


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def line_number(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def direct_children(parent: ET.Element | None, name: str) -> list[ET.Element]:
    if parent is None:
        return []
    return [child for child in parent if local_name(child.tag) == name]


def first_child(parent: ET.Element | None, name: str) -> ET.Element | None:
    children = direct_children(parent, name)
    return children[0] if children else None


def element_text(element: ET.Element | None) -> str:
    if element is None:
        return ""
    return "".join(element.itertext()).strip()


def descendants(parent: ET.Element | None, name: str) -> list[ET.Element]:
    if parent is None:
        return []
    return [elem for elem in parent.iter() if local_name(elem.tag) == name]


def add_regex_findings(
    findings: list[Finding],
    text: str,
    pattern: str,
    code: str,
    message: str | Callable[[re.Match[str]], str],
    severity: str = "ERROR",
    flags: int = 0,
) -> None:
    regex = re.compile(pattern, flags)
    for match in regex.finditer(text):
        rendered = message(match) if callable(message) else message
        findings.append(
            Finding(
                severity=severity,
                code=code,
                message=rendered,
                line=line_number(text, match.start()),
            )
        )


def check_single_line_elements(
    findings: list[Finding], xml_text: str, element_names: Iterable[str]
) -> None:
    for tag in element_names:
        pattern = re.compile(
            rf"<{re.escape(tag)}\b[^>]*>(.*?)</{re.escape(tag)}>", flags=re.S
        )
        for match in pattern.finditer(xml_text):
            content = match.group(1)
            newline = re.search(r"\r?\n", content)
            if newline is None:
                continue
            findings.append(
                Finding(
                    "ERROR",
                    "profile-author-line-break",
                    f"Found a physical line break inside <{tag}>; author fields must "
                    "remain on one XML line",
                    line=line_number(xml_text, match.start(1) + newline.start()),
                )
            )


def check_well_formed(xml_text: str, findings: list[Finding]) -> ET.Element | None:
    try:
        return ET.fromstring(xml_text)
    except ET.ParseError as exc:
        findings.append(Finding("ERROR", "xml-parse", f"XML parse error: {exc}"))
        return None


def check_duplicate_ids(xml_text: str, findings: list[Finding]) -> None:
    seen: dict[str, int] = {}
    for match in re.finditer(r'\bid="([^"]+)"', xml_text):
        value = match.group(1)
        if value in seen:
            findings.append(
                Finding(
                    "ERROR",
                    "duplicate-id",
                    f'Duplicate XML id "{value}"',
                    line=line_number(xml_text, match.start()),
                )
            )
        else:
            seen[value] = match.start()


def compare_required_element(
    findings: list[Finding],
    parent: ET.Element | None,
    name: str,
    expected_text: str,
    expected_attributes: dict[str, str],
    code: str,
) -> None:
    elements = direct_children(parent, name)
    if len(elements) != 1:
        findings.append(
            Finding("ERROR", code, f"Expected exactly one <{name}>; found {len(elements)}")
        )
        return
    element = elements[0]
    if element_text(element) != expected_text or element.attrib != expected_attributes:
        findings.append(
            Finding(
                "ERROR",
                code,
                f"Expected <{name}> text {expected_text!r} and attributes "
                f"{expected_attributes}; found text {element_text(element)!r} and "
                f"attributes {element.attrib}",
            )
        )


def category_structure(categories: ET.Element) -> list[dict[str, object]]:
    result: list[dict[str, object]] = []
    for group in direct_children(categories, "subj-group"):
        subjects = []
        for subject in direct_children(group, "subject"):
            subjects.append(
                {
                    "attributes": dict(subject.attrib),
                    "text": element_text(subject),
                }
            )
        result.append({"attributes": dict(group.attrib), "subjects": subjects})
    return result


def custom_meta_values(parent: ET.Element | None) -> dict[str, list[str]]:
    values: dict[str, list[str]] = collections.defaultdict(list)
    for item in descendants(parent, "custom-meta"):
        name = element_text(first_child(item, "meta-name"))
        value = element_text(first_child(item, "meta-value"))
        if name:
            values[name].append(value)
    return dict(values)


def check_custom_meta(
    findings: list[Finding],
    parent: ET.Element | None,
    required: dict[str, str],
    code: str,
) -> None:
    actual = custom_meta_values(parent)
    for name, expected in required.items():
        if actual.get(name) != [expected]:
            findings.append(
                Finding(
                    "ERROR",
                    code,
                    f"Expected exactly one custom meta {name}={expected!r}; "
                    f"found {actual.get(name, [])}",
                )
            )


def check_gateway_area_comment(
    findings: list[Finding], xml_text: str, profile: dict[str, object]
) -> None:
    if not profile.get("gateway_area_comment_required"):
        return
    blocks = re.findall(
        r"<custom-meta\b[^>]*>\s*"
        r"<meta-name>\s*gateway\s*</meta-name>\s*"
        r"<meta-value>\s*treeoflife\s*</meta-value>\s*"
        r"(.*?)</custom-meta>",
        xml_text,
        flags=re.S,
    )
    if len(blocks) != 1:
        findings.append(
            Finding(
                "ERROR",
                "profile-gateway-area",
                "Expected exactly one treeoflife gateway custom-meta block "
                "with a gateway-area comment",
            )
        )
        return
    comments = re.findall(r"<!--\s*Gateway area:\s*(.*?)\s*-->", blocks[0], flags=re.S)
    if len(comments) != 1 or not comments[0].strip():
        findings.append(
            Finding(
                "ERROR",
                "profile-gateway-area",
                "The treeoflife gateway metadata must contain exactly one non-empty "
                "comment in the form <!-- Gateway area: Project name -->",
            )
        )


def check_submitter(
    findings: list[Finding], article_meta: ET.Element, profile: dict[str, object]
) -> None:
    expected = profile["submitter"]
    submitters = [
        contrib
        for group in direct_children(article_meta, "contrib-group")
        for contrib in direct_children(group, "contrib")
        if contrib.attrib.get("contrib-type") == "submitter"
    ]
    if len(submitters) != 1:
        findings.append(
            Finding(
                "ERROR",
                "profile-submitter",
                f"Expected exactly one submitter contributor; found {len(submitters)}",
            )
        )
        return
    submitter = submitters[0]
    name = first_child(submitter, "name")
    actual = {
        "surname": element_text(first_child(name, "surname")),
        "given_names": element_text(first_child(name, "given-names")),
        "email": element_text(first_child(submitter, "email")),
    }
    if actual != expected:
        findings.append(
            Finding(
                "ERROR",
                "profile-submitter",
                f"Submitter must match the profile exactly; expected {expected}, found {actual}",
            )
        )


def main_article_authors(article_meta: ET.Element) -> list[ET.Element]:
    return [
        contrib
        for group in direct_children(article_meta, "contrib-group")
        for contrib in direct_children(group, "contrib")
        if contrib.attrib.get("contrib-type") == "author"
    ]


def check_author_contributors(findings: list[Finding], article_meta: ET.Element) -> None:
    for contrib in main_article_authors(article_meta):
        names = direct_children(contrib, "name")
        collabs = direct_children(contrib, "collab")
        if (len(names), len(collabs)) not in ((1, 0), (0, 1)):
            findings.append(
                Finding(
                    "ERROR",
                    "profile-author-name",
                    "Each author contributor must contain exactly one <name> or one "
                    "<collab>, but not both",
                )
            )


def check_corresponding_authors(
    findings: list[Finding], article_meta: ET.Element, profile: dict[str, object]
) -> None:
    requirement = profile["author"].get("corresponding")
    if not requirement:
        return

    authors = main_article_authors(article_meta)
    allow_collective = requirement.get("allow_collective", False)
    name_requirement = (
        "a non-empty personal <name> or collective <collab>"
        if allow_collective
        else "a non-empty personal <name>, not a collective author"
    )
    author_kind = "personal or collective" if allow_collective else "personal"
    excluded = "Submitters and reviewer contributors" if allow_collective else (
        "Submitters, collective authors and reviewer contributors"
    )
    valid_corresponding_count = 0
    for index, author in enumerate(authors, 1):
        marker = author.attrib.get("corresp")
        if marker is not None and marker not in requirement["allowed_corresp_values"]:
            findings.append(
                Finding(
                    "ERROR",
                    "profile-corresponding-author-marker",
                    f"Main article author #{index} has corresp={marker!r}; "
                    'use corresp="yes" for a corresponding author or "no" otherwise',
                )
            )
        if marker != "yes":
            continue

        names = direct_children(author, "name")
        personal_name = (
            len(names) == 1
            and not direct_children(author, "collab")
            and any(
                element_text(first_child(names[0], field))
                for field in ("surname", "given-names")
            )
        )
        collabs = direct_children(author, "collab")
        collective_name = (
            allow_collective
            and len(collabs) == 1
            and not names
            and bool(element_text(collabs[0]))
        )
        valid_name = personal_name or collective_name
        if not valid_name:
            findings.append(
                Finding(
                    "ERROR",
                    "profile-corresponding-author-name",
                    f"Main article author #{index} marked corresp=\"yes\" must "
                    f"contain {name_requirement}",
                )
            )

        emails = direct_children(author, "email")
        valid_email = bool(emails) and all(
            not list(email) and EMAIL_PATTERN.fullmatch("".join(email.itertext()))
            for email in emails
        )
        if not valid_email:
            findings.append(
                Finding(
                    "ERROR",
                    "profile-corresponding-author-email",
                    f"Main article author #{index} marked corresp=\"yes\" must "
                    "contain a direct, non-empty <email> with a plausible "
                    "local@domain address and no whitespace",
                )
            )
        if valid_name and valid_email:
            valid_corresponding_count += 1

    minimum = requirement["minimum_count"]
    if valid_corresponding_count < minimum:
        findings.append(
            Finding(
                "ERROR",
                "profile-corresponding-author-missing",
                f"Expected at least {minimum} main article {author_kind} author with "
                'corresp="yes" and a direct plausible email; found '
                f"{valid_corresponding_count}. {excluded} "
                "do not satisfy this requirement",
            )
        )


def check_funding_statement(
    findings: list[Finding], article_meta: ET.Element, profile: dict[str, object]
) -> None:
    """Preserve the publisher's plain grant text and separate italic disclaimer."""
    requirement = profile.get("funding")
    if not requirement:
        return

    groups = direct_children(article_meta, "funding-group")
    statements = direct_children(groups[0], "funding-statement") if len(groups) == 1 else []
    if (
        len(groups) != 1
        or len(statements) not in (1, 2)
        or len(descendants(article_meta, "funding-statement")) != len(statements)
    ):
        findings.append(
            Finding(
                "ERROR",
                "profile-funding-statement-count",
                "Expected one <funding-group> with one grant statement and, when "
                "applicable, a separate italic funder-role statement, as required "
                "by the publisher's NewTemplate.xml",
            )
        )
        return

    def normalise(statement: ET.Element) -> str:
        return " ".join(element_text(statement).split())

    role_text = STANDARD_FUNDER_ROLE_STATEMENT.rstrip(".").casefold()
    roles = [s for s in statements if normalise(s).rstrip(".").casefold() == role_text]
    grants = [s for s in statements if s not in roles]
    if len(grants) != 1 or not normalise(grants[0]):
        findings.append(
            Finding(
                "ERROR",
                "profile-funding-statement-missing-grants",
                "The funding statement must contain the grant narrative; "
                "the funder-role sentence alone is not a grant statement",
            )
        )
        return

    text = normalise(grants[0])
    if role_text in text.casefold():
        findings.append(
            Finding(
                "ERROR",
                "profile-funding-role-separate",
                "The publisher requires the funder-role sentence in its own "
                "<funding-statement>, not appended to the grant narrative",
            )
        )

    if roles:
        role = roles[0]
        children = list(role)
        if statements[0] is not grants[0] or statements[-1] is not role:
            findings.append(
                Finding(
                    "ERROR",
                    "profile-funding-statement-order",
                    "The grant narrative must precede the separate funder-role statement",
                )
            )
        if not (
            len(roles) == 1
            and len(children) == 1
            and local_name(children[0].tag) == "italic"
            and not list(children[0])
            and not (role.text or "").strip()
            and not (children[0].tail or "").strip()
            and normalise(children[0]) == STANDARD_FUNDER_ROLE_STATEMENT
        ):
            findings.append(
                Finding(
                    "ERROR",
                    "profile-funding-role-formatting",
                    "The separate funder-role sentence must be wrapped in one "
                    "<italic> element, matching the publisher's NewTemplate.xml",
                )
            )

    if requirement.get("require_award_ids_in_statement"):
        for award_id in sorted(
            {element_text(award) for award in descendants(groups[0], "award-id")}
            - {""}
        ):
            if not re.search(
                rf"(?<![A-Za-z0-9]){re.escape(award_id)}(?![A-Za-z0-9])", text
            ):
                findings.append(
                    Finding(
                        "ERROR",
                        "profile-funding-award-missing",
                        f"Award {award_id!r} is present in the structured funding "
                        "metadata but absent from the grant statement",
                    )
                )


def check_funding_statement_plain_text(
    findings: list[Finding], article_meta: ET.Element
) -> None:
    """Reject importer-unsafe inline markup in author-supplied grant text."""
    for statement in descendants(article_meta, "funding-statement"):
        nested = [element for element in statement.iter() if element is not statement]
        if not nested:
            continue

        # The publisher explicitly requires an italic, separate disclaimer.
        # Preserve that exception while keeping the separate author-supplied
        # grant narrative free of inline tags.
        if (
            element_text(statement) == STANDARD_FUNDER_ROLE_STATEMENT
            and len(nested) == 1
            and local_name(nested[0].tag) == "italic"
        ):
            continue

        tags = ", ".join(sorted({f"<{local_name(element.tag)}>" for element in nested}))
        findings.append(
            Finding(
                "ERROR",
                "profile-funding-statement-formatting",
                "Author-supplied <funding-statement> must be plain text because "
                "the journal importer truncates formatted content; remove inline "
                f"markup including {tags}",
            )
        )


def check_credit_roles(
    findings: list[Finding], article_meta: ET.Element, profile: dict[str, object]
) -> None:
    credit = profile["credit"]
    expected_attribute = {"content-type": credit["content_type"]}
    allowed_terms = set(credit["allowed_terms"])
    for group in direct_children(article_meta, "contrib-group"):
        for role in descendants(group, "role"):
            value = element_text(role)
            if role.attrib != expected_attribute:
                findings.append(
                    Finding(
                        "ERROR",
                        "profile-credit-markup",
                        f"CRediT role {value!r} must have only attributes "
                        f"{expected_attribute}; found {role.attrib}",
                    )
                )
            if value not in allowed_terms:
                findings.append(
                    Finding(
                        "ERROR",
                        "profile-credit-term",
                        f"CRediT role {value!r} is not an approved exact display term",
                    )
                )


def check_affiliations(
    findings: list[Finding], root: ET.Element, profile: dict[str, object]
) -> None:
    affiliation_policy = profile.get("affiliation", {})
    require_city = affiliation_policy.get("require_city", False)
    country_profile = profile["country"]
    pattern = re.compile(country_profile["format"])
    forbidden = set(country_profile["forbidden_codes"])
    replacements = country_profile.get("preferred_replacements", {})

    front = first_child(root, "front")
    article_meta = first_child(front, "article-meta")
    affiliations = descendants(article_meta, "aff")
    if require_city and article_meta is not None and not affiliations:
        authors = main_article_authors(article_meta)
        if not (
            affiliation_policy.get("allow_collective_only_without_affiliation")
            and authors
            and all(first_child(author, "collab") is not None for author in authors)
        ):
            findings.append(
                Finding(
                    "ERROR",
                    "profile-affiliation-missing",
                    "The main article must contain an affiliation with a non-empty city.",
                )
            )
    for affiliation in affiliations:
        affiliation_id = affiliation.attrib.get("id", "(no id)")
        if require_city and not any(
            element_text(city) for city in direct_children(affiliation, "city")
        ):
            findings.append(
                Finding(
                    "ERROR",
                    "profile-affiliation-city-missing",
                    f"Affiliation {affiliation_id!r} must contain a non-empty "
                    "<city>. Set city: in the manuscript affiliation metadata.",
                )
            )
        countries = direct_children(affiliation, "country")
        if len(countries) != 1:
            findings.append(
                Finding(
                    "ERROR",
                    "profile-affiliation-country-missing",
                    f"Affiliation {affiliation_id!r} must contain exactly one "
                    f"<country> with a two-letter country code; found {len(countries)}",
                )
            )

    for country in descendants(root, "country"):
        code = country.attrib.get("country")
        if code is None:
            findings.append(
                Finding(
                    "ERROR",
                    "profile-country-missing",
                    "Every <country> must carry a country attribute",
                )
            )
            continue
        if not pattern.fullmatch(code):
            findings.append(
                Finding(
                    "ERROR",
                    "profile-country-format",
                    f'Country code {code!r} must be two uppercase letters',
                )
            )
        if code in forbidden:
            replacement = replacements.get(code)
            suffix = f"; use {replacement}" if replacement else ""
            findings.append(
                Finding(
                    "ERROR",
                    "profile-country-forbidden",
                    f"Country code {code!r} is not accepted{suffix}",
                )
            )


def check_body(
    findings: list[Finding], root: ET.Element, profile: dict[str, object]
) -> None:
    body = first_child(root, "body")
    if body is None:
        findings.append(Finding("ERROR", "profile-body", "Main article <body> is missing"))
        return
    body_profile = profile["body"]
    forbidden_ids = set(body_profile["forbidden_top_level_section_ids"])
    forbidden_titles = set(body_profile["forbidden_top_level_section_titles"])
    for section in direct_children(body, "sec"):
        if section.attrib.get("id") in forbidden_ids:
            findings.append(
                Finding(
                    "ERROR",
                    "profile-main-body-wrapper",
                    f"Top-level section id {section.attrib.get('id')!r} is forbidden",
                )
            )
        title = element_text(first_child(section, "title"))
        if title in forbidden_titles:
            findings.append(
                Finding(
                    "ERROR",
                    "profile-main-body-wrapper",
                    f"Top-level section title {title!r} is forbidden",
                )
            )

    maximum_depth = int(body_profile["maximum_section_depth"])

    def walk(parent: ET.Element, depth: int) -> None:
        for section in direct_children(parent, "sec"):
            section_depth = depth + 1
            if section_depth > maximum_depth:
                title = element_text(first_child(section, "title"))
                findings.append(
                    Finding(
                        "ERROR",
                        "profile-section-depth",
                        f"Section {title!r} is at depth {section_depth}; maximum is "
                        f"{maximum_depth}. Render level-three headings as styled paragraphs.",
                    )
                )
            walk(section, section_depth)

    walk(body, 0)


def _contains_multiple_sentences(text: str) -> bool:
    """Recognise explanatory prose left in a figure-caption title."""
    abbreviations = re.compile(
        r"(?:\b(?:e\.g|i\.e|etc|vs|cf|fig|figs|table|dr|mr|mrs|ms|prof|al)|"
        r"\b[A-Z])\.$",
        flags=re.I,
    )
    for boundary in re.finditer(r"[.!?](?=\s+[A-Z0-9])", text):
        if boundary.group(0) != "." or not abbreviations.search(
            text[: boundary.end()].rstrip()
        ):
            return True
    return False


def check_figure_captions(
    findings: list[Finding], root: ET.Element, profile: dict[str, object]
) -> None:
    figure_profile = profile.get("figures")
    if not figure_profile:
        return
    caption_profile = figure_profile.get("caption")
    if not caption_profile:
        return

    required_titles = int(caption_profile.get("required_title_count", 1))
    forbidden_title_descendants = set(
        caption_profile.get("forbidden_title_descendants", [])
    )
    prose_element = str(caption_profile.get("prose_element", "p"))
    maximum_sentences = caption_profile.get("maximum_sentences_in_title")

    for figure in descendants(root, "fig"):
        figure_id = figure.attrib.get("id", "(no id)")
        captions = direct_children(figure, "caption")
        if len(captions) != 1:
            findings.append(
                Finding(
                    "ERROR",
                    "profile-figure-caption-title",
                    f"Figure {figure_id!r} must contain exactly one direct <caption>; "
                    f"found {len(captions)}",
                )
            )
            continue
        caption = captions[0]
        titles = direct_children(caption, "title")
        if len(titles) != required_titles:
            findings.append(
                Finding(
                    "ERROR",
                    "profile-figure-caption-title",
                    f"Figure {figure_id!r} caption must contain exactly "
                    f"{required_titles} direct <title> element(s); found {len(titles)}",
                )
            )
            continue

        title = titles[0]
        for child in title.iter():
            child_name = local_name(child.tag)
            if child is not title and child_name in forbidden_title_descendants:
                findings.append(
                    Finding(
                        "ERROR",
                        "profile-figure-caption-bold",
                        f"Figure {figure_id!r} title contains forbidden <{child_name}>; "
                        "the journal site styles caption titles automatically",
                    )
                )

        if maximum_sentences is not None and int(maximum_sentences) == 1:
            if _contains_multiple_sentences(element_text(title)):
                findings.append(
                    Finding(
                        "ERROR",
                        "profile-figure-caption-prose",
                        f"Figure {figure_id!r} has explanatory prose in <title>; put "
                        f"text after the first sentence in <{prose_element}>",
                    )
                )

        if caption_profile.get("prose_must_follow_title"):
            children = list(caption)
            title_index = children.index(title)
            if any(
                local_name(child.tag) == prose_element and index < title_index
                for index, child in enumerate(children)
            ):
                findings.append(
                    Finding(
                        "ERROR",
                        "profile-figure-caption-order",
                        f"Figure {figure_id!r} explanatory <{prose_element}> must follow "
                        "the caption <title>",
                    )
                )


def check_renderer_compatibility(
    findings: list[Finding], xml_text: str, profile: dict[str, object]
) -> None:
    renderer_profile = profile.get("renderer_compatibility")
    if not renderer_profile:
        return

    for label, replacement in renderer_profile.get(
        "forbidden_code_points", {}
    ).items():
        try:
            codepoint = int(str(label).removeprefix("U+").removeprefix("u+"), 16)
        except ValueError:
            continue
        character = chr(codepoint)
        patterns = [re.escape(character)]
        patterns.append(rf"&#0*{codepoint};")
        patterns.append(rf"&#[xX]0*{codepoint:x};")
        if codepoint == 0x00A0:
            patterns.append(r"&nbsp;")
        pattern = re.compile("|".join(patterns), flags=re.I)
        for match in pattern.finditer(xml_text):
            findings.append(
                Finding(
                    "ERROR",
                    "profile-renderer-unsafe-character",
                    f"Found renderer-unsafe {label}; use {replacement}",
                    line=line_number(xml_text, match.start()),
                )
            )


def check_references(
    findings: list[Finding], root: ET.Element, profile: dict[str, object]
) -> None:
    back = first_child(root, "back")
    if back is None:
        return
    ref_profile = profile["references"]
    author_display = ref_profile.get("author_display")
    ref_lists = descendants(back, "ref-list")
    forbidden_names = set(ref_profile["forbidden_name_elements"])
    for ref_list in ref_lists:
        for element in ref_list.iter():
            if local_name(element.tag) in forbidden_names:
                findings.append(
                    Finding(
                        "ERROR",
                        "profile-reference-name",
                        f"Reference element <{local_name(element.tag)}> is forbidden; use "
                        "<name> for people and <collab> for collective authors",
                    )
                )

        if author_display:
            person_group_type = author_display.get("person_group_type", "author")
            entry_elements = set(author_display.get("entry_elements", ["name", "collab"]))
            maximum_entries = int(author_display.get("maximum_entries", 3))
            truncation_element = author_display.get("truncation_element", "etal")
            maximum_truncations = int(
                author_display.get("maximum_truncation_elements", 1)
            )
            for group in [
                element
                for element in ref_list.iter()
                if local_name(element.tag) == "person-group"
                and element.attrib.get("person-group-type") == person_group_type
            ]:
                children = list(group)
                entries = [
                    child for child in children if local_name(child.tag) in entry_elements
                ]
                truncations = [
                    child
                    for child in children
                    if local_name(child.tag) == truncation_element
                ]
                if len(entries) > maximum_entries:
                    findings.append(
                        Finding(
                            "ERROR",
                            "profile-reference-author-count",
                            f"Reference author group contains {len(entries)} entries; keep "
                            f"the first {maximum_entries} and add <{truncation_element}/>",
                        )
                    )
                if len(truncations) > maximum_truncations:
                    findings.append(
                        Finding(
                            "ERROR",
                            "profile-reference-etal",
                            f"Reference author group contains {len(truncations)} "
                            f"<{truncation_element}/> elements; maximum is "
                            f"{maximum_truncations}",
                        )
                    )
                required_before_truncation = author_display.get(
                    "entries_required_before_truncation"
                )
                if (
                    truncations
                    and required_before_truncation is not None
                    and len(entries) != int(required_before_truncation)
                ):
                    findings.append(
                        Finding(
                            "ERROR",
                            "profile-reference-etal",
                            f"<{truncation_element}/> must follow exactly "
                            f"{required_before_truncation} retained reference-author "
                            f"entries; found {len(entries)}",
                        )
                    )
                if truncations and author_display.get("truncation_must_follow_entries"):
                    relevant = [
                        child
                        for child in children
                        if local_name(child.tag) in entry_elements
                        or local_name(child.tag) == truncation_element
                    ]
                    if not entries or relevant[-1] is not truncations[-1]:
                        findings.append(
                            Finding(
                                "ERROR",
                                "profile-reference-etal",
                                f"<{truncation_element}/> must occur once after all retained "
                                "reference-author entries",
                            )
                        )

        order = list(ref_profile["pub_id_order"])
        ranks = {name: index for index, name in enumerate(order)}
        for citation in [
            elem
            for elem in ref_list.iter()
            if local_name(elem.tag) in {"mixed-citation", "element-citation"}
        ]:
            types = [
                pub_id.attrib.get("pub-id-type", "")
                for pub_id in descendants(citation, "pub-id")
            ]
            known_types = [kind for kind in types if kind in ranks]
            if [ranks[kind] for kind in known_types] != sorted(
                ranks[kind] for kind in known_types
            ):
                findings.append(
                    Finding(
                        "ERROR",
                        "profile-pub-id-order",
                        f"Reference identifier order is {types}; expected relative order {order}",
                    )
                )

            if ref_profile.get("doi_must_be_pub_id"):
                for link_name in ("uri", "ext-link"):
                    for link in descendants(citation, link_name):
                        href = link.attrib.get(XLINK_HREF, "")
                        value = element_text(link)
                        if re.search(r"https?://(?:dx\.)?doi\.org/", href or value, re.I):
                            findings.append(
                                Finding(
                                    "ERROR",
                                    "profile-reference-doi-link",
                                    "A DOI in a reference must be a bare "
                                    '<pub-id pub-id-type="doi"> value, not a link',
                                )
                            )


def check_automated_review(
    findings: list[Finding], root: ET.Element, profile: dict[str, object]
) -> None:
    review_profile = profile["automated_review"]
    matches = [
        item
        for item in direct_children(root, "sub-article")
        if item.attrib.get("article-type") == review_profile["article_type"]
        and item.attrib.get("id") == review_profile["id"]
    ]
    if len(matches) != 1:
        findings.append(
            Finding(
                "ERROR",
                "profile-automated-review",
                "Expected exactly one automated reviewer sub-article with "
                f'article-type={review_profile["article_type"]!r} and '
                f'id={review_profile["id"]!r}; found {len(matches)}',
            )
        )
        return
    check_custom_meta(
        findings,
        matches[0],
        review_profile["required_custom_meta"],
        "profile-automated-review-meta",
    )

    review = matches[0]
    review_body = first_child(review, "body")

    if review_profile.get("body_text_required"):
        review_bodies = direct_children(review, "body")
        if len(review_bodies) != 1 or not element_text(review_bodies[0]):
            findings.append(
                Finding(
                    "ERROR",
                    "profile-automated-review-body",
                    "Automated review must contain exactly one non-empty direct <body>",
                )
            )

    required_contributor = review_profile.get("required_contributor")
    if required_contributor:
        front_stub = first_child(review, "front-stub")
        contrib_type = required_contributor["contrib_type"]
        identity_element = required_contributor["element"]
        contributors = [
            contrib
            for contrib in descendants(front_stub, "contrib")
            if contrib.attrib.get("contrib-type") == contrib_type
        ]

        if identity_element == "name":
            expected_surname = required_contributor["surname"]
            expected_given_names = required_contributor["given_names"]

            def has_expected_identity(contrib: ET.Element) -> bool:
                names = direct_children(contrib, "name")
                if len(names) != 1 or direct_children(contrib, "collab"):
                    return False
                surnames = direct_children(names[0], "surname")
                given_names = direct_children(names[0], "given-names")
                return (
                    len(surnames) == 1
                    and element_text(surnames[0]) == expected_surname
                    and len(given_names) == 1
                    and element_text(given_names[0]) == expected_given_names
                )

            identity_description = (
                "<name><surname>"
                f"{expected_surname}</surname><given-names>{expected_given_names}"
                "</given-names></name> and not by a collective <collab>"
            )
        else:
            expected_identity = required_contributor["text"]

            def has_expected_identity(contrib: ET.Element) -> bool:
                identities = direct_children(contrib, identity_element)
                return (
                    len(identities) == 1
                    and element_text(identities[0]) == expected_identity
                    and not direct_children(contrib, "name")
                )

            identity_description = (
                f"<{identity_element}>{expected_identity}</{identity_element}> "
                "and not by a personal <name>"
            )

        correctly_identified = [
            contrib for contrib in contributors if has_expected_identity(contrib)
        ]
        if len(contributors) != 1 or len(correctly_identified) != 1:
            findings.append(
                Finding(
                    "ERROR",
                    "profile-automated-review-contributor",
                    "Automated review must contain exactly one "
                    f'{contrib_type!r} contributor identified by '
                    f"{identity_description}",
                )
            )

    paragraph_texts = [
        re.sub(r"\s+", " ", element_text(paragraph)).strip()
        for paragraph in direct_children(review_body, "p")
    ]
    for required_text in review_profile.get("required_body_paragraphs", []):
        normalized_required = re.sub(r"\s+", " ", required_text).strip()
        if paragraph_texts.count(normalized_required) != 1:
            findings.append(
                Finding(
                    "ERROR",
                    "profile-automated-review-wording",
                    "Automated review must contain the agreed paragraph exactly once: "
                    f"{normalized_required!r}",
                )
            )

    expected_conflict = review_profile.get("competing_interests")
    if expected_conflict:
        front_stub = first_child(review, "front-stub")
        conflict_notes = [
            note
            for note in descendants(front_stub, "fn")
            if note.attrib.get("fn-type") == "conflict"
        ]
        actual_conflicts = [
            re.sub(r"\s+", " ", element_text(note)).strip()
            for note in conflict_notes
        ]
        normalized_expected = re.sub(r"\s+", " ", expected_conflict).strip()
        if actual_conflicts != [normalized_expected]:
            findings.append(
                Finding(
                    "ERROR",
                    "profile-automated-review-competing-interests",
                    "Automated review competing interests must match the profile "
                    f"exactly; expected {normalized_expected!r}, found {actual_conflicts}",
                )
            )

    for forbidden_name in review_profile.get("forbidden_descendants", []):
        if descendants(review_body, forbidden_name):
            findings.append(
                Finding(
                    "ERROR",
                    "profile-automated-review-linkout",
                    f"Automated review body must not contain <{forbidden_name}>",
                )
            )

    visible_text = re.sub(r"\s+", " ", element_text(review_body)).strip()
    for pattern in review_profile.get("forbidden_text_patterns", []):
        if re.search(pattern, visible_text, flags=re.I):
            findings.append(
                Finding(
                    "ERROR",
                    "profile-automated-review-forbidden-text",
                    f"Automated review body contains forbidden text matching {pattern!r}",
                )
            )

    for forbidden in review_profile.get("forbidden_references", []):
        forbidden_type = forbidden["ref_type"]
        matching_xrefs = [
            xref
            for xref in descendants(review_body, "xref")
            if xref.attrib.get("ref-type") == forbidden_type
        ]
        if matching_xrefs:
            findings.append(
                Finding(
                    "ERROR",
                    "profile-automated-review-table-xref",
                    "Automated review body must not contain a "
                    f"{forbidden_type} cross-reference",
                )
            )
        visible_text = re.sub(r"\s+", " ", element_text(review_body)).strip()
        text_pattern = forbidden.get("text_pattern")
        if text_pattern and re.search(text_pattern, visible_text, flags=re.I):
            findings.append(
                Finding(
                    "ERROR",
                    "profile-automated-review-table-text",
                    "Automated review body must not refer to a "
                    f"{forbidden_type} in prose",
                )
            )

    for required in review_profile.get("plain_text_references", []):
        expected_type = required["ref_type"]
        expected_rid = required["rid"]
        expected_text = required["text"]
        matching_xrefs = [
            xref
            for xref in descendants(review_body, "xref")
            if xref.attrib.get("ref-type") == expected_type
            and xref.attrib.get("rid") == expected_rid
        ]
        if matching_xrefs:
            findings.append(
                Finding(
                    "ERROR",
                    "profile-automated-review-table-xref",
                    f"Automated review reference {expected_text!r} must be plain text, "
                    "not an <xref> jump link",
                )
            )

        def text_without_target_xref(element: ET.Element | None) -> str:
            if element is None:
                return ""
            pieces = [element.text or ""]
            for child in element:
                is_target = (
                    local_name(child.tag) == "xref"
                    and child.attrib.get("ref-type") == expected_type
                    and child.attrib.get("rid") == expected_rid
                )
                if not is_target:
                    pieces.append(text_without_target_xref(child))
                pieces.append(child.tail or "")
            return "".join(pieces)

        visible_plain_text = re.sub(
            r"\s+", " ", text_without_target_xref(review_body)
        ).strip()
        if expected_text not in visible_plain_text:
            findings.append(
                Finding(
                    "ERROR",
                    "profile-automated-review-table-text",
                    f"Automated review body must contain plain text {expected_text!r}",
                )
            )


def check_xml_rules(
    xml_path: Path, profile: dict[str, object]
) -> tuple[str, ET.Element | None, list[Finding]]:
    xml_text = xml_path.read_text(encoding="utf-8")
    findings: list[Finding] = []
    jats = profile["jats"]

    check_renderer_compatibility(findings, xml_text, profile)

    doctype_match = re.search(
        r'<!DOCTYPE\s+article\s+PUBLIC\s+"([^"]+)"\s+"([^"]+)"\s*>',
        xml_text,
        flags=re.S,
    )
    if not doctype_match or doctype_match.groups() != (
        jats["doctype_public"],
        jats["doctype_system"],
    ):
        findings.append(
            Finding(
                "ERROR",
                "profile-doctype",
                "DOCTYPE does not match the journal-supplied JATS Publishing 1.2 declaration",
            )
        )

    root_start = re.search(r"<article\b[^>]*>", xml_text)
    if root_start:
        root_markup = root_start.group(0)
        for attribute, expected in jats["namespaces"].items():
            if not re.search(
                rf'\b{re.escape(attribute)}\s*=\s*"{re.escape(expected)}"', root_markup
            ):
                findings.append(
                    Finding(
                        "ERROR",
                        "profile-root-namespace",
                        f"Root article is missing {attribute}={expected!r}",
                        line=line_number(xml_text, root_start.start()),
                    )
                )
    else:
        findings.append(Finding("ERROR", "profile-root", "Root <article> element is missing"))

    root = check_well_formed(xml_text, findings)
    if root is None:
        return xml_text, None, findings
    if local_name(root.tag) != "article":
        findings.append(Finding("ERROR", "profile-root", "Root element must be <article>"))
        return xml_text, root, findings
    if root.attrib.get("article-type") != jats["article_type"]:
        findings.append(
            Finding(
                "ERROR",
                "profile-article-type",
                f'Root article-type must be {jats["article_type"]!r}; found '
                f'{root.attrib.get("article-type")!r}',
            )
        )

    check_duplicate_ids(xml_text, findings)

    front = first_child(root, "front")
    if front is None:
        findings.append(Finding("ERROR", "profile-front", "Main article <front> is missing"))
        return xml_text, root, findings
    journal_meta = first_child(front, "journal-meta")
    article_meta = first_child(front, "article-meta")
    if journal_meta is None:
        findings.append(
            Finding("ERROR", "profile-journal-meta", "Main article <journal-meta> is missing")
        )
    else:
        journal = profile["journal_meta"]
        compare_required_element(
            findings,
            journal_meta,
            "journal-id",
            journal["journal_id"],
            {"journal-id-type": journal["journal_id_type"]},
            "profile-journal-id",
        )
        compare_required_element(
            findings,
            journal_meta,
            "issn",
            journal["issn"],
            {"pub-type": journal["issn_pub_type"]},
            "profile-issn",
        )

    if article_meta is None:
        findings.append(
            Finding("ERROR", "profile-article-meta", "Main article <article-meta> is missing")
        )
    else:
        category_nodes = direct_children(article_meta, "article-categories")
        if len(category_nodes) != 1:
            findings.append(
                Finding(
                    "ERROR",
                    "profile-article-categories",
                    f"Expected exactly one <article-categories>; found {len(category_nodes)}",
                )
            )
        else:
            actual_categories = category_structure(category_nodes[0])
            if actual_categories != profile["article_categories"]:
                findings.append(
                    Finding(
                        "ERROR",
                        "profile-article-categories",
                        "Article categories do not exactly match the profile. Expected "
                        f'{json.dumps(profile["article_categories"], ensure_ascii=False)}; '
                        f"found {json.dumps(actual_categories, ensure_ascii=False)}",
                    )
                )
        check_custom_meta(
            findings,
            article_meta,
            profile["required_custom_meta"],
            "profile-custom-meta",
        )
        check_gateway_area_comment(findings, xml_text, profile)
        check_submitter(findings, article_meta, profile)
        check_author_contributors(findings, article_meta)
        check_corresponding_authors(findings, article_meta, profile)
        check_funding_statement(findings, article_meta, profile)
        check_funding_statement_plain_text(findings, article_meta)
        check_credit_roles(findings, article_meta, profile)

    check_single_line_elements(
        findings, xml_text, profile["author"]["single_line_elements"]
    )

    check_affiliations(findings, root, profile)
    check_body(findings, root, profile)
    check_figure_captions(findings, root, profile)
    check_references(findings, root, profile)
    check_automated_review(findings, root, profile)

    add_regex_findings(
        findings,
        xml_text,
        r"<colgroup\b",
        "profile-table-colgroup",
        "Found <colgroup>; journal requested table width hints be removed",
    )
    add_regex_findings(
        findings,
        xml_text,
        r"<col\b[^>]*\bwidth=",
        "profile-table-colwidth",
        "Found <col width=...>; journal requested table width hints be removed",
    )
    add_regex_findings(
        findings,
        xml_text,
        r"<graphic\b(?![^>]*\bid=)[^>]*>",
        "profile-graphic-no-id",
        "Found <graphic> without an id attribute",
    )
    add_regex_findings(
        findings,
        xml_text,
        r"<graphic\b(?![^>]*\bxlink:href=)[^>]*>",
        "profile-graphic-no-href",
        "Found <graphic> without xlink:href",
    )
    add_regex_findings(
        findings,
        xml_text,
        r"<lpage>\s*</lpage>",
        "empty-lpage",
        "Found empty <lpage>; remove the element and the preceding dash",
    )
    add_regex_findings(
        findings,
        xml_text,
        r"</year>\s*(?=<pub-id|<ext-link)",
        "reference-year-no-stop",
        "Reference year runs directly into an identifier or link; expected a full stop",
    )
    add_regex_findings(
        findings,
        xml_text,
        r"</year>;\s*(?=<pub-id|<ext-link)",
        "reference-year-semicolon",
        "Reference year is followed by a semicolon before an identifier/link; expected a full stop",
    )
    add_regex_findings(
        findings,
        xml_text,
        r"</issue>\)\s*(?=<pub-id)",
        "reference-issue-no-stop",
        "Reference issue runs directly into an identifier; expected a full stop",
    )
    add_regex_findings(
        findings,
        xml_text,
        r"</volume>\s*(?=<pub-id)",
        "reference-volume-no-stop",
        "Reference volume runs directly into an identifier; expected a full stop",
    )

    return xml_text, root, findings


def collect_graphic_hrefs(root: ET.Element) -> list[str]:
    hrefs: list[str] = []
    for elem in descendants(root, "graphic"):
        href = elem.attrib.get(XLINK_HREF) or elem.attrib.get("xlink:href")
        if href:
            hrefs.append(href)
    return hrefs


def hidden_zip_entries(names: Iterable[str], profile: dict[str, object]) -> list[str]:
    zip_profile = profile["zip"]
    forbidden_parts = set(zip_profile["forbidden_parts"])
    forbidden_basenames = set(zip_profile["forbidden_basenames"])
    prefixes = tuple(zip_profile["forbidden_basename_prefixes"])
    bad: list[str] = []
    for name in names:
        path = Path(name)
        if (
            forbidden_parts.intersection(path.parts)
            or path.name in forbidden_basenames
            or path.name.startswith(prefixes)
        ):
            bad.append(name)
    return bad


def check_zip_rules(
    zip_path: Path,
    xml_path: Path,
    graphic_hrefs: list[str],
    profile: dict[str, object],
    findings: list[Finding],
) -> None:
    try:
        archive = zipfile.ZipFile(zip_path)
    except FileNotFoundError:
        findings.append(Finding("ERROR", "zip-missing", f"ZIP file not found: {zip_path}"))
        return
    except zipfile.BadZipFile as exc:
        findings.append(Finding("ERROR", "zip-invalid", f"Invalid ZIP file: {exc}"))
        return

    zip_profile = profile["zip"]
    with archive:
        corrupt = archive.testzip()
        if corrupt:
            findings.append(
                Finding("ERROR", "zip-integrity", f"ZIP integrity failed at {corrupt}")
            )
        names = archive.namelist()
        for name, count in collections.Counter(names).items():
            if count > 1:
                findings.append(
                    Finding("ERROR", "zip-duplicate-entry", f"ZIP entry appears {count} times: {name}")
                )
        if zip_profile.get("flat"):
            for name in names:
                stripped = name.rstrip("/")
                if "/" in stripped or name.endswith("/"):
                    findings.append(
                        Finding(
                            "ERROR",
                            "zip-nested-entry",
                            f"Submission ZIP must be flat; found {name}",
                        )
                    )
        for name in hidden_zip_entries(names, profile):
            findings.append(
                Finding("ERROR", "zip-hidden", f"Hidden/macOS metadata present in ZIP: {name}")
            )

        file_names = [name for name in names if not name.endswith("/")]
        xml_entries = [name for name in file_names if name.lower().endswith(".xml")]
        if zip_profile.get("exactly_one_xml") and len(xml_entries) != 1:
            findings.append(
                Finding(
                    "ERROR",
                    "zip-xml-count",
                    f"ZIP must contain exactly one XML file; found {len(xml_entries)}",
                )
            )
        elif len(xml_entries) == 1 and archive.read(xml_entries[0]) != xml_path.read_bytes():
            findings.append(
                Finding(
                    "ERROR",
                    "zip-xml-mismatch",
                    "XML inside ZIP is not byte-for-byte identical to the validated XML",
                )
            )

        basenames = {Path(name).name for name in file_names}
        basenames_casefold = {name.casefold() for name in basenames}
        for href in graphic_hrefs:
            if re.match(r"^(?:https?|ftp)://", href):
                continue
            if Path(href).name != href:
                findings.append(
                    Finding(
                        "ERROR",
                        "graphic-nested-href",
                        f'Graphic target {href!r} is not a flat package filename',
                    )
                )
            if Path(href).name not in basenames:
                findings.append(
                    Finding(
                        "ERROR",
                        "graphic-missing",
                        f'Graphic target {href!r} is referenced in XML but missing from ZIP',
                    )
                )
            if zip_profile.get("require_gif_tiff_pairs"):
                graphic_name = Path(href).name
                if Path(graphic_name).suffix.lower() != ".gif":
                    findings.append(
                        Finding(
                            "ERROR",
                            "graphic-not-gif",
                            f'Graphic target {href!r} must be a GIF with a matching TIFF in the ZIP',
                        )
                    )
                    continue
                stem = Path(graphic_name).stem
                expected_tiffs = {
                    f"{stem}.tif".casefold(),
                    f"{stem}.tiff".casefold(),
                }
                if expected_tiffs.isdisjoint(basenames_casefold):
                    findings.append(
                        Finding(
                            "ERROR",
                            "graphic-tiff-missing",
                            f'Graphic target {href!r} has no matching .tif or .tiff file in the ZIP',
                        )
                    )


def parse_bib_entries(bib_text: str) -> list[tuple[str, str, int, str]]:
    entries: list[tuple[str, str, int, str]] = []
    matches = list(re.finditer(r"^@(\w+)\{([^,]+),", bib_text, flags=re.M))
    for index, match in enumerate(matches):
        start = match.start()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(bib_text)
        entries.append(
            (match.group(1), match.group(2), line_number(bib_text, start), bib_text[start:end])
        )
    return entries


def bib_field(entry_text: str, field: str) -> tuple[str | None, int | None]:
    pattern = re.compile(
        rf"^\s*({re.escape(field)})\s*=\s*(\{{([^}}]*)\}}|\"([^\"]*)\")\s*,?\s*$",
        flags=re.M | re.I,
    )
    match = pattern.search(entry_text)
    if not match:
        return None, None
    value = match.group(3) if match.group(3) is not None else match.group(4)
    return value, match.start(1)


def check_bib_rules(bib_path: Path) -> list[Finding]:
    bib_text = bib_path.read_text(encoding="utf-8")
    findings: list[Finding] = []
    entries = parse_bib_entries(bib_text)
    key_counter = collections.Counter(key for _, key, _, _ in entries)
    doi_to_keys: dict[str, list[tuple[str, int]]] = collections.defaultdict(list)

    for entry_type, key, entry_line, entry_text in entries:
        if key_counter[key] > 1:
            findings.append(
                Finding(
                    "ERROR",
                    "bib-duplicate-key",
                    f'{bib_path.name}: duplicate BibTeX key {key!r}',
                    line=entry_line,
                )
            )
        doi, _ = bib_field(entry_text, "doi")
        if doi:
            doi_to_keys[doi.strip().lower()].append((key, entry_line))
        for field_match in re.finditer(
            r"^\s*([A-Za-z][A-Za-z0-9_-]*)\s*=", entry_text, flags=re.M
        ):
            field_name = field_match.group(1)
            if field_name != field_name.lower():
                findings.append(
                    Finding(
                        "WARNING",
                        "bib-field-case",
                        f'{bib_path.name}: field name {field_name!r} should be lowercase',
                        line=entry_line + line_number(entry_text, field_match.start()) - 1,
                    )
                )
        pages, pages_offset = bib_field(entry_text, "pages")
        if pages and "-" in pages and "--" not in pages:
            findings.append(
                Finding(
                    "ERROR",
                    "bib-page-range",
                    f'{bib_path.name}: page range {pages!r} uses "-" instead of "--"',
                    line=entry_line + line_number(entry_text, pages_offset or 0) - 1,
                )
            )
        pmid, _ = bib_field(entry_text, "pmid")
        pmcid, pmcid_offset = bib_field(entry_text, "pmcid")
        if pmid and pmcid and pmcid.upper().startswith("PMC") and pmcid[3:] == pmid:
            findings.append(
                Finding(
                    "ERROR",
                    "bib-pmid-pmcid",
                    f'{bib_path.name}: PMID {pmid!r} duplicates PMCID digits {pmcid!r}',
                    line=entry_line + line_number(entry_text, pmcid_offset or 0) - 1,
                )
            )
        url, url_offset = bib_field(entry_text, "url")
        if doi and url:
            normalized_url = re.sub(
                r"^https?://(?:dx\.)?doi\.org/", "", url.strip(), flags=re.I
            )
            if normalized_url.rstrip("/") == doi.strip().rstrip("/"):
                findings.append(
                    Finding(
                        "WARNING",
                        "bib-doi-url-dup",
                        f'{bib_path.name}: DOI and URL duplicate the same identifier in {key!r}',
                        line=entry_line + line_number(entry_text, url_offset or 0) - 1,
                    )
                )
        if entry_type.lower() == "article":
            volume, _ = bib_field(entry_text, "volume")
            number, _ = bib_field(entry_text, "number")
            if volume and number and not pages:
                findings.append(
                    Finding(
                        "WARNING",
                        "bib-missing-pages",
                        f'{bib_path.name}: article {key!r} has volume/issue but no pages; '
                        "verify its article number or e-locator",
                        line=entry_line,
                    )
                )

    for doi, key_lines in doi_to_keys.items():
        if len(key_lines) > 1:
            keys = ", ".join(key for key, _ in key_lines)
            for _, line in key_lines:
                findings.append(
                    Finding(
                        "WARNING",
                        "bib-duplicate-doi",
                        f'{bib_path.name}: DOI {doi!r} appears in multiple entries: {keys}',
                        line=line,
                    )
                )
    return findings


def make_report(
    profile_path: Path,
    profile: dict[str, object],
    xml_path: Path | None,
    zip_path: Path | None,
    bib_path: Path | None,
    findings: list[Finding],
) -> dict[str, object]:
    errors = [finding for finding in findings if finding.severity == "ERROR"]
    warnings = [finding for finding in findings if finding.severity == "WARNING"]
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "profile_id": profile["profile_id"],
        "profile_version": profile["version"],
        "profile_sha256": sha256_file(profile_path),
        "validator_version": VALIDATOR_VERSION,
        "validator_sha256": sha256_file(Path(__file__).resolve()),
        "xml": str(xml_path.resolve()) if xml_path else None,
        "xml_sha256": sha256_file(xml_path) if xml_path else None,
        "zip": str(zip_path.resolve()) if zip_path else None,
        "zip_sha256": sha256_file(zip_path) if zip_path and zip_path.exists() else None,
        "bib": str(bib_path.resolve()) if bib_path else None,
        "errors": len(errors),
        "warnings": len(warnings),
        "passed": not errors,
        "findings": [asdict(finding) for finding in findings],
    }


def print_report(report: dict[str, object]) -> None:
    print("=" * 72)
    print("Wellcome Genome Notes Profile Preflight")
    print("=" * 72)
    print(
        f'Profile: {report["profile_id"]} v{report["profile_version"]} '
        f'({report["profile_sha256"]})'
    )
    if report["xml"]:
        print(f'XML: {report["xml"]}')
    if report["zip"]:
        print(f'ZIP: {report["zip"]}')
    if report["bib"]:
        print(f'BIB: {report["bib"]}')
    print(f'Errors: {report["errors"]}')
    print(f'Warnings: {report["warnings"]}')
    findings = report["findings"]
    if findings:
        print("\nFindings:")
        for finding in findings:
            location = f' line {finding["line"]}' if finding["line"] is not None else ""
            print(
                f'- [{finding["severity"]}] {finding["code"]}{location}: '
                f'{finding["message"]}'
            )
    else:
        print("\nNo profile issues found.")
    print("=" * 72)


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Validate Wellcome Open Research Genome Notes importer rules and an "
            "optional flat submission ZIP. Run ordinary JATS DTD validation separately."
        )
    )
    parser.add_argument("xml", nargs="?", type=Path, help="JATS XML file")
    parser.add_argument("zip", nargs="?", type=Path, help="Optional submission ZIP")
    parser.add_argument("--bib", type=Path, help="Optional BibTeX file")
    parser.add_argument(
        "--profile",
        type=Path,
        default=DEFAULT_PROFILE,
        help=f"Profile JSON (default: {DEFAULT_PROFILE})",
    )
    parser.add_argument("--json-out", type=Path, help="Write the complete report as JSON")
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    if args.xml is None and args.bib is None:
        print("Provide at least an XML file or --bib.", file=sys.stderr)
        return 2
    try:
        profile = json.loads(args.profile.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"Could not load profile {args.profile}: {exc}", file=sys.stderr)
        return 2

    findings: list[Finding] = []
    root = None
    if args.xml is not None:
        if not args.xml.is_file():
            print(f"XML file not found: {args.xml}", file=sys.stderr)
            return 2
        _, root, xml_findings = check_xml_rules(args.xml, profile)
        findings.extend(xml_findings)
        if root is not None and args.zip is not None:
            check_zip_rules(
                args.zip,
                args.xml,
                collect_graphic_hrefs(root),
                profile,
                findings,
            )
    if args.bib is not None:
        if not args.bib.is_file():
            print(f"BibTeX file not found: {args.bib}", file=sys.stderr)
            return 2
        findings.extend(check_bib_rules(args.bib))

    report = make_report(
        args.profile, profile, args.xml, args.zip, args.bib, findings
    )
    print_report(report)
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
