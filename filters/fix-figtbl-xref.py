#!/usr/bin/env python3

"""Panflute filter for WOR JATS

* Renames fig: / tbl: identifiers to fN / TN
* Converts Cite & @ref links into <xref>
* Emits raw JATS <fig> and <table-wrap> blocks that match the journal template
* Splits an explicit leading-bold figure title from explanatory caption prose

Works ***before*** the JATS writer, so it operates on Pandoc Figure and Table
objects.
"""

import json
from html import escape as escape_xml
import re
import sys
from panflute import *  # Figure, Table, Cite, etc.
from panflute.elements import from_json

# ------------------------------------------------------------------
# helpers -----------------------------------------------------------

def find_first_image(node):
    """Depth‑first search for the first Image below *node*."""
    if isinstance(node, Image):
        return node
    if hasattr(node, 'content'):
        for child in node.content:
            found = find_first_image(child)
            if found is not None:
                return found
    return None


# --- caption/render helpers -------------------------------------------------

_SPACING_TYPES = (Space, SoftBreak, LineBreak)
_TITLE_PUNCTUATION = ".!?:"


def _flatten_caption_blocks(blocks):
    inlines = []
    for block in blocks:
        if inlines:
            inlines.append(Space())
        if isinstance(block, (Para, Plain)):
            inlines.extend(block.content)
        else:
            text = stringify(block).strip()
            if text:
                inlines.append(Str(text))
    return list(inlines)


def _caption_inlines(caption):
    """Return caption inlines across the Panflute caption representations."""
    if type(caption).__name__ == 'Caption':
        if hasattr(caption, 'long') and caption.long:
            return _flatten_caption_blocks(caption.long)
        if hasattr(caption, 'short') and caption.short:
            return list(caption.short)
        if hasattr(caption, 'content') and caption.content:
            content = list(caption.content)
            if all(isinstance(item, (Para, Plain)) for item in content):
                return _flatten_caption_blocks(content)
            return content
        return []
    if isinstance(caption, (list, ListContainer)):
        content = list(caption)
        if all(isinstance(item, (Para, Plain)) for item in content):
            return _flatten_caption_blocks(content)
        return content
    if isinstance(caption, (Para, Plain)):
        return list(caption.content)
    text = stringify(caption).strip()
    return [Str(text)] if text else []


def _trim_leading_spacing(inlines):
    inlines = list(inlines)
    while inlines and isinstance(inlines[0], _SPACING_TYPES):
        inlines.pop(0)
    return inlines


def _strip_crossref_figure_prefix(inlines, expected_number):
    """Remove the ``Figure n:`` prefix inserted by pandoc-crossref."""
    inlines = _trim_leading_spacing(inlines)
    if not inlines or not isinstance(inlines[0], Str):
        return inlines
    if inlines[0].text.casefold() != 'figure':
        return inlines

    index = 1
    while index < len(inlines) and isinstance(inlines[index], _SPACING_TYPES):
        index += 1
    if index >= len(inlines) or not isinstance(inlines[index], Str):
        return inlines
    number_match = re.fullmatch(r'(\d+)[.:]?', inlines[index].text)
    if not number_match:
        return inlines
    if number_match.group(1) != str(expected_number):
        raise RuntimeError(
            f'pandoc-crossref numbered this caption Figure '
            f'{number_match.group(1)}, but its identifier expects Figure '
            f'{expected_number}'
        )

    index += 1
    while index < len(inlines) and isinstance(inlines[index], _SPACING_TYPES):
        index += 1
    return inlines[index:]


def _bibliographic_citation_ids(node):
    """Return citation IDs that are not figure/table cross-references."""
    found = []

    def collect(item):
        if isinstance(item, Cite):
            found.extend(
                citation.id
                for citation in item.citations
                if not re.match(r'^(?:fig|tbl)[\-:]', citation.id)
            )
        if hasattr(item, 'content'):
            for child in item.content:
                collect(child)

    if isinstance(node, (list, ListContainer)):
        for item in node:
            collect(item)
    else:
        collect(node)
    return list(dict.fromkeys(found))


def _reject_bibliographic_caption_citations(caption, context):
    citation_ids = _bibliographic_citation_ids(caption)
    if citation_ids:
        rendered_ids = ', '.join(f'@{citation_id}' for citation_id in citation_ids)
        raise RuntimeError(
            f'{context} caption contains bibliographic citation(s) {rendered_ids}. '
            'Caption citations cannot be resolved after raw JATS figure/table '
            'conversion; move the citation to adjacent body text.'
        )


def _split_explicit_figure_caption(caption, expected_number):
    """Split a leading Strong title marker from explanatory caption prose."""
    inlines = _strip_crossref_figure_prefix(
        _caption_inlines(caption), expected_number
    )
    if not inlines:
        return [], []
    if not isinstance(inlines[0], Strong):
        return inlines, []

    title = list(inlines[0].content)
    prose = _trim_leading_spacing(inlines[1:])

    # The templates conventionally put the full stop just outside ``**``.
    # Move it (or another title delimiter) into the JATS title exactly once.
    if prose and isinstance(prose[0], Str) and prose[0].text:
        token = prose[0].text
        punctuation = token[0]
        if punctuation in _TITLE_PUNCTUATION:
            title_text = ''.join(stringify(inline) for inline in title).rstrip()
            if not title_text.endswith(punctuation):
                title.append(Str(punctuation))
            if len(token) == 1:
                prose.pop(0)
            else:
                prose[0] = Str(token[1:])
            prose = _trim_leading_spacing(prose)

    return title, prose


def _render_inline_groups_to_jats(groups, doc):
    """Render inline groups with Pandoc's JATS writer and unwrap their ``p``s.

    Using the writer here preserves links, escaping, italics, super/subscripts,
    code, and other inline JATS rather than maintaining a lossy local renderer.
    """
    nonempty_groups = [list(group) for group in groups if group]
    if not nonempty_groups:
        return []
    # JSON round-tripping drops parent links, unlike ``deepcopy`` on Panflute
    # nodes, so rendering the fragments cannot disturb the source Figure tree.
    cloned_groups = [
        json.loads(
            json.dumps([inline.to_json() for inline in group]),
            object_hook=from_json,
        )
        for group in nonempty_groups
    ]
    blocks = [Plain(*group) for group in cloned_groups]
    fragment = Doc(*blocks, api_version=doc.api_version)
    rendered = convert_text(
        fragment,
        input_format='panflute',
        output_format='jats',
        extra_args=['--wrap=none'],
    ).strip()
    paragraphs = re.findall(r'<p(?:\s[^>]*)?>(.*?)</p>', rendered, flags=re.S)
    if len(paragraphs) != len(nonempty_groups):
        raise RuntimeError(f'Could not unwrap Pandoc JATS caption output: {rendered}')
    return [paragraph.strip() for paragraph in paragraphs]


def caption_to_jats_text(caption, doc, context):
    """Return a complete caption as inline JATS."""
    _reject_bibliographic_caption_citations(caption, context)
    rendered = _render_inline_groups_to_jats([_caption_inlines(caption)], doc)
    return rendered[0] if rendered else ''


def figure_caption_to_jats(caption, doc, figure_number):
    """Return the explicit Markdown title and optional prose as inline JATS."""
    _reject_bibliographic_caption_citations(caption, f'Figure {figure_number}')
    title, prose = _split_explicit_figure_caption(caption, figure_number)
    rendered = _render_inline_groups_to_jats([title, prose], doc)
    if not rendered:
        return '', ''
    return rendered[0], rendered[1] if prose else ''


# ------------------------------------------------------------------
# prepare pass – map source ids to document-order JATS ids ------------
# ------------------------------------------------------------------

fig_rx = re.compile(r'fig[\-:].*?(\d+)')
legacy_table_id_rx = re.compile(r'tbl:table\d+$', re.IGNORECASE)

# Populated for each document in ``prepare``. Markdown identifiers remain
# semantic (for example ``tbl:ebp-summary``); the compact JATS ids are an
# output concern and are assigned from document order.
reference_targets = {}


def _register_target(source_id, target_id, kind):
    if not source_id:
        return
    if source_id in reference_targets:
        print(
            f'warning: duplicate {kind} identifier {source_id!r}; '
            f'cross-references will use {reference_targets[source_id]}',
            file=sys.stderr,
        )
        return
    reference_targets[source_id] = target_id

    if kind == 'table' and legacy_table_id_rx.fullmatch(source_id):
        print(
            f'warning: legacy table identifier {source_id!r}; use a stable '
            'semantic identifier such as "tbl:assembly-statistics". '
            'Conversion will continue for compatibility.',
            file=sys.stderr,
        )


def prepare(doc):
    reference_targets.clear()
    table_number = 0

    def rename(elem, _):
        nonlocal table_number

        if isinstance(elem, Table):
            table_number += 1
            source_id = elem.identifier or ''
            target_id = f'T{table_number}'
            _register_target(source_id, target_id, 'table')
            elem.identifier = target_id
            return

        if hasattr(elem, 'identifier') and elem.identifier:
            source_id = elem.identifier
            m = fig_rx.match(elem.identifier)
            if m:
                target_id = f"f{m.group(1)}"
                _register_target(source_id, target_id, 'figure')
                elem.identifier = target_id

    # Walk body blocks only. pandoc-crossref adds a metadata template that
    # itself contains a Table node; counting metadata would shift every JATS
    # table target by one.
    for block in doc.content:
        block.walk(rename, doc)

# ------------------------------------------------------------------
# main action pass --------------------------------------------------
# ------------------------------------------------------------------

def _xref_inline(target_id, display_text):
    ref_type = 'fig' if target_id.startswith('f') else 'table'
    fallback_label = 'Figure' if ref_type == 'fig' else 'Table'
    fallback_text = f'{fallback_label} {target_id[1:]}'
    text = (display_text or fallback_text).replace('\u00a0', ' ')
    return RawInline(
        f'<xref ref-type="{ref_type}" rid="{target_id}">'
        f'{escape_xml(text)}</xref>',
        format='jats',
    )


def action(elem, doc):
    # 1) Cite-based figure/table references ---------------------------------
    if isinstance(elem, Cite):
        out = []
        for citation in elem.citations:
            target_id = reference_targets.get(citation.id)
            if not target_id:
                continue
            out.append(_xref_inline(target_id, ''))
        if out:
            return out

    # 2) @ref links ----------------------------------------------------------
    if isinstance(elem, Link) and elem.url.startswith('#'):
        target = elem.url[1:]
        target_id = reference_targets.get(target)
        if target_id:
            return _xref_inline(target_id, stringify(elem).strip())

    # 3) Figure objects -------------------------------------------------------
    if isinstance(elem, Figure):
        m = re.match(r'([fT])(\d+)', elem.identifier or '')
        if not m:
            return
        prefix, idx = m.groups()
        rid   = f"{prefix}{idx}"
        text  = f"{'Figure' if prefix=='f' else 'Table'} {idx}"

        parts = [f'<fig position="float" fig-type="figure" id="{rid}">',
                 f'<label>{text}. </label>']

        # A leading Markdown Strong span is the author-controlled boundary
        # between the short caption title and its explanatory prose.
        if elem.caption:
            cap_title, cap_prose = figure_caption_to_jats(elem.caption, doc, idx)
            if cap_title:
                caption_parts = [f'<caption><title>{cap_title}</title>']
                if cap_prose:
                    caption_parts.append(f'<p>{cap_prose}</p>')
                caption_parts.append('</caption>')
                parts.append(''.join(caption_parts))

        # graphic ------------------------------------------------------------
        img = find_first_image(elem)
        if img is not None:
            href = img.url
            if href.lower().endswith('.png'):
                href = href[:-4] + '.gif'
            href = escape_xml(href, quote=True)
            graphic_id = f"figure{idx}"
            parts.append(f'<graphic id="{graphic_id}" xlink:href="{href}" />')

        parts.append('</fig>')
        return RawBlock('\n'.join(parts), format='jats')

    # 4) Table objects – keep full table, just fix caption ----------------
    if isinstance(elem, Table):
        # Identifier already shortened in prepare()
        m = re.match(r'T(\d+)', elem.identifier or '')
        if not m:
            return
        idx = m.group(1)

        # ------- caption: replace the single Para with a RawBlock ----------
        if elem.caption:
            cap_text = caption_to_jats_text(elem.caption, doc, f'Table {idx}')
            elem.caption.content = [RawBlock(             # ← replaces <p> … </p>
                f'<title>{cap_text}</title>', # ← becomes <title> … </title>
                format='jats'                              #     seen verbatim by the writer
            )]

        return None        # keep the original Table element



    return None

if __name__ == '__main__':
    run_filter(action, prepare=prepare)
