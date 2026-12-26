# Workflow Design

This project is a local-first literature review workflow. The command line and
Workbench UI use the same SQLite store, artifact store, approval service, and
persistent workflow engine.

## Review Profile Scope

An explicit [research plan](../site/research-plans.md) is a versioned
`ReviewProfile`. Planning runs locally before job submission. Approval binds
the topic, queries, keywords, questions, inclusion and exclusion criteria,
section order and review rubric to a fingerprint in the run creation event.
The same profile is stored in the request and in `inputs/research_plan.json`.
Resume and discovery retry check the approved inputs against the SQLite event.
Changing the plan requires a new run. Legacy starts use the memory template.

Runtime API-agent prompts are packaged under
`src/literature_review/prompts/`. They treat payload text as untrusted research
data and preserve the same structured result contracts. Search, Citation
Auditor, and Final Verification are protected deterministic roles. The
General and Custom modes share a corpus-based writing strategy and enforce
the approved outline, including Abstract and References.

## Workbench Service Boundaries

`cli.py` dispatches to `commands/` and `workbench/server.py` delegates HTTP
handling to `workbench/routes/`. The `storage/sqlite.py` facade retains the
`SQLiteWorkflowStore` import while composing migrations, runs, checkpoints,
discovery, decisions, jobs and evidence repositories. Existing commands
and databases continue through the same entry points.

`WorkbenchService` is a compatibility facade used by the HTTP server and CLI.
It delegates run lifecycle and read models, query and corpus decisions,
evidence review, and audit export to focused application services. Runtime and discovery
diagnostics are separate from response presentation, while shared command
rendering keeps equivalent CLI output consistent across services. This split
does not change HTTP payloads, public imports, activity locking, or artifact
contracts.

The Job manager also owns an exclusive POSIX lock keyed by the resolved SQLite
path. Only one Workbench backend can recover and mutate durable Jobs for a
database at a time. A second process fails before startup recovery, while CLI
operations continue to use the existing per-run activity locks.

Workbench Jobs persist their sanitized replay request and recovery count. On
startup, stale active Jobs are reconciled with their Run and workflow checkpoint,
then safe `start`, `resume`, and discovery-retry Jobs are requeued under the same
Job ID. Recovery is bounded to three attempts. Jobs created by an older schema,
malformed replay requests, and exhausted Jobs remain `interrupted` instead of
being guessed or duplicated.

For Resume, the manager checks workflow events since submission. A run can
still be waiting at its original gate if the job never started. When execution
has already reached another wait or a provider retry delay, recovery preserves
that outcome instead of submitting another request.

Job transitions and workflow events append compact records to the bounded
durable `workbench_events` feed. `/api/stream` exposes that feed as same-origin
Server-Sent Events with monotonic IDs and reconnect replay. Payloads are change
notifications rather than source content; the browser reloads canonical state
through the existing JSON endpoints. Polling remains a slower fallback.
Background jobs refresh the current selection. During a failed refresh,
the browser keeps the selected candidate's draft in memory and disables
decision buttons until fresh data arrives.

## Discovery Gate

Automatic discovery is intentionally not fully autonomous. arXiv and Semantic
Scholar results are normalized, deduplicated, screened, and stored as candidate
papers. Candidate papers cannot be cited until a human approves them.

Initial discovery pauses at `awaiting_corpus_approval` in two cases:

1. discovery produced candidate papers that require approve, reject, or defer
   decisions;
2. discovery ran but produced zero approval candidates.

The second case is important. A zero-candidate run may mean the topic is too
broad, the query wording is not scholarly enough, the seed corpus does not match
the topic, a provider is rate limited, or the provider simply returned no useful
records. Review the proposed corpus before resuming. See the
[recovery guide](../site/reliability.md) for interrupted screening runs.

The engine writes the next stage and its waiting status in one conditional
update. Checkpoint replay uses the stored destination to restore human
gates, including screening checkpoints written by v0.8.1. The screening
summary distinguishes zero results from pending candidate decisions.

## Workbench Diagnostics

`WorkbenchService.get_run_detail()` exposes a `discovery_summary` object. The UI
uses it to show:

- whether discovery ran;
- provider query counts, result counts, and failure counts;
- sanitized provider error categories such as `rate_limited` or
  `network_unavailable`;
- candidate and pending counts;
- a lightweight seed-corpus alignment hint;
- recommended next actions.

When discovery finds no candidates, "Continue with seed corpus" checks
readiness only if there are seed papers. Resume then advances the workflow.
Without seeds, at least one candidate must be approved. Rejecting or deferring
all candidates does not satisfy this gate. Both the CLI and Workbench block
continuation with `empty_corpus` and offer a discovery retry.

## Initial Discovery Failure Policy

- All providers fail: the run enters `retry_wait`; resume retries from the last
  valid checkpoint.
- Some providers fail but at least one provider succeeds: discovery remains
  inspectable, and partial failures are shown in the Workbench.
- Discovery succeeds with zero candidates: the run waits for human review before
  drafting.
- Approved candidates exist: the approval gate builds an augmented corpus and
  drafting uses that corpus.
- When a user resumes with zero approved candidates, drafting uses the seed
  corpus only. If that corpus is empty, the gate stays closed.

## Discovery Attempts and Retry

Every discovery execution is stored as a separate attempt under the same
research run. An attempt records its providers, exact queries, maximum results,
timestamps, failure state, and a retrieval funnel. Successful initial queries
write raw responses under `discovery/raw/<provider>/`. The attempt summary is
`discovery/attempts/<attempt_id>/summary.json` when screening completes.

Manual retry is allowed at initial corpus approval or while waiting to
retry the original discovery stage, not after a supplemental proposal.
It uses the same per-run execution lock as
resume and deletion, so two retries cannot mutate one candidate pool at the
same time. Retry temporarily returns the run to discovery, then restores the
approval gate. Existing candidates and append-only human decisions are merged,
not replaced. Each decision includes the exact candidate snapshot and canonical
fingerprint reviewed. If retry changes material candidate metadata, its prior
decision remains audit history but the candidate returns to pending. Screening
score, recommendation, and provider provenance changes are nonmaterial. A paper
already present in the run is not counted as a new candidate. If the backend
exits during retry, startup recovery marks the active attempt interrupted,
restores the previous gate, and appends an audit event before a replayable retry
Job is requeued. Start Jobs persist their generated Run ID before execution. A
replayable Job resumes the linked Run from its last valid checkpoint; an old or
invalid Job changes a leftover `active` Run to `paused` at the same stage and
records `run_interrupted`. Unrelated active Runs are not mutated.

The default query planner is domain-neutral and produces topic, survey,
evaluation, and reliability variants. Users may replace these with up to eight
exact scholarly queries in either the CLI or Workbench. arXiv converts query
text to a bounded keyword conjunction instead of requiring one long exact
phrase; Semantic Scholar receives the normalized query text directly.

## Review Synthesizer Inputs

```mermaid
flowchart TD
    A[Approved papers] -->|Without full text| S[Search Agent]
    A -->|Full text| PDF[Extract PDF pages with optional local OCR and index passages]
    PDF --> S
    S -->|Search report| W[Writer]
    W -->|Draft| C[Citation Auditor]
    W -->|Draft| D[Domain Expert]
    W -->|Draft| M[Structure Mentor]
    A --> C
    A --> D
    S -->|Search report| D
    C -->|citation_audit.json| R[Review Synthesizer]
    D -->|domain_review.json| R
    M -->|structure_review.json| R
    R -->|revision_plan.json| O{Orchestrator}
    O -->|Eligible evidence gap| G{Supplemental mode}
    G -->|Manual| H{Human query approval}
    H -->|Decline and resume| S
    H -->|Approve and resume| B[Check budget and search]
    G -->|Auto| B
    B -->|New candidates| C2[Human corpus approval]
    C2 -->|Decide and resume| A
    B -->|No candidates or budget exhausted| S
    O -->|Revise with panel feedback| W
    O -->|Release accepted draft| P[Polish]
    O -->|Stalled or exhausted| X[Quality rejection]
    P --> FV[Final Verification and draft fallback]
    FV -->|Failed| X
    FV -->|Passed without full text| EV[Evaluation]
    FV -->|Passed with full text| CV{Claim evidence gate}
    CV -->|Accepted| EV
    CV -->|Blocked| ER[Human evidence review]
    ER -->|Import and recheck| CV
    ER -->|Eligible search and resume| G
    ER -->|Revision and resume| S
    ER -->|All blockers resolved and resumed| EV
```

The diagram shows logical dependencies. The orchestrator invokes the three
reviewers in order and passes their report objects to `synthesize` in that
same order. It does not pass raw Markdown as a fourth report. The profile
is shared context. On revision, Writer receives the panel reports and the
synthesized plan. Each iteration saves all four JSON files. Synthesizer
events include the three input hashes under `payload.input_reports`.
Each role receives a copy of its inputs so a plugin cannot rewrite a previous
report in place. Human requests to revise unsupported claims stay in Writer's
feedback across subsequent panel rounds.

## Supplemental Research Loop

The approved profile describes the review. A frozen `ResearchBudget`
controls the optional loop, and a round's `plan_id` identifies a specific
proposal within the run. These are distinct inputs. Resume loads the saved
budget from `inputs/research_request.json`; runs without one stay off.
The [budget reference](../site/supplemental-discovery.md#set-limits) lists
defaults and validation bounds. The Writer limit applies to revisions after
the initial draft in each Drafting execution, not to evidence decisions.

1. Before Polish, the orchestrator can request deterministic gap analysis
   when there are no unknown or missing citations, unsupported claims or
   missing sections. Analysis compares approved metadata, draft discussion
   and review feedback. Only missing evidence can produce a proposal.
   Analysis is not a fourth report to Review Synthesizer.
2. A proposal suspends Drafting. Manual mode waits at
   `awaiting_research_approval`; a decision is journaled under the run lock
   against the pending ID. Resume after decline returns to Drafting. Resume
   after approval and auto mode both lead to `supplemental_discovery`.
3. Check the saved providers, query count, result limit, round number,
   active time and optional cost before searching. A stopped search without
   candidates returns to Drafting. New candidates return to
   `awaiting_corpus_approval`, then follow the usual corpus merge and
   optional document indexing path. No increase in corpus size ends the loop.
4. Reassess coverage after new evidence. Stop when no evidence gap or new
   query remains, two consecutive rounds resolve no evidence gaps, or a
   limit is reached. Draft acceptance and final verification remain separate.

The event history supplies `research_progress`. Inspect the per-round
`research/round_N/plan.json`, manual `decision.json` and `search.json`
when those stages have completed. If a stage was interrupted, check the
journal before assuming a missing artifact means a query was never sent.
See [discovery recovery](discovery.md#supplemental-recovery).

## Full-Text Evidence Path

Full-text verification is an opt-in extension to the durable workflow:

```mermaid
flowchart TD
    A["Approved corpus"] --> B["Acquire PDFs"]
    B --> C["Extract native text and score each page"]
    C -->|OCR enabled and needed| OCR["Recognize page with local Tesseract"]
    OCR -->|Missing engine or language| WAIT["retry_wait"]
    WAIT -->|Repair and resume| C
    OCR -->|Accepted text only| D["Index available passages by page with provenance"]
    C -->|Other pages| D
    D --> E["Writer and expert review loop"]
    E --> F["Polish and citation verification"]
    F --> G["Extract clauses with sentence context"]
    G --> H["BM25 within each citation and rerank"]
    H --> R["Local passage checks"]
    R -->|Deterministic or no passages| C1["Check cross-study conflicts"]
    R -->|Hybrid with passages| SV["Semantic Verifier"]
    SV -->|Adjudication enabled and needed| CR["Independent Consistency Reviewer"]
    SV -->|No adjudication needed| V["Validate quotes and combine with local checks"]
    CR --> V
    V --> C1
    C1 --> I{"Claim evidence gate"}
    I -->|No blockers| L["Evaluation and reflection"]
    I -->|Blocked| K["Review grade, passage and cited page"]
    K -->|Import and recheck| H
    K -->|Revision and resume| E
    K -->|Eligible request and resume| Q["Supplemental query and corpus gates"]
    Q -->|New papers approved| A
    K -->|Permitted risk or conflict decisions and resume| L
    L --> J["Completed"]
```

`DocumentRecord` stores acquisition method, source URL, run-relative path,
SHA-256, parser version, page count, extraction quality, and failure code.
`EvidenceChunk` IDs are derived from the run, document, citation key, document
checksum, page range, character offsets, and chunking settings. For new
chunks the settings fingerprint includes page provenance and text hash.
Reprocessing unchanged input in one document is stable, while the same PDF in a
different run receives a distinct identity and cannot collide in SQLite.

Indexing commits each parsed document and its chunks in one transaction.
If interrupted before the parsed JSON is written, replay checks the local
PDF against the recorded checksum before rebuilding the index and artifact.
Optional OCR uses the run's saved language; older requests without it
remain native-only. Newly indexed passages never span pages. A grade A
native passage has character offsets, not guaranteed visual coordinates.
Grade B requires accepted OCR. The [page endpoint](evidence_verification.md#page-preview)
renders locally and omits highlights if it cannot verify the alignment.
The [other grades](evidence_verification.md#interpreting-results) describe
available records, not claim verdicts.

PDF acquisition is limited to HTTPS and validates the PDF signature. It does
not bypass access controls. Before any content is read, the downloader validates
the hostname's resolved addresses and every redirect target, rejecting localhost
and non-public destinations. An unavailable document remains in the manifest so
the final verifier emits `full_text_unavailable` instead of pretending the
source was checked. A user may import a locally available PDF for the same
citation key; import runs under the per-run activity lock, reads only up to the
configured size limit, writes to a private staging path, and parses and indexes
the staged file before replacement. The current PDF is switched only after
parsing succeeds; document metadata and chunks are replaced in one SQLite
transaction. A staging journal lets the next import, evidence decision or
resume reconcile the published files with the SQLite commit after interruption.
Cancellation prevents a pending import from committing. If the citation
already has a parsed document, the prior PDF metadata and chunks are archived
before the successful replacement so older claim verifications keep a
resolvable evidence trail.

## Claim Verification Contract

The final polished Markdown is split into versioned `AtomicClaim` records with
section and paragraph positions. `original_text` retains the unsplit sentence
and `clause_index` identifies the zero-based clause. Factual and synthesis claims require citation
keys. Retrieval is hard-scoped to evidence chunks whose citation key matches
the claim citation; a passage from another paper cannot satisfy the result.
Markdown table rows and semicolon/contrast clauses are extracted independently,
so a citation in one row or clause cannot be inherited by another claim.

The local verifier checks up to `EVIDENCE_TOP_K` passages per citation after
BM25 shortlisting and reranking. Optional semantic assessment and independent
adjudication cannot turn local failure into support. Results include an
`audit` of separate judgments, checked quotes and possible cross-study
conflicts. See [verification limits](evidence_verification.md#interpreting-results).

Full-text runs pin the [verification configuration](configuration.md#claim-verification)
in the run request and creation history. Resume checks role prompt hashes.
After interruption, a semantic assessment under `evidence/checkpoints/` is
reusable only for matching inputs, settings, role and artifact hash. Older
runs without these settings keep deterministic verification.

All statuses except `supported` block automatic completion, including
`uncertain`. A supported result with `audit.conflicts` also blocks.
`acknowledge_conflict` applies only to such blockers, `accept_risk` only
to unavailable text. A `request_search` for absent or partial support uses
the original supplemental budget and gates. [Evidence decisions](evidence_verification.md#inspect-and-repair-evidence)
require explicit resume. A human decision records the exact blocking
verification fingerprints it reviewed. If document content or verification
output changes, the old decision remains append-only history but is no longer
active for the gate. For revision or search the gate writes selected claim
feedback plus the active human decision IDs into
`evidence/revision_feedback.json`. That control artifact is part of Drafting's
input fingerprint, ensuring the next Writer run receives the feedback and an
old checkpoint is not reused.

Claims are versioned across actual survey revisions. Replaying claim
verification for unchanged Markdown reuses the same version, so an interrupted
stage does not invent a new draft. The Workbench and active gate show the latest
version; earlier claims, verification results, and decisions remain in SQLite
and the audit export.

Revision counters have deliberately separate scopes. `ResearchRun.revision_count`
counts up to two manual evidence revision rounds per run. Leaving evidence
review with one or more `require_revision` decisions increments it once,
including when the same batch requests a search. Search alone and checkpoint
replay do not increment it. Advancing the run and recording which evidence
decisions were consumed share a SQLite transaction. Within one Drafting execution,
`revision_log.json` records `writer_iteration_count` (all Writer drafts reviewed)
and `writer_revision_count` (drafts after the initial one). The older
`revision_iterations` evaluation field remains a compatibility alias for
`writer_iteration_count`; new consumers should use the explicit names.

In full-text mode, Evaluation is a separate durable stage after the claim gate.
The stable `final/evaluation_report.json` and `final/reflection_log.md` do not
exist while evidence decisions are unresolved. Evaluation receives the final
claim-verification and human-review outcome; documented risk acceptance caps
claim-source alignment at 3/5, and an acknowledged conflict alone caps it at
4/5. The evaluation API gets aggregate evidence metrics and decision status,
not verification quotes or human notes. Non-full-
text and standalone Orchestrator runs retain the compatible inline evaluation.

Polish is constrained to wording-only edits. Its runtime prompt requires the
citation-key set and claim association to remain unchanged. Final Verification
then compares citation occurrence order and context, exact headings and
reference entries, high-risk uncited factual claims, and protected semantic
anchors. Numeric checks preserve the order of values, including the start
and end of a reported change. If the polished output fails, the orchestrator
rechecks the accepted draft and records the rejected edit in the verification report.

## Agent Execution Journal

Each Drafting execution writes an append-only journal under
`agent_runs/attempt_NNN/`. It contains a sanitized attempt manifest, an approved
corpus input snapshot, and per-iteration Search, Writer, Expert Panel, review,
revision, Polish, and Final Verification artifacts. In full-text runs, Evaluation
is written by the later durable `evaluating` stage after evidence acceptance.
Corresponding `agent_stage_completed` events make the Drafting sequence visible in
SQLite and audit exports. Failed and interrupted attempts remain available for
diagnosis instead of disappearing with a temporary directory.

The journal is append-only. A separate `agent_checkpoints/` directory stores
atomic, per-iteration results for replaceable roles. If Drafting was interrupted,
the next attempt validates the ordered chain using the run, version, public
runtime settings, plugin manifest, profile, revision, inputs, prompt and
previous result fingerprint. Missing or corrupt results are recomputed along
with their dependents. Protected roles are always executed on this traversal.
Quality rejection invalidates the Writer checkpoint so a retry cannot
silently replay the rejected draft and its downstream reviews.
The full-text evaluator runs as a separate workflow stage. Standalone one-shot
execution does not reuse persistent agent checkpoints.

The Workbench renders `agent_started`, `agent_completed`, `agent_failed` and
`agent_reused` from the run event history. Checkpoint hashes detect corruption;
they are not a defense against someone with write access to the local system.

## Audit Export

The export command creates a deterministic ZIP with fixed entry metadata,
sorted paths, run artifacts, source PDFs unless excluded, and
`audit/manifest.json`. Export holds the per-run activity lock while taking the
snapshot. The manifest contains workflow events, discovery attempts, candidate
and corpus decisions, document state, evidence chunks, claims, verification
results, human decisions, archived document history, and SHA-256 hashes for
every included artifact. This supports review and comparison without treating
the ZIP as a new source of truth.
