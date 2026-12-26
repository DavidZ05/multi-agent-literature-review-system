# Quick start

The application is local-first. Workflow state stays in SQLite and run
artifacts stay on disk unless you explicitly configure external literature or
model providers.

## Requirements

- macOS or Linux
- Python 3.11 or 3.12
- Git
- Node.js 20+ only when running browser tests

## Install

```bash
git clone https://github.com/DavidZ05/multi-agent-literature-review-system.git
cd multi-agent-literature-review-system
python3 -m pip install -e .
literature-review doctor
```

`doctor` creates local runtime storage and validates the packaged corpus and
configuration. It does not contact a model or literature provider.

## Open the Workbench

```bash
literature-review-workbench
```

The browser opens at `http://127.0.0.1:8765/`. The server rejects non-loopback
hosts and is not intended for public deployment.

## Run from the CLI

Create a persistent run from the bundled corpus:

```bash
literature-review start \
  --topic "Memory-Augmented LLM Agents" \
  --corpus data/papers.json
```

Use the returned `run_id` to inspect the result. A successful seed-only run
finishes automatically.

```bash
literature-review status RUN_ID
literature-review events RUN_ID
```

## Add automatic discovery

```bash
literature-review start \
  --topic "Memory-Augmented LLM Agents" \
  --corpus data/papers.json \
  --discover \
  --providers arxiv semantic_scholar \
  --max-results 10
```

Initial discovery pauses at the corpus approval gate. Review pending candidates in the
Workbench or use the equivalent `approve`, `reject`, and `defer` CLI commands.
Use `literature-review close-discovery RUN_ID` to check readiness and
`literature-review resume RUN_ID` to continue. Review the seed corpus first
if discovery returned zero candidates.

!!! tip "Review a different topic"
    Use a [General or Custom plan](research-plans.md) to change the writing
    and review criteria. Legacy commands without a plan still use the memory
    template, even when you change the discovery topic.

## Follow up on gaps

To inspect proposed searches before sending them, add
`--research-mode manual --research-max-rounds 1` to the discovery start
command above. In the Workbench, enable discovery and choose **Supplemental
research** when creating the run. Review the first batch of papers as usual.
If a proposal appears after drafting, inspect the queries, approve or decline,
then select **Resume**. No proposal is needed if the evidence already covers
the topic.

## Check the cited passages

In the Workbench, enable full text and choose **Deterministic** under
**Claim verification mode**. The equivalent seed-only example is:

```bash
literature-review start --topic "Memory-Augmented LLM Agents" \
  --corpus data/papers.json --full-text --verification-mode deterministic
literature-review evidence RUN_ID
```

PDF acquisition can contact publishers. The default verifier checks passages
locally. With [credentials](configuration.md#claim-verification), selecting
`hybrid` or `hybrid_adjudication` sends claims and passages to the configured
model service. Neither mode can waive a local failure.

## Inspect a PDF page

In the [v0.9.3 evidence workspace](evidence-workspace.md), open **Claim
evidence review**, select a claim and choose **View in PDF** on a passage.
pypdfium2 and Pillow render the page locally. Highlights require a separate
precise match; check the page manually when there is no overlay.

The grade describes the source, not the verdict: **A** native page text
with offsets, **B** accepted OCR, **C** abstract on record, **D** metadata
only, **E** no document. At `awaiting_evidence_review`, [resolve blockers](claim-verification.md)
and select **Resume**. Saving a decision alone does not continue the run.

For scans, select **Use OCR for scanned pages** and **OCR language** or add
`--ocr --ocr-language eng` to the full-text start above. `--ocr` requires
`--full-text`; omit both OCR options to keep it off. Choose `eng` (default),
`chi_sim` or `eng+chi_sim`. The optional Tesseract binary must be on `PATH`
with the matching [traineddata files](configuration.md#local-ocr).
If indexing enters `retry_wait` because the engine or language data is
missing, restore it and run `literature-review resume RUN_ID`. Resuming an
older run without OCR settings does not enable OCR.

## Next steps

- [Set search limits and inspect research progress](supplemental-discovery.md)
- [Configure deterministic or API-backed agents](configuration.md)
- [Understand the stage and approval model](workflow.md)
- [Review reliability and audit controls](reliability.md)
