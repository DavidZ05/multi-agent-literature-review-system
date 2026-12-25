# Full-Text Evidence Verification

Full-text verification is opt-in because it downloads or imports PDFs and adds
a strict claim-evidence completion gate.

## Start a Full-Text Run

```bash
literature-review start \
  --topic "Memory-Augmented LLM Agents" \
  --corpus data/papers.json \
  --full-text
```

It can be combined with `--discover`. Approved candidates are merged into the
corpus before document acquisition, including after a
[supplemental round](discovery.md#supplemental-discovery). A query decision
cannot approve a paper or accept unavailable-text risk. A missing PDF or a
conflict alone does not start another literature search.

```text
acquiring_documents -> indexing_evidence -> drafting
-> claim_verification -> evaluating -> completed
                     \-> awaiting_evidence_review -> drafting | evaluating
```

The downloader accepts HTTPS PDFs, validates public DNS and every redirect,
applies a size limit, and requires a PDF signature. arXiv abstract URLs are
converted to official PDF URLs. The project does not bypass access controls.

`pdfplumber` extracts page-aware text and stable evidence chunks. Claim
retrieval is hard-scoped to the claim's own citation key. A passage from another
paper cannot satisfy the result.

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

The latest claims are reverified immediately. If a parsed PDF is replaced, its
prior file, metadata, and chunks are archived so earlier claim versions remain
resolvable in the audit trail. The new file is first parsed and indexed from a
staging path. Parse failure leaves the current PDF and database unchanged;
document and chunk replacement is one SQLite transaction, with the prior file
restored if that transaction fails.

Record a human decision and resume:

```bash
literature-review evidence-decide RUN_ID CLAIM_ID \
  --action require_revision \
  --reason "The cited passage does not support the broad claim"

literature-review resume RUN_ID
```

`accept_risk` requires every blocking result for the claim to be
`full_text_unavailable`. Other blockers require evidence or a revision.
When decisions differ across claims, Writer receives only the issues marked
`require_revision`. The complete verification report stays in the audit trail.
Every decision is bound to the exact verification fingerprints reviewed; a PDF
or verifier change leaves the old decision in history but makes it inactive.
Returning from evidence review to Drafting increments the durable
`revision_count` exactly once; supplemental rounds do not increment it.
Restarting or resuming the same checkpoint does not inflate the audit count.
Final evaluation is deferred until this gate accepts the evidence state. Runs
waiting for evidence decisions therefore have no stable final evaluation report;
after acceptance, the report records the claim-verification and human-review
outcome used for scoring.

## Audit Export

```bash
literature-review export RUN_ID --output RUN_ID-audit.zip
```

The deterministic ZIP includes run artifacts, events, discovery attempts,
candidate and corpus decisions, documents, chunks, claims, verification
results, human decisions, and file checksums. Source PDFs are included by
default. Use `--no-pdfs` to omit PDF files. The archive still includes extracted
text in evidence chunks and manifests.

## Interpreting Results

The `deterministic-v2` verifier checks term coverage, polarity and quantitative
agreement with the top passage for each citation. A passage reporting 12%
cannot establish a claim of 92%. Reporting 92% for recall does not establish
92% accuracy. A number alone never overrides a mismatch in the surrounding
statement.

The check is deliberately conservative. It recognizes some equivalent
spellings (such as `92 percent` and `92%`) but may block faithful paraphrases
or equivalent unit conversions. Check the study conditions and cited pages
before revising. Scanned PDFs may be marked `low_quality`; use a searchable
copy for page extraction.
