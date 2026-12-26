# Reliability and audit

## Blocking gates

| Gate | What it checks |
| --- | --- |
| Supplemental query approval | In manual mode, whether the user authorized this round's query set |
| Corpus approval | Which discovered papers the user approved for inclusion alongside the seed corpus |
| Citation-key validation | Whether each key belongs to the approved corpus |
| Writer revision loop | Blocking feedback, repeated drafts and revision limits |
| Post-polish verification | Citation order, headings, references and selected factual terms |
| Evidence review | Citation-scoped passage checks, optional semantic judgments and possible cross-study conflicts |

## Durable artifacts

Each run stores versioned drafts, reviewer reports, revision instructions,
evaluation results, events, manifests, and final exports. Agent execution
journals preserve attempts even when an execution is interrupted.

## Usage and timing

Open **Research progress** or use `literature-review research-progress RUN_ID`.
The run totals separate active execution (`active_ms`) from time waiting for
decisions, pauses or retries (`waiting_ms`). Agent rows include duration,
logical calls, retries, failures, checkpoint reuse, input and output tokens
and estimated USD cost. Reusing a checkpoint is not another call. A call
that succeeds after a retry counts as one call and one retry, not a failure.

An interrupted API call can leave usage unknown. A `null` total is not
zero and cannot establish remaining credit. Check
[pricing](configuration.md#model-pricing) and the provider's usage report.

## Full-text evidence verification

Use [claim verification](claim-verification.md) to inspect the source pages,
rules, checked quotations and potential conflicts behind a decision. Importing
a PDF can change verification fingerprints. A decision applies only to the
exact set of blockers reviewed. Refresh before deciding and resume separately.

On retry, a completed semantic or adjudication assessment can be reused when
the role, claim, citation, passages and settings match and the checkpoint
hash verifies. A request interrupted before saving can be sent again.
Resume checks the original settings, including model and prompt hashes.
Restore the original configuration and prompt versions, or start a new run
to change them. Older runs without verification settings stay deterministic.

!!! note "Numerical checks"
    A claim of 92% requires matching evidence. A passage reporting only 12%
    leaves the claim blocked. Reversing 20% and 80% during polishing triggers
    a return to the accepted draft. The rules may flag faithful paraphrases
    and equivalent unit conversions. Check the study population, experimental
    conditions and interpretation against the original pages.

## Local OCR recovery

The [evidence workspace](evidence-workspace.md) reports where a passage
came from, independently of its verification verdict. Indexing keeps
native and accepted OCR passages on their own pages. Rejected recognition
does not become evidence. An unmarked page can still have valid text offsets:
visual matching is a separate check.

1. If indexing reaches `retry_wait`, inspect `literature-review events RUN_ID`.
   When a page needs OCR, an unavailable Tesseract binary or missing
   language data can stop indexing. Waiting alone will not repair this.
2. Check `tesseract --version` and `tesseract --list-langs` in the launching
   environment. Restore the [requested language files](configuration.md#local-ocr)
   and restart the Workbench if its `PATH` changed.
3. Run `literature-review resume RUN_ID`. Matching cached page results can
   be reused after checking the source checksum, page, engine version,
   language and processing settings. The indexer rechecks acceptance.

Resume and PDF replacement reuse the saved OCR choice. Runs without it
stay OCR-free. A document can still be `low_quality` after recognition.
Inspect the original pages or import a better copy. A viewer error alone
does not require reindexing: retry the page or use **Text only**.

## Recovery after interruption

The Workbench attempts automatic recovery up to three times per eligible job.
Inspect interrupted jobs in the event history before continuing.

- Queued Resume jobs can run after restart. Check the run stage for new
  decisions that need your attention.
- Replaying initial screening restores the approval wait even with zero candidates.
  With seeds, resume when you are ready to use them. Without seeds, retry
  discovery and approve at least one paper before resuming.
- Interrupted PDF indexing checks the source checksum before rebuilding
  missing evidence. Restore the original PDF if it has changed.
- Background completion preserves the selected run and its in-progress form.
  If a refresh fails, you can keep editing the candidate draft. Decision
  buttons are disabled until the data refreshes successfully.
  Submit your decisions before closing or reloading the browser.

### Supplemental rounds

1. Check `literature-review status RUN_ID` and
   `literature-review research-progress RUN_ID`. If
   `pending_plan` is present, decide on that exact ID before resuming. If
   an earlier request lost its response, refresh first. An approved or
   declined round with no pending proposal needs **Resume**, not a repeat
   decision. A stale ID cannot authorize the current search.
2. Resume an interrupted search with the same run ID. For each provider
   and query in that proposal, replay can reuse a verified saved response.
   A failed, uncertain or invalid response is skipped rather than sent
   again. Check `literature-review events RUN_ID` for
   `supplemental_query_reused` and `supplemental_query_skipped`.
3. Resolve new candidates at the corpus gate. Manual `retry-discovery`
   is for initial discovery only. If no new papers join the corpus, inspect
   the [stop reason](supplemental-discovery.md#read-the-result) and remaining
   gaps. Start a new run to change the budget or plan.

## Duplicate sources

The approved corpus retains the seed key for a matching DOI, arXiv ID or
normalized source URL. The candidate and its decision stay in the audit trail.
Review probable duplicates manually when the records lack common identifiers.

## Export

The audit ZIP can include run state, decisions, model attempts, review reports,
evidence results, and final Markdown. Inspect exports before sharing: depending
on options, they may contain local paths, extracted text, prompts, or source
PDFs. The CLI option `--no-pdfs` excludes PDF files. Extracted passages remain
in the archive.
