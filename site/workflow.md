# Workflow

The persistent workflow separates retrieval, human decisions, generation, and
verification. Every executable stage records events and artifacts before the
state machine advances.

```mermaid
flowchart TD
    A[Research request] -->|Discovery enabled| B[Discovery and screening]
    A -->|Seed only| P{Full text enabled?}
    B --> C[Human corpus review]
    C -->|Resume after decisions| P
    P -->|Yes| Q[Acquire PDFs and index passages]
    Q --> D[Writer draft]
    P -->|No| D
    D --> E[Expert review panel]
    E --> F[Review synthesizer]
    F -->|Revise within limit| D
    F -->|Stalled or exhausted| X[Stop for review]
    F -->|Accept| G[Polisher]
    G --> H[Final verification]
    H -->|Pass| V{Full text enabled?}
    H -->|Reject edit| R[Recheck accepted draft]
    R -->|Pass| V
    R -->|Fail| X
    V -->|No| I[Evaluation and reflection]
    V -->|Yes| T{Claim verification}
    T -->|Supported| I
    T -->|Blocked| U[Human evidence review]
    U -->|Import PDF| T
    U -->|Require revision| D
    U -->|Accept unavailable text risk| I
```

## Discovery and screening

arXiv and Semantic Scholar providers normalize results into a shared candidate
contract. The pipeline deduplicates candidates, records provider failures, and
scores relevance without making candidates citable.

## Human corpus approval

An approved candidate receives a deterministic citation key and joins the
validated corpus. Rejected and deferred candidates remain in the decision
history. Material metadata changes invalidate stale approval fingerprints.
Resolve each pending candidate, then resume. With zero approvals, Writer uses
the supplied seed corpus. Matching source identifiers retain the seed key.

## Draft and expert feedback

Writer receives the approved search report. Independent reviewer roles assess
coverage, argument structure, claim-source alignment, and process reliability.
The synthesizer returns blocking findings to Writer for a bounded revision loop.

## Polish and final verification

Polisher may improve prose but cannot add, remove, or rename citations. Final
verification checks the polished result, including citation integrity and
semantic anchors such as negation, numbers, direction, comparison, and modality.
If the edit fails verification, the system rechecks the accepted draft.
In full-text runs, unresolved claims require evidence review before evaluation.
Audit ZIP export is available on request.

## Persistent execution

Checkpoints are reused only when input fingerprints match and every recorded
artifact retains its expected SHA-256 hash. Safe Workbench jobs can recover
after backend restart; malformed or exhausted recovery requests fail closed for
human inspection.
