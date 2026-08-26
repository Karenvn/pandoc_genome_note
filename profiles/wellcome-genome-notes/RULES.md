# Wellcome Open Research Genome Notes importer profile

Current machine profile: `1.3.0.json`

Profile ID: `wellcome-open-research.genome-notes`

Effective date: 2026-08-19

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
| `WGN-010` | Country attributes are two uppercase letters; `UK` is rejected and `GB` is used for the United Kingdom. | `api-correspondence` |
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

The validator also retains bibliography hygiene checks that prevent known
reference-conversion problems before JATS generation.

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

- A 2025 email says TIFF files were removed because they were not needed, but
  the successful 2026 UAT package included TIFF files. Profile 1.0.0 therefore
  permits TIFF files and does not require them. This can be tightened only on
  explicit current publisher instruction.
- Image-size reduction was used to diagnose an import problem, but no general
  maximum size was supplied. The profile does not invent a limit.
- The UAT PDF renders literal `≥` (U+2265) as `#`, but the publisher's own XML
  template also uses literal `≥`. Profile 1.3.0 does not replace it with `>=`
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

## Versioning rule

Every submission receipt must record all three of these values:

```text
profile_id
profile_version
profile_sha256
```

The validator includes them in its JSON report so the batch ledger can copy
them without manual transcription.
