# Workflow

The persistent workflow separates retrieval, human decisions, generation, and
verification. Every executable stage records events and artifacts before the
state machine advances.

```mermaid
flowchart TD
    T0[Topic and profile] --> P0[Research Planner]
    P0 --> A0{Human plan approval}
    A0 -->|Edit| P0
    A0 -->|Approve| A[Research request]
    L[Legacy Memory start] --> A
    A -->|Discovery enabled| B[Discovery and screening]
    A -->|Seed only| P{Full text enabled?}
    B --> C[Human corpus review]
    C -->|Resume after decisions| P
    P -->|Yes| Q[Acquire PDFs and extract native text]
    Q -->|OCR enabled and page needs it| OCR[Local Tesseract OCR]
    Q -->|Other pages| IDX[Index available text by page]
    OCR -->|Accepted text only| IDX
    IDX --> S[Search Agent]
    P -->|No| S
    S -->|Search report| D[Writer]
    D -->|Draft| CA[Citation Auditor]
    D -->|Draft| DE[Domain Expert]
    D -->|Draft| SM[Structure Mentor]
    CA -->|Citation audit| F[Review Synthesizer]
    DE -->|Domain review| F
    SM -->|Structure review| F
    F -->|Revision plan| O{Orchestrator}
    O -->|Evidence gap and budget| M{Query mode}
    M -->|Manual| J{Human query decision}
    J -->|Approve then resume| K[Supplemental discovery]
    J -->|Decline then resume| S
    M -->|Auto| K
    K -->|New candidates| C
    K -->|No new candidates or limit reached| S
    O -->|Revise with panel feedback| D
    O -->|Stalled or exhausted| X[Stop for review]
    O -->|Accepted draft| G[Polisher]
    G --> H[Final verification]
    H -->|Pass| V{Full text enabled?}
    H -->|Reject edit| R[Recheck accepted draft]
    R -->|Pass| V
    R -->|Fail| X
    V -->|No| I[Evaluation and reflection]
    V -->|Yes| AT[Extract atomic claims]
    AT --> BM[Retrieve and rerank by citation]
    BM --> DT[Local passage checks]
    DT -->|Deterministic or no passages| CF[Check cross-study conflicts]
    DT -->|Hybrid with passages| SV[Semantic Verifier]
    SV -->|Adjudication enabled and needed| CR[Consistency Reviewer]
    SV -->|No second assessment| AG[Combine verdicts with local rules]
    CR --> AG
    AG --> CF
    CF --> T{Evidence gate}
    T -->|No blockers| I
    T -->|Blocked| U[Review claim and cited page]
    U -->|Import PDF and recheck| BM
    U -->|Request revision and resume| S
    U -->|Eligible search request and resume| M
    U -->|All blockers acknowledged or risk accepted then resume| I
```

## Research plan

[Preview and approve a plan](research-plans.md) before submitting a General
or Custom job. The legacy Memory workflow can start without this step.

## Discovery and screening

arXiv and Semantic Scholar providers normalize results into a shared candidate
contract. The pipeline deduplicates candidates, records provider failures, and
scores relevance without making candidates citable.

## Human corpus approval

An approved candidate receives a deterministic citation key and joins the
validated corpus. Rejected and deferred candidates remain in the decision
history. Material metadata changes invalidate stale approval fingerprints.
Resolve each pending candidate, then resume. With zero approvals, Writer uses
the supplied seed corpus. Without seed papers, at least one approval is
required. Matching source identifiers retain the seed key.

## PDF indexing

Full-text runs try native extraction first. [Optional OCR](configuration.md#local-ocr)
can recover scanned pages, but only accepted text enters the index. A
missing engine can pause indexing in [retry_wait](reliability.md#local-ocr-recovery).
Use the [evidence workspace](evidence-workspace.md) to inspect the passage
and original page. Source grades and highlights do not decide claim support.

## Draft and expert feedback

Writer receives the approved search report. Independent reviewer roles assess
coverage, argument structure, claim-source alignment, and process reliability.
Review Synthesizer receives **three reports**, not the draft. The orchestrator
combines its revision plan with those reports for Writer. The three input
arrows show data dependencies, not parallel execution.

| Reviewer | Input | Report sent to Review Synthesizer |
| --- | --- | --- |
| Citation Auditor | Draft and approved papers | `citation_audit.json` |
| Domain Expert | Draft, approved papers and search report | `domain_review.json` |
| Structure Mentor | Draft | `structure_review.json` |

The result is `revision_plan.json`. Writer can revise twice by default.
An identical rejected draft or exhausted revision limit stops the run
without a successful survey. The synthesizer does not initiate another search.

## Supplemental discovery

When [supplemental research](supplemental-discovery.md) is enabled, the
orchestrator checks for missing evidence after panel review and before
polishing. Missing or unknown citations, unsupported claims and missing
sections must be addressed first. A writing gap alone cannot trigger a search.

Manual proposals wait at `awaiting_research_approval`. A decision applies
only to that proposal and takes effect on resume. Auto mode goes directly
to `supplemental_discovery`. The budget is checked before searching in
either mode. New candidates go back to human corpus review. When there
are none, or when a proposal is declined, drafting continues with the
existing corpus. No stop reason counts as a successful review.

## Polish and final verification

Polisher may improve prose but cannot add, remove, or rename citations. Final
verification checks the polished result, including citation integrity and
semantic anchors such as negation, numbers, direction, comparison, and modality.
If the edit fails verification, the system rechecks the accepted draft.
In full-text runs, [claim verification](claim-verification.md) follows this
check. An optional independent assessment gets the same passages, not the
other reviewer's verdict. A model cannot clear a local block. Conflicting
studies can require a human decision even when each claim is supported.
After a PDF import, inspect the refreshed evidence and resume explicitly.
Audit ZIP export is available on request.

## Persistent execution

Checkpoints are reused only when input fingerprints match and every recorded
artifact retains its expected SHA-256 hash. Safe Workbench jobs can recover
after backend restart; malformed or exhausted recovery requests fail closed for
human inspection. On an interrupted drafting attempt, inspect **Agent
timeline** to see which results were reused. Search, Citation Auditor and
Final Verification rerun within each replayed drafting attempt.
