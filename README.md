# data_note_pandoc

Pandoc filters, templates, and wrapper scripts for converting genome note
Markdown files to docx, pdf and JATS-XML files.

## Dependencies

- [Pandoc](https://pandoc.org/) 3.x
- [pandoc-crossref](https://github.com/lierdakil/pandoc-crossref)
- [panflute](https://github.com/sergiocorreia/panflute) (`pip install panflute`)
- XeLaTeX (for PDF output)



## Repository layout

```
bin/          wrapper scripts (including gn-jats and gn-jats-validate)
filters/      Lua and Python Pandoc filters
profiles/     versioned journal/importer contracts and rule provenance
templates/    LaTeX template, JATS-XML template, DOCX reference doc, CSL, fonts
tests/        regression fixtures for publisher-specific rules
validators/   executable profile-aware preflight checks
```


## Usage

All scripts take the input `.md` file as the first argument and derive the
output filename automatically. An explicit output path can be given as a
second argument.

```bash
# PDF via XeLaTeX
bin/gn-pdf ilActPoly1.md

# DOCX for review (figures and tables inline)
bin/gn-docx-review ilActPoly1.md

# DOCX for submission (figures and tables at end)
bin/gn-docx-sub ilActPoly1.md

# JATS XML for Wellcome Open Research
bin/gn-jats ilActPoly1.md

# Re-run the importer-profile preflight, optionally against the final ZIP
bin/gn-jats-validate ilActPoly1.xml
bin/gn-jats-validate ilActPoly1.xml Species_name.zip --json-out preflight.json
```

## Filter order

Filter order matters and must not be changed.

**JATS pipeline:**
1. `normalize_pandoc_inputs.lua` — rewrites BibTeX italic markers; promotes table IDs
2. `pandoc-crossref` — resolves `@fig:` / `@tbl:` cross-references
3. `fix-figtbl-xref.py` — converts figure/table elements to raw JATS blocks and
   maps semantic Markdown table IDs to document-order JATS targets, and maps
   the leading bold caption marker to `<title>` plus explanatory `<p>`
4. `--citeproc` — processes citations using BibTeX input and CSL
5. JATS writer using Pandoc and an XML template
6. `postprocess-jats.py` — sorts and styles references, limits displayed author
   lists to three plus `<etal/>`, retains a warning-producing legacy caption
   fallback, and normalizes unsafe spacing
7. `gn-jats-validate` — enforces the versioned Wellcome Genome Notes importer
   profile; `gn-jats` stops with a non-zero status if this preflight fails

The current publisher-specific contract is
`profiles/wellcome-genome-notes/1.3.0.json`. Its provenance and human-readable
rule register are in `profiles/wellcome-genome-notes/RULES.md`. This profile is
an additional check and does not replace ordinary JATS DTD validation.

`bin/gn-jats` always uses the tracked canonical template at
`templates/tol_jats_publishing.xml`. The old
`~/genome_note_templates/tol_jats_publishing.xml` path is only a compatibility
symlink for historical commands; it is not a second editable template.

Run the profile and post-processor regression suite with:

```bash
python3 -m unittest discover -v
```

**DOCX submission pipeline:**
1. `inject_frontmatter.lua` — injects styled author/affiliation/grant block
2. `pandoc-crossref`
3. `extract_figs_tables.lua` — moves figures and tables after references
4. `--citeproc`

**DOCX review pipeline:** same as submission but without `extract_figs_tables.lua`.

**PDF pipeline:** `pandoc-crossref` → `--citeproc` → XeLaTeX.



## Figure-caption authoring

Mark the short, main part of every figure caption with a leading bold span:

```markdown
![**Hi-C contact map of the *Species name* genome assembly**. Assembled chromosomes are shown in order of size.](Fig_3_Pretext.gif){#fig:Fig_3_Pretext}
```

This single marker serves both outputs: it makes the main caption bold in the
local PDF/DOCX and tells the JATS filter to generate:

```xml
<caption><title>Hi-C contact map of the <italic>Species name</italic> genome assembly.</title><p>Assembled chromosomes are shown in order of size.</p></caption>
```

The filter deliberately removes `<bold>` from the JATS `<title>` because the
journal styles the title automatically. Put the delimiter immediately after
the closing `**`; a delimiter already inside the marker is also accepted. For
a title-only caption, make the whole caption bold. A bold span later in the
explanatory prose is not treated as the title marker.

Older unmarked multi-sentence captions remain convertible: the post-processor
uses its safe first-sentence fallback and prints a warning naming the figure.
Correct the Markdown marker before preparing a new submission batch rather
than relying on that fallback.

Do not put bibliography citations such as `[@smith2020]` inside figure or table
captions. Figures/tables become raw JATS before the outer cite processor runs,
so the filter stops with a named error instead of allowing an unresolved
citation into a submission. Put the citation in adjacent body text.

## Table identifiers

Use semantic source identifiers such as `{#tbl:assembly-statistics}` and
`[@tbl:assembly-statistics]`. The JATS filter assigns `T1`, `T2`, and so on in
document order and makes each `<xref>` point to that generated
`<table-wrap>`. Optional tables can therefore be inserted or omitted without
changing the semantic target of later references.

Legacy identifiers matching `tbl:tableN` still convert, but the filter emits a
migration warning. This is deliberately non-fatal for completed Genome Notes;
new templates and fixtures must use semantic IDs.
