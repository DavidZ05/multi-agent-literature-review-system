# Full-Text Evidence Verification

Full-text verification is opt-in because it downloads or imports PDFs and adds
a strict claim-evidence completion gate.

## Start a Full-Text Run

```bash
literature-review start \
  --topic "Memory-Augmented LLM Agents" \
  --corpus data/papers.json \
  --full-text --verification-mode deterministic
```

It can be combined with `--discover`. Approved candidates are merged into the
corpus before document acquisition, including after a
[supplemental round](discovery.md#supplemental-discovery). A query decision
cannot approve a paper or accept unavailable-text risk. A missing PDF or a
conflict alone does not start another literature search.

### Select a verifier

The explicit CLI mode or Workbench `verification_mode` overrides
`CLAIM_VERIFICATION_MODE` on full-text starts. Omitting both selects
`deterministic`. The Writer backend does not select a verifier.

| Mode | Verification behavior |
| --- | --- |
| `deterministic` | Local retrieval and rules. No model credentials needed for verification. |
| `hybrid` | Send the atomic claim, citation key and selected passage IDs and text to a semantic verifier. |
| `hybrid_adjudication` | On disagreement with the local verdict or semantic uncertainty, ask a second role to assess the same inputs without the first verdict. |

For either hybrid mode, configure [API credentials](configuration.md#claim-verification)
and enable full text. Confirm that both your source permissions and the
provider's retention policy allow this use. A second assessment can use the
same model. Neither assessment can override local blockers. For example,
to use adjudication and keep manual supplemental queries available:

```bash
literature-review start --topic "Memory-Augmented LLM Agents" \
  --corpus data/papers.json --full-text --verification-mode hybrid_adjudication \
  --discover --research-mode manual --research-max-rounds 2
```

### From PDF to claim

The downloader accepts HTTPS PDFs, validates public DNS and every redirect,
applies a size limit, and requires a PDF signature. arXiv abstract URLs are
converted to official PDF URLs. The project does not bypass access controls.

`pdfplumber` extracts native page text first. With [local OCR](configuration.md#local-ocr-and-page-rendering)
enabled, sparse, missing or corrupt text triggers a local render and
Tesseract recognition of that page. Rejected OCR is not indexed. A short
but legible native passage survives a failed recognition attempt. Corrupt
native text is excluded from both the index and readable-page coverage.
OCR requires a character-weighted confidence of at least 0.80 and rejects
a page if a token containing digits falls below 0.80, even when the average
is high. The score is a heuristic, not a calibrated probability.

New chunks stay within a page and respect explicit blank-line boundaries.
Common standalone section headings are kept as metadata rather than joined
to the first sentence. Document quality is still checked after extraction.

Claim retrieval is hard-scoped to the claim's own citation key. A passage from another
paper cannot satisfy the result. BM25 shortlists up to 10 matching chunks
from the current document, then local reranking retains up to five.
`EVIDENCE_TOP_K` selects the first 3 by default (range 1–5) for assessment.

Python callers may inject `CitationScopedRetriever(embedding_scorer=scorer)`
from `src.literature_review.verification.retrieval`. The callable takes
`(claim_text, passage_text)` and returns a similarity in [0, 1] for each
shortlisted passage. The default is lexical; no embedding model is required.
Custom scorers receive source text and are responsible for their own data handling.

For General and Custom reviews, verbatim approved planning constraints
(questions, inclusion and exclusion criteria, and rubric) are not findings.
Changing a number in one of those lines removes that exemption. Bibliography
entries are not evidence for themselves. A draft with no verifiable claims
cannot pass the full-text gate.

## Inspect and Repair Evidence

```bash
literature-review documents RUN_ID
literature-review claims RUN_ID
literature-review evidence RUN_ID
```

Import a legally obtained PDF when automatic acquisition is unavailable:

```bash
literature-review import-pdf RUN_ID CITATION_KEY /path/to/paper.pdf
```

The latest claims are reverified on import, which can send replacement text
to the configured hybrid verifier. If a parsed PDF is replaced, its
prior file, metadata, and chunks are archived so earlier claim versions remain
resolvable in the audit trail. The new file is first parsed and indexed from a
staging path. Parse failure leaves the current PDF and database unchanged;
document and chunk replacement is one SQLite transaction, with the prior file
restored if that transaction fails. If publication is interrupted by process
exit, the next import, decision or resume reconciles the staging journal with
the document committed in SQLite. Do not manually delete staging files.

At `awaiting_evidence_review`, inspect **Claim evidence review** or match
`claims` to `evidence` by `claim_id` for the latest draft. Check the
original sentence and page text. For each blocked claim choose one action:

| Action | Eligibility and effect |
| --- | --- |
| `require_revision` | Ask Writer to correct, narrow or remove a blocked claim. At most two manual evidence revision rounds per run. |
| `accept_risk` | Every blocker is `full_text_unavailable`. The missing evidence stays documented. |
| `request_search` | Every blocker is `not_found` or `partially_supported`. Requires manual or auto research and a remaining supplemental round. |
| `acknowledge_conflict` | Every blocker is `supported` with `audit.conflicts`. Document why the findings can coexist or how the review explains the disagreement. |

For example, for one current blocker:

```bash
literature-review evidence-decide RUN_ID CLAIM_ID \
  --action require_revision --verification-fingerprint FINGERPRINT \
  --reason "The cited passage does not support the broad claim"

literature-review resume RUN_ID
```

Repeat `--verification-fingerprint` for every current blocking result on
the claim. This is mandatory for `acknowledge_conflict`. Refresh evidence
after import. Changed fingerprints invalidate
prior decisions without deleting their history. A contradiction cannot be
waived: correct the source or request revision.

Save decisions for all blockers, then explicitly resume. A search request
uses the existing [supplemental budget](discovery.md#supplemental-discovery).
If no fresh query or budget remains, review the claim again. In manual mode,
approve or decline the query proposal separately, then resume. New papers
always require human approval. Search alone does not consume a manual
revision. A batch that also requests revision counts once, regardless of
the number of claims. After two rounds, refresh sources or start a new run.

Final evaluation is deferred until this gate accepts the evidence state. Runs
waiting for evidence decisions therefore have no stable final evaluation report;
after acceptance, the report records the claim-verification and human-review
outcome used for scoring.

## Workbench JSON

On `POST /api/runs`, add `"full_text": true` and optionally a string
`"verification_mode": "deterministic"` to the [start payload](discovery.md#workbench-json).
For OCR, also send `"ocr": true` and optionally `"ocr_language": "eng"`.
The boolean requires full text, and the language requires OCR. Allowed
languages are `eng` (default), `chi_sim` and `eng+chi_sim`. Omit both OCR
fields when disabled.

Read `evidence.claims` from `GET /api/runs/<id>`. Each row contains
`claim_id`, `text`, `original_text`, `clause_index` and other claim fields
alongside `verifications`, `blocking`, `verification_fingerprints`,
`decision` and `decision_history`.
The evidence panel displays source passages and checked quotations as plain
text, not model HTML.

For a single eligible blocker, send the current values to
`POST /api/runs/<id>/evidence-decision`:

```json
{
  "claim_id": "CLAIM_ID",
  "action": "request_search",
  "reason": "Only the laboratory result is supported.",
  "verification_fingerprints": ["FINGERPRINT"]
}
```

Send the whole fingerprint list for multiple blockers. Use the usual local
token and origin checks. Send `{}` separately to `POST /api/runs/<id>/resume`.

### Page preview

Use the current passage's document and chunk IDs, not a local path:

```http
GET /api/runs/{run_id}/documents/{document_id}/pages/{number}?chunk_id={chunk_id}
```

Page numbers start at 1. Omit the query string to inspect a page without
highlighting. A supplied chunk must belong to that run and document.
The [evidence workspace](../site/evidence-workspace.md) uses pypdfium2 and
Pillow to render the current, checksum-checked PDF locally. The endpoint
returns JSON, never a PDF or a file path:

| Field | Meaning |
| --- | --- |
| `document_id`, `page_number`, `page_count` | Document identity, requested page and total pages |
| `image` | PNG data URL beginning with `data:image/png;base64,` |
| `source` | Page text source: `native`, `ocr` or `unavailable` |
| `quality` | Extraction quality or OCR confidence as a float from 0 to 1, or `null` when unknown |
| `highlights` | Array of `[x, y, width, height]` boxes normalized to 0–1 from the top left of the image |
| `precise` | Boolean indicating whether the passage has matched boxes on this page |

Text offsets are not pixel coordinates. Highlighting checks the passage,
offsets and word order separately against native layout or accepted OCR
boxes. If alignment is uncertain, the page can still be displayed with
`"highlights": []` and `"precise": false`. Do not infer a region from the
page number or grade. When both local render slots are occupied, the server
returns HTTP 503 (`pdf_viewer_busy`) with `Retry-After: 1`. The Workbench
retries only the current page request, at most twice.

## Retry and Resume

`SEMANTIC_VERIFICATION_MAX_RETRIES` defaults to 2 (0–5 retries after the
initial request). For a retryable stage failure, check events, wait for
the provider to recover and resume the same run. Completed assessments in
`evidence/checkpoints/` can be reused when their hash, role, claim, citation,
passages and settings match. Interrupted calls without a saved result may
be billed again. Resume pins the original verification settings and prompt
hashes. Restore them before continuing or start a new run to change them.
Legacy runs without the settings stay deterministic.

If OCR is needed during indexing but Tesseract or the requested language
data is missing, the run enters `retry_wait`. Restore the executable and
language files and resume the same run. PDF imports reuse the saved OCR
language too. Runs without that setting never opt in implicitly.

## Audit Export

```bash
literature-review export RUN_ID --output RUN_ID-audit.zip
```

The deterministic ZIP includes run artifacts, events, discovery attempts,
candidate and corpus decisions, documents, chunks, claims, verification
results, human decisions, and file checksums. Source PDFs are included by
default. Use `--no-pdfs` to omit PDF files. The archive still includes extracted
text, including accepted OCR, in evidence chunks and manifests. The working
OCR cache and staging directory are excluded. Export reconciles interrupted
PDF imports before collecting files. Reindexing that changes chunk IDs saves
the previous passages under `evidence/history/documents/<document_id>/`
so older verifications can still be traced in the audit bundle.

## Interpreting Results

New `EvidenceChunk` records contain `evidence_grade` and `provenance`, a
tuple of page dictionaries serialized as a JSON array. Each entry records
`page_number`, `source`, `quality` and an `ocr` object with recognition details
when applicable (engine, version, language, confidence, acceptance and warning).
Page and character offsets remain on the chunk.

`ClaimVerification.audit["evidence_grade"]` describes provenance, **not the
verdict**. A is native page text with offsets; B is accepted OCR. The
weakest selected grade is reported, so a mixed A/B selection is B. With no
retrieval hit, the grade can still describe the indexed chunks of that
parsed document. Without usable chunks, C means an abstract is on record,
D means metadata only, and E means there is no document record. None of
these grades replaces a full-text check. In particular, a grade A result
can be `not_found` or `contradicted`.

The `deterministic-v4` verifier checks term coverage, polarity and quantitative
agreement across selected passages for each citation. A passage reporting 12%
cannot establish a claim of 92%. Reporting 92% for recall does not establish
92% accuracy. A number alone never overrides a mismatch in the surrounding
statement. A `missing_citation` needs a valid source or a change to the draft.
`uncertain` blocks automatic completion, including when a model fails to
establish support. A malformed assessment never counts as support.

The local rules recognize selected English paraphrases, changes of voice,
fractions and exact unit conversions. They may connect two adjacent sentences
within one passage when the second has an explicit link to the first.
They do not establish general semantic equivalence. In particular, enabling
Chinese OCR extracts text but does not make English claim rules multilingual.

In `evidence/claim_verification.json` the per-citation `audit` separates
`deterministic_status`, `semantic_status` and `adjudication_status`. Inspect
the `semantic_reason` and exact `quotes` (chunk ID and text) where available.
The local consistency check flags possible direction or value disagreements
between supported claims from different citations. Compare the studies'
methods and conditions; a conflict flag does not establish a contradiction.

The report's `metrics` and Workbench `evidence.metrics` count each
citation-requiring claim once using its worst verdict. `coverage` is
`supported / total` (0 when empty). `status_counts` counts claims here,
unlike the report's top-level per-verification counts. `conflict_count`
counts affected claims separately. Full coverage does not clear a conflict.

The check is deliberately conservative. It recognizes some equivalent
spellings (such as `92 percent` and `92%`) but may block faithful paraphrases
or equivalent unit conversions. Check the study conditions and cited pages
before revising. Scanned PDFs may remain `low_quality` even with OCR; try
a better searchable copy.

## Offline Benchmark

Run from the repository root:

```bash
python3 -B -m benchmarks.claim_verification --split dev
python3 -B -m benchmarks.claim_verification --split dev --baseline previous-dev.json
python3 -B -m benchmarks.claim_verification --split holdout
python3 -B -m benchmarks.claim_verification --split all
```

Use only `dev` during rule development. Reserve `holdout` and `all` (default)
for evaluation after locking the rules. Compare reports from the same
split, dataset hash and format. The synthetic
[benchmark](../benchmarks/claim_verification/README.md) isolates deterministic
verification and citation attribution, not claim extraction, OCR, PDF parsing,
cross-study consistency, model calls or real-world review accuracy.
