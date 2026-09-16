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

# JATS XML for Wellcome Open Research (after benchmarking has been rendered)
bin/gn-jats ilActPoly1.md ilActPoly1.xml ilActPoly1.benchmarking.xml "Darwin Tree of Life"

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
`profiles/wellcome-genome-notes/1.4.3.json`. Its provenance and human-readable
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

## Automated benchmarking and batch API submission

The normal production entry point is one command. A run without `--submit`
does all network accession checks, benchmarking, JATS creation, DTD validation,
profile validation and ZIP packaging, but sends nothing to Wellcome Open
Research:

```bash
bin/gn-batch /path/to/my_batch
```

When every note passes and the output has been reviewed, use the same command
with the explicit live-submission flag:

```bash
export GOOGLE_SERVICE_ACCOUNT_JSON='/path/to/google-service-account.json'
bin/gn-batch /path/to/my_batch --submit
```

If `WOR_API_PASSWORD` is not already set, `gn-batch` asks twice for the normal
WOR login password in the Terminal with input hidden and proceeds only when the
entries match. Do not base64-encode it: the workflow constructs the Basic
authorization value in memory. The password is not stored by the workflow.

The live endpoint and shared submitter/authentication email are visible in
`config/batch.toml`; no password is stored in this repository or in a receipt.
The authorization header is built in memory from
`tol-genome-note@sanger.ac.uk` and `WOR_API_PASSWORD`.

### Batch folder layout

Put each generated Genome Note in one immediate subfolder. The workflow reads
the structured context JSON produced with the note, so routine batches need no
hand-entered benchmarking file:

```text
my_batch/
  wor-batch.toml
  Acompsia_subpunctella/
    ilAcoSubp1.md
    PRJEB96678_context.json
    intro.bib
    Fig_1.gif
    Fig_1.tif
    ...
  Another_species/
    xxAnoSpec1.md
    PRJEB12345_context.json
    ...
```

Every batch must contain `wor-batch.toml`, copied from
`examples/wor-batch.toml`. It explicitly identifies the WOR gateway area for
manual production routing:

```toml
[submission]
gateway_area = "Project Psyche"
```

Keep one gateway area per batch. The generated JATS retains
`gateway=treeoflife` and adds `<!-- Gateway area: Project Psyche -->` beside
that metadata. Generation fails if the batch setting is absent, empty, unsafe
for an XML comment, or missing from the final JATS.

For every note, the script checks that the ENA study, raw reads and assemblies
are public; verifies the reported EBP metric against its reference standard;
requires the reported *k*-mer completeness to exceed 90%; and applies the BUSCO
threshold only to the assembly proposed as the reference genome. For two or
more haplotype assemblies, the *k*-mer check requires
`combined_kmer_completeness`; it never substitutes either haplotype's
individual value. Single and haploid assemblies use their reported primary
assembly value. This gate is identical for plants and other taxa. Plantae
contexts use total complete BUSCOs (`C > 90%`) because expected
polyploid duplication makes the single-copy component unsuitable as a general
plant gate. Other contexts retain the complete-and-single-copy threshold
`S > 90%`. Plantae is recognised from NCBI kingdom taxid 33090 or an exact
`Plantae`/`Viridiplantae` kingdom or lineage token; an unclassified context
falls back conservatively to `S`. For a phased assembly, the reference is
resolved by matching `assembly_name` to exactly one haplotype assembly name;
generation stops instead of guessing if the mapping is absent or ambiguous.
BUSCO `C`, `S`, and `D` are all reported, but `D` has no independent pass/fail
threshold. The other haplotype's BUSCO result does not affect the decision.
For all taxa, the BUSCO paragraph and JSON evidence also report the lineage
dataset (including its OrthoDB release) and BUSCO software version for those
reference-assembly scores. Assembly-specific metadata takes precedence;
unprefixed metadata can fill gaps only for haplotype 1 or primary assemblies.
ALG datasets and local software-version lists are not used for this purpose.
Missing metadata is printed as `not reported`, without changing the score or
pass/fail threshold. Correct missing values in the source context, or provide
`lineage` and `version` alongside scores in `[[benchmarking.busco]]` overrides.
Overrides are independent assessments and do not inherit metadata from the
generated scores.
The script stops the entire batch before submission if any note fails
preparation or validation.
The EBP sentence is assembly-aware: phased records say `Haplotype 1`, while
unphased primary/alternate records say `The primary assembly`.
Its Q component continues to use the reference assembly's QV (haplotype 1 for
the current phased notes, or the primary assembly). The *k*-mer gate uses the
combined Merqury value when multiple haplotype assemblies are reported.

The agreed reviewer wording is deliberately kept in the editable
`templates/automated_benchmarking.xml` file. If an unusual old context JSON
needs correction, copy `examples/benchmarking.toml` into that note folder and
edit only the values that need overriding.

Each figure must have both a GIF and a matching TIFF in its note folder (for
example, `Fig_1.gif` and `Fig_1.tif`). The JATS references the GIF, while the
flat submission ZIP contains both files. Packaging fails before submission if
either member of a figure pair is missing; alternate PNG and SVG files are not
included.

### Results and safe retries

Generated material is written under `my_batch/_wor_output/<ToLID>/`, including
the rendered benchmarking XML and JSON evidence, final JATS, flat submission
ZIP, profile report, DTD report, logs and immutable API receipts. A concise
`my_batch/_wor_output/batch_results.csv` summarizes the batch.

Each API attempt, including its gateway area, is also appended to the `WOR API submissions` tab in the
existing `_ToL Genome Note Editor - master tracker and records` spreadsheet.
If that write fails after an accepted API response, the local receipt remains;
re-running the same command synchronizes the receipt without resubmitting the
package. A changed package with a previous accepted receipt is blocked unless
`--resubmit` is given explicitly.

DTD validation uses the configured remote JATS validator and therefore sends
the generated article XML to that service. The API response, status and IDs are
recorded, but authentication headers and passwords are never retained.
