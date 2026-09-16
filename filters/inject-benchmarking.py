#!/usr/bin/env python3
"""Inject a rendered automated-benchmarking fragment into generated JATS."""

from __future__ import annotations

import argparse
import html
import sys
from pathlib import Path
from xml.etree import ElementTree as ET


BODY_MARKER = "<!-- GN_AUTOMATED_BENCHMARKING_BODY -->"
CONFLICT_MARKER = "<!-- GN_AUTOMATED_BENCHMARKING_CONFLICT -->"


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def direct_child(parent: ET.Element, name: str) -> ET.Element:
    matches = [child for child in parent if local_name(child.tag) == name]
    if len(matches) != 1:
        raise ValueError(
            f"Benchmarking fragment must contain exactly one <{name}>; "
            f"found {len(matches)}"
        )
    return matches[0]


def render_children(element: ET.Element) -> str:
    return "\n".join(
        ET.tostring(child, encoding="unicode", short_empty_elements=False)
        for child in element
    )


def inject(article_text: str, fragment_text: str) -> str:
    if article_text.count(BODY_MARKER) != 1:
        raise ValueError("Generated JATS is missing the unique benchmarking body marker")
    if article_text.count(CONFLICT_MARKER) != 1:
        raise ValueError(
            "Generated JATS is missing the unique benchmarking conflict marker"
        )

    root = ET.fromstring(fragment_text)
    if local_name(root.tag) != "benchmarking":
        raise ValueError("Benchmarking fragment root must be <benchmarking>")
    body = direct_child(root, "body")
    conflict = direct_child(root, "competing-interests")
    body_markup = render_children(body)
    conflict_text = "".join(conflict.itertext()).strip()
    if not body_markup or not conflict_text:
        raise ValueError("Benchmarking body and competing-interests text must be non-empty")

    return article_text.replace(BODY_MARKER, body_markup).replace(
        CONFLICT_MARKER, html.escape(conflict_text, quote=False)
    )


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("article", type=Path)
    parser.add_argument("fragment", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args(argv)
    try:
        output = inject(
            args.article.read_text(encoding="utf-8"),
            args.fragment.read_text(encoding="utf-8"),
        )
        ET.fromstring(output)
        args.output.write_text(output, encoding="utf-8")
    except (OSError, ET.ParseError, ValueError) as exc:
        print(f"Could not inject automated benchmarking: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
