# Wellcome Open Research Genome Notes importer profile

Current machine profile: `1.4.8.json`

Profile ID: `wellcome-open-research.genome-notes`

Effective date: 2026-11-20

This is the publisher/importer contract used in addition to ordinary JATS
Publishing 1.2 validation. A document can be valid JATS and still fail this
profile.

## Source register

| Source ID | Evidence | SHA-256 |
|---|---|---|
| `publisher-template` | `/Users/kh18/2026_Testing_the_API/NewTemplate.xml` | `5b219bbe7ae3b08f579f3eeca2a29db91d6325f2f875d07f0dbfaf87d8428a79` |
| `publisher-feedback` | `/Users/kh18/2026_Testing_the_API/FeedbackToL.xml` | `7c6cc1a031eaeacf01248342754c1f56159e1e3e4e19def4d8063263c33bbff0` |
| `api-correspondence` | `/Users/kh18/2026_Testing_the_API/RE: Testing submission API [EXT].pdf`; correction from Vasudha dated 2025-05-23 | `bc1b3c7f5a09f3279b2ebbf6bf11b9382e01b056a66a6c8bf6d9ea14edba7eda` |
| `reference-style` | `/Users/kh18/2026_Testing_the_API/Standard Ref Styles.xml` | `ae4391ba6cdbc27d84f1acbc6703bbc333d00a7318694de21881ec947eae1e4e` |
| `collective-author-email` | Mike's UAT email supplied with the 2026-07-27 test request; archive a local copy when available | not locally archived |
| `uat-feedback-2026-07-29` | Mike's UAT feedback supplied in the conversation on 2026-07-29; archive a local copy when available | not locally archived |
| `uat-follow-up-2026-08-13` | Mike's follow-up instruction, supplied in the conversation on 2026-08-13, that the automated peer-review text cannot cross-reference the article table | not locally archived |
| `launch-day-name-reversion-2026-08-19` | User instruction to restore the publisher-template and successful-UAT personal-name markup for Automated Benchmarking while retaining the no-table-reference rule | conversation; supported by `publisher-template` and `uat-source-xml` |
| `production-submitter-and-benchmarking-2026-08-31` | Wellcome Open Research production endpoint/authentication instruction plus Mark Blaxter's agreed Automated Benchmarking wording and competing-interests statement, supplied by the user on 2026-08-31 | conversation |
| `production-image-pair-2026-09-01` | User confirmation that every submitted figure must be packaged in both GIF and TIFF formats | conversation; confirmed by all locally archived UAT/API submission ZIPs |
| `production-gateway-area-2026-09-01` | User instruction that the top-level `treeoflife` gateway is supplemented by a human-readable project gateway-area comment for WOR's manual production routing | conversation; existing Darwin Tree of Life comment in the submission template |
| `production-review-label-2026-09-03` | User instruction to identify the automatically generated report explicitly as the Automated Benchmarking peer-review report, so it cannot be mistaken for the Genome Note if WOR also renders the footnote on the main article page | conversation; observed production rendering of article 11-568/v1 |
| `busco-single-copy-gate-2026-09-03` | User instruction, following review of the EBP standard, that Automated Benchmarking applies the complete-and-single-copy BUSCO threshold (`S > 90%`); complete and duplicated BUSCOs remain reported, with no independent threshold on `D` | conversation; EBP Assembly Standards v7 |
| `reference-only-busco-2026-09-04` | User instruction that Automated Benchmarking assesses and reports BUSCO only for the assembly proposed as the reference genome; the other haplotype does not affect the decision. The EBP Q component remains the haplotype 1 or primary-assembly QV, while Merqury k-mer completeness uses the combined value. | conversation |
| `plantae-complete-busco-gate-2026-09-08` | User instruction that Automated Benchmarking must use total complete BUSCOs (`C > 90%`) for anything in Plantae, because complete-and-single-copy BUSCOs are not a suitable universal plant benchmark. The plant-specific report wording changes only the decision sentence; C, S, and D remain reported. | conversation; demonstrated by polyploid plant assemblies |
| `manuscript-busco-benchmarks-2026-10-05` | User instruction to align manuscript tables with `S > 90%` for non-plants and `C > 90%` for plants, remove the independent duplicated-BUSCO threshold, explain the plant adaptation, and allow no biological exceptions for non-plants. | conversation; Howe et al. (2026), arXiv:2610.03075v1 |
| `production-api-country-validation-2026-09-14` | The production importer rejected *Euchloe insularis* with HTTP 400 and `Field countryCode is required` when one affiliation lacked a country element. | submission receipt for `ilEucInsu1` dated 2026-09-14 |
| `ebp-kmer-completeness-gate-2026-09-16` | User instruction that Automated Benchmarking must require *k*-mer completeness greater than 90% for plants and other taxa, using the combined-assembly value whenever two or more haplotypes are reported. | conversation; EBP Assembly Standards |
| `production-corresponding-author-gate-2026-11-03` | User instruction that the automated submission route must reject a Genome Note without a corresponding author, following the omitted Mark L. Blaxter tag in the Pamponerus germanicus submission and WOR's request to resubmit. | conversation |
| `production-collective-correspondence-2026-11-06` | User correction that a collective corresponding author is normal for these Genome Notes and must satisfy the correspondence requirement. | conversation |
| `production-grant-statements-2026-11-16` | WOR reported that articles 28386–28395 showed only the funder-role sentence. In the 2026-11-12 chat “Sync review DOCX to Markdown”, Codex removed the italic wrapper around the separate role sentence; all ten accepted Psyche packages contain that changed format. Direct verification of `NewTemplate.xml` lines 181–183 confirms one plain grant narrative and a separate italic role statement when applicable, with an explicit instruction not to append it to the first statement. Restore that publisher structure and require every structured award ID in the grant narrative. The initial single-statement proposal was withdrawn before any submission. The exact importer mechanism remains inferred. | `publisher-template`; recorded file-change item `exec-3309e8bd-6432-43d3-869f-9804c77a9db3` in chat `01a1cf18-da91-7c12-879b-3a9e8804b6ed`; user-supplied publisher email; receipt-matched XML and ZIPs in `/Users/kh18/Documents/GN_submitted_November/12Nov_Psyche_sub/_wor_output/` |
| `production-api-affiliation-city-2026-11-19` | WOR rejected the *Tarachidia candefacta* submission with HTTP 400 and `Field place is required`. The submitted XML had one author affiliation without a city. The user confirmed every affiliation must have a city before submission. | receipt for `ilTarCand1` dated 2026-11-19, submitted XML, user instruction dated 2026-11-20 |
| `bryophyte-busco-gate-2026-12-01` | User instruction to use single-copy BUSCO completeness for the three bryophyte divisions and use `viridiplantae_odb12` for moss and liverwort benchmarking. | conversation and [Zhou et al.](https://doi.org/10.1016/j.jgg.2025.07.009) |
| `plantae-complete-busco-restored-2026-12-03` | User instruction to restore total BUSCO completeness (`C > 90%`) for all Plantae after reviewing duplication in moss Viridiplantae assessments. Mosses and liverworts continue to use `viridiplantae_odb12`. | conversation |
| `bryophyte-uli-reference-2026-12-03` | User instruction to use `5.C.Q40` for documented PacBio ULI sequencing in mosses, liverworts and hornworts, and identify that standard in the automated report. | conversation |
| `uat-rendered-pdf` | `/Users/kh18/2026_Testing_the_API/Jul26PDF.pdf` | `7ed498b3bb73981a3fbcfa9ed0e3d1f05ff61c1b3ec7b10dac85fe52e7ae2d26` |
| `uat-source-xml` | `/Users/kh18/Documents/Psyche_2026/Dysauxes_ancilla_drafted/Dysauxes_ancilla/ilDysAnci1.xml` | `8bef4a91e2ed96749556516949fc691074eac965b88b9591414cb6898ec291e4` |
| `published-example-11-481-v1` | Wellcome Open Research article 11-481/v1 (`wellcomeopenresearch_11-481_v1.xml` and `.pdf` under `/Users/kh18/2026_Testing_the_API/`), retrieved 2026-07-29 | XML: `cdf23e458cba6afc2742a8227fd26157ab29bc5c42312f49972b2fce43e98b7e`; PDF: `d4ad441c7f14b6642e9301c85f7c4e7f2ba7e39b69f1f4ba55ee88d9af4b88e2` |

The hashes identify the exact evidence files used to create this profile. If a
publisher supplies revised instructions, retain the old JSON profile and add a
new version rather than editing a profile already used for submissions.

## Enforced rules

| Rule | Requirement | Source |
|---|---|---|
| `WGN-001` | Use the JATS Publishing 1.2 doctype and the journal-supplied root namespaces. | `publisher-template` |
| `WGN-002` | Root article type is exactly `other`. | `publisher-template` |
| `WGN-003` | Journal ID is `Wellcome Open Res` (`pmc`) and electronic ISSN is `2398-502X`. | `publisher-template` |
| `WGN-004` | The complete article-category block, its order, attributes, text, and capitalisation match the profile exactly. | `publisher-template`, `api-correspondence` |
| `WGN-005` | Required custom metadata is `gateway=treeoflife` and `articletype=genome-notes`. | `publisher-template` |
| `WGN-006` | The configured submitter identity and shared submission email are present exactly once. | `publisher-template` |
| `WGN-007` | `surname`, `given-names`, `collab`, and `email` values contain no physical line break. | `collective-author-email` |
| `WGN-008` | Every author contributor contains either a personal `name` or a `collab`, but not both. | `publisher-template`, `reference-style` |
| `WGN-009` | CRediT roles use `<role content-type="http://credit.niso.org/">` and an approved exact display term. | `publisher-feedback` |
| `WGN-010` | Every affiliation has a country element whose country attribute is two uppercase letters; `UK` is rejected and `GB` is used for the United Kingdom. | `api-correspondence`, `production-api-country-validation-2026-09-14` |
| `WGN-011` | The artificial `Main body` wrapper is absent. Section elements are at most two levels deep; level-three headings are styled paragraphs. | `publisher-feedback`, `api-correspondence` |
| `WGN-012` | Reference IDs are ordered `pmid`, `doi`, `pmcid`; corporate authors use `collab`, not `string-name`; DOI links are represented as `pub-id`. | `publisher-feedback`, `reference-style` |
| `WGN-013` | Every graphic has a unique ID and a local `xlink:href`; table column-width hints are absent. | `api-correspondence` |
| `WGN-014` | The automated reviewer sub-article and its required metadata are present. | `publisher-template` |
| `WGN-015` | Submission ZIPs are flat, contain exactly one XML identical to the validated file, contain every referenced graphic, pass ZIP integrity checks, and exclude macOS metadata. | `api-correspondence` |
| `WGN-016` | Figure captions contain one short `<title>` followed by optional explanatory `<p>` text. The title is not wrapped in `<bold>` because the journal styles it automatically. | `uat-feedback-2026-07-29`, `publisher-template`, `published-example-11-481-v1` |
| `WGN-017` | Reference display lists at most three direct author entries (`name` or `collab`). When a source has four or more authors, generation retains the first three and appends exactly one terminal `<etal/>`. Exactly three-author sources remain valid without `<etal/>`. | `reference-style`, `uat-feedback-2026-07-29` |
| `WGN-018` | Historical profile 1.1.0 only: the automated review mentions `Table 4` as plain text, not as an `<xref>` jump link. | `uat-feedback-2026-07-29` |
| `WGN-019` | Do not emit U+00A0 or U+202F, which rendered as `#` in UAT. Use comma thousands grouping and an ordinary ASCII space between values and units. | `uat-source-xml`, `uat-rendered-pdf`, `publisher-template` |
| `WGN-020` | Historical profile 1.2.0 only: the automated reviewer is the collective `<collab>Automated Benchmarking</collab>`, its review body is non-empty, and that body contains neither table cross-reference markup nor prose referring to a table. | `uat-follow-up-2026-08-13` |
| `WGN-021` | The automated reviewer uses the personal-name structure `<name><surname>Benchmarking</surname><given-names>Automated</given-names></name>`, its review body is non-empty, and that body contains neither table cross-reference markup nor prose referring to a table. | `launch-day-name-reversion-2026-08-19`, `publisher-template`, `uat-source-xml` |
| `WGN-022` | The submission contributor is the shared identity `<surname>Sanger</surname><given-names>Tree of Life Team</given-names>` with `tol-genome-note@sanger.ac.uk`. | `production-submitter-and-benchmarking-2026-08-31` |
| `WGN-023` | The automated report contains the agreed opening and decision paragraphs exactly, carries the Tree of Life competing-interests statement explicitly identifying it as the Automated Benchmarking peer-review report, and contains no external linkout or Zenodo reference. | `production-submitter-and-benchmarking-2026-08-31`, `production-review-label-2026-09-03` |
| `WGN-024` | Every locally referenced figure is a GIF and the flat submission ZIP also contains a matching TIFF file with the same filename stem. | `production-image-pair-2026-09-01` |
| `WGN-025` | The `gateway=treeoflife` custom metadata contains exactly one non-empty `Gateway area` XML comment; batch generation requires an explicit area and records it in the batch results, receipt and tracker. | `production-gateway-area-2026-09-01` |
| `WGN-026` | Automated Benchmarking requires reported *k*-mer completeness greater than 90% for all taxa. Where two or more haplotype assemblies are reported, the combined-assembly value is mandatory. The report and JSON evidence record the value used. | `ebp-kmer-completeness-gate-2026-09-16` |
| `WGN-027` | The main article has at least one `contrib` with `contrib-type="author"`, exactly `corresp="yes"`, a non-empty personal `name` or collective `collab`, and a direct plausible `email` without whitespace. Main-author `corresp` values, when present, are exactly `yes` or `no`; only `yes` counts. Submitters and reviewer contributors cannot satisfy this rule. Multiple corresponding authors are allowed. | `production-corresponding-author-gate-2026-11-03`, `production-collective-correspondence-2026-11-06` |
| `WGN-028` | The main article contains one funding group with one direct plain-text grant statement. When applicable, the standard funder-role sentence follows in its own funding statement, wholly wrapped in one italic element, as required by the publisher. Reject missing or empty grant narratives, combined grant and role text, duplicate narratives, and a plain or misplaced separate role statement. Every non-empty structured award ID must appear as a complete identifier in the grant narrative. | `publisher-template`, `production-grant-statements-2026-11-16` |
| `WGN-029` | Every supplied main-article affiliation contains a direct `<city>` element with non-whitespace text. A collective-only byline may omit affiliations. An article with a named author requires at least one affiliation. | `production-api-affiliation-city-2026-11-19`, [published collective-only example](https://wellcomeopenresearch.org/articles/11-383/v1/xml) |

The validator also retains bibliography hygiene checks that prevent known
reference-conversion problems before JATS generation.

## Local pre-submission source requirements

Before JATS conversion or packaging, `gn-batch` requires every personal entry
in the Markdown `author:` and `last-author:` metadata to contain a non-empty,
plausible email address with no whitespace or line breaks. Collective authors
under `collab:` require an email when marked as corresponding. At least one
personal `author:` or `last-author:` entry, or collective `collab:` entry, must
carry `corresp: 'yes'` with a non-empty name and plausible email; use a quoted
value so the intended marker is explicit. Collective authors also accept YAML
boolean markers (unquoted `yes` / `no`), normalized to JATS `yes` / `no`.
This is checked before conversion or
packaging. The generated main-article XML must independently pass `WGN-027` in
the current profile, including when an existing package is checked again before
submission. Submitter and reviewer flags cannot replace a main-article
corresponding author.

## Automated benchmarking workflow policy

The built-in default has been `6.C.Q40` since 2026-10-10. The workflow
records saved context standards and per-note overrides as ignored inputs.
From 2026-12-03, Bryophyta, Marchantiophyta and Anthocerotophyta with
documented PacBio ULI sequencing use `5.C.Q40`, independent of extraction
yield and the observed EBP metric. For other taxa, the workflow applies
`5.C.Q40` only when contig continuity is the failing EBP component and both
PacBio ULI sequencing and a linked, valid DNA extraction yield satisfying
`0 < yield < 100 ng` are documented. All four benchmarking checks apply under
either standard.

The accepted field for the yield-based exception is
`extraction_container_yield_ng`, with extraction identity
matching the available PacBio run and library links. Missing or ambiguous
relationships, conflicting yields, multiple extractions/containers, unresolved
per-library review warnings, or invalid values block the automatic exception.
Generic `dna_yield_ng` has mixed extraction/post-shearing provenance and is not
accepted as a substitute, nor are RNA yield, concentration or library input.
Exactly 100 ng is excluded from the yield-based exception.
This implements the user's conservative local routing policy; extraction yield
is evidence for limited material, not proof of a species-wide biological limit.

Decision evidence records both benchmarks, the policy version, ULI metadata,
yield source, extraction identity and reason, including failed metric checks.
Passing reports identify `5.C.Q40` as the reference standard for ultra-low
input sequencing. These changes
belong to workflow policy and report content; existing versioned importer
profiles and historical submission records remain immutable.

Effective 2026-09-04, the batch workflow applies the BUSCO check only to the
assembly proposed as the reference genome. For phased assemblies, it resolves
that assembly by matching `assembly_name` to exactly one haplotype assembly
name and stops rather than assuming haplotype 1 if the mapping is unclear. The
other haplotype's BUSCO result is not used for the decision or repeated in the
Automated Benchmarking report.

All Plantae, including Bryophyta, Marchantiophyta and Anthocerotophyta, default
to total BUSCO completeness (`C > 90%`). Plantae is recognised from NCBI
kingdom taxid 33090. Other taxa use the complete single-copy threshold
(`S > 90%`). Moss and liverwort reports require `viridiplantae_odb12` for the
proposed reference assembly. The workflow identifies these divisions from exact
NCBI lineage names or the context's `bryophyte_division` field. Hornworts use
their selected lineage dataset. Both paths report `C`, `S` and `D`, with no independent
threshold for `D`. The EBP Q component continues
to use the reference assembly's QV. For all taxa, *k*-mer completeness must be
greater than 90%; the combined Merqury value is mandatory when two or more
haplotype assemblies are reported. These are algorithm and report-wording rules in
`workflow/batch.py`, not additional JATS importer constraints in the versioned
JSON profile. Manuscript EBP summary tables show the applicable default
threshold. The table note explains the total-completeness adaptation where
that default applies. Automated Benchmarking evaluates the selected values
from the context or an explicit `benchmarking.toml` override.

Effective 2026-09-13, Automated Benchmarking reports the BUSCO software version
and lineage dataset for the selected reference-assembly scores for all taxa.
These fields are also included in the JSON evidence. Use assembly-specific
metadata; unprefixed fields may fill gaps for haplotype 1 or primary assemblies,
but never for another haplotype. Do not substitute ALG datasets or the local
software table's version list. Overrides carry their own `lineage` and `version`.
Missing optional metadata is displayed as `not reported`. Moss and liverwort
overrides must include the required lineage for their scores.

### Source authoring convention for WGN-016

The canonical Markdown form is
`![**Main caption title**. Explanatory text.](figure.gif){#fig:Fig_N}`.
The leading `Strong` span is an author-controlled semantic boundary as well as
the bold styling used in local PDF/DOCX output. The JATS figure filter unwraps
that span into `<title>` and moves the remaining inlines into `<p>`, preserving
inline JATS such as italics and external links. Title-only captions mark the
whole caption. Unmarked legacy multi-sentence captions use a warning-producing
first-sentence fallback; the fallback is migration support, not the normal
batch-authoring method. Bibliographic citations are not supported inside raw
figure/table captions and generation fails explicitly if one is found; cite
the source in adjacent body text.

`WGN-017` is the selected Genome Notes display convention. The publisher's
reference guide says three authors plus `<etal/>` is usual rather than an
absolute importer requirement. A final XML file cannot reveal whether an
untruncated three-name group originally had more authors, so the validator
checks the output shape while post-processor regression tests prove that
four-or-more source authors are truncated correctly.

## Deliberately unresolved or non-rules

- A 2025 email said TIFF files were not needed, but every locally archived 2026
  UAT/API submission ZIP includes paired GIF and TIFF files. The explicit
  2026-09-01 production instruction now requires the pair in profile 1.4.0;
  historical profiles retain their earlier behaviour.
- Image-size reduction was used to diagnose an import problem, but no general
  maximum size was supplied. The profile does not invent a limit.
- The UAT PDF renders literal `≥` (U+2265) as `#`, but the publisher's own XML
  template also uses literal `≥`. Profile 1.4.0 does not replace it with `>=`
  until the publisher confirms the preferred representation.
- The local profile does not replace JATS DTD validation. Both checks are
  required before a production batch is submitted.

## Version history

| Version | Effective date | Change |
|---|---|---|
| `1.0.0` | 2026-07-27 | Initial profile retained as the immutable record of the successful Dysauxes UAT submission. |
| `1.1.0` | 2026-07-29 | Added reference-author display, figure-caption structure, automated-review Table 4, and renderer-safe spacing rules from the returned UAT proof. |
| `1.2.0` | 2026-08-13 | Changed the automated reviewer to a collective name and prohibited table references in the review body, while retaining 1.1.0 as the historical UAT contract. |
| `1.3.0` | 2026-08-19 | Restored the publisher-template personal-name structure for Automated Benchmarking while retaining the non-empty-body and no-table-reference rules; 1.2.0 remains immutable for the prior UAT contract. |
| `1.4.0` | 2026-08-31 | Changed the submitter to the shared Tree of Life Team identity and enforced the agreed benchmark wording, competing interests, absence of Zenodo/external linkouts, paired GIF/TIFF packaging, and an explicit project gateway-area comment. |
| `1.4.1` | 2026-09-03 | Clarified that the competing-interests statement refers specifically to the Automated Benchmarking peer-review report, following production rendering that also surfaced the footnote on the main article page. |
| `1.4.2` | 2026-09-04 | Restricted the Automated Benchmarking BUSCO decision and prose to the assembly proposed as the reference genome, while retaining reference-assembly QV for EBP and combined *k*-mer completeness for Merqury. |
| `1.4.3` | 2026-09-16 | Added *k*-mer completeness greater than 90% as a fourth Automated Benchmarking gate for all taxa, requiring the combined value for multiple haplotypes. |
| `1.4.4` | 2026-11-03 | Requires a main-article personal corresponding author with exactly `corresp="yes"` and a direct plausible email; rejects malformed main-author markers. Historical profiles remain unchanged. |
| `1.4.5` | 2026-11-06 | Accepts personal or collective main-article corresponding authors with a non-empty name and direct plausible email. Profile 1.4.4 retains its historical personal-only requirement. |
| `1.4.6` | 2026-11-16 | Enforces the publisher's plain grant narrative and separate italic funder-role statement. Rejects combined statements, missing grant narratives, incorrect role formatting or order, duplicate grant text, and structured award IDs omitted from the narrative. The initial combined-statement draft was corrected before production use after checking the publisher's explicit instructions. Profile 1.4.6 was used for the 19 November submission. |
| `1.4.7` | 2026-11-20 | Requires a nonblank city for every main-article affiliation, including when an existing package is revalidated before upload. |
| `1.4.8` | 2026-11-23 | Accepts collective-only bylines with no affiliations and retains city validation for every affiliation supplied. |

## Versioning rule

Every submission receipt must record all three of these values:

```text
profile_id
profile_version
profile_sha256
```

The validator includes them in its JSON report so the batch ledger can copy
them without manual transcription.
