# Literature Discovery and Approval

With an [approved plan](../site/research-plans.md), discovery uses its queries
and weights candidate overlap with its keywords. Legacy runs retain the memory
coverage terms. Inclusion and exclusion criteria guide human screening; they
do not automatically approve, exclude or verify a paper.

## Start Discovery

```bash
literature-review start \
  --topic "Memory-Augmented LLM Agents" \
  --corpus data/papers.json \
  --discover \
  --providers arxiv semantic_scholar \
  --max-results 10
```

The default planner creates topic, survey, evaluation, and reliability query
variants. Repeat `--query` to provide up to eight exact scholarly queries:

```bash
literature-review start \
  --topic "Memory-Augmented LLM Agents" \
  --corpus data/papers.json \
  --discover \
  --query "memory augmented language agents survey" \
  --query "long term memory evaluation for LLM agents"
```

Successful initial discovery pauses at `awaiting_corpus_approval`, including
when it produces zero candidates. Replaying the screening checkpoint restores
this wait. See [recovery after interruption](../site/reliability.md).

## Review Candidates

```bash
literature-review candidates RUN_ID --status pending

literature-review approve RUN_ID CANDIDATE_ID \
  --reason "Core evidence" \
  --category "memory mechanism" \
  --contribution "Introduces a reflective memory mechanism." \
  --tags memory reflection

literature-review reject RUN_ID CANDIDATE_ID \
  --reason "Outside the review scope"

literature-review defer RUN_ID CANDIDATE_ID \
  --reason "Full text should be checked first"
```

For more results, [retry discovery](#retry-discovery) before resuming.
Once every pending candidate has a decision, check readiness and continue.

```bash
literature-review close-discovery RUN_ID
literature-review resume RUN_ID
```

`close-discovery` checks for pending decisions and reports readiness.
`resume` advances the run. With zero approved candidates, the seed corpus
is the only source for drafting. With no seed records, the run stays at the
gate until a paper is approved. Before assigning a citation key the merger
checks DOI, arXiv ID and normalized source URLs across the seeds and approved
candidates. Linked records retain the seed key even when one candidate
provides the DOI and another connects it to the seed URL. The approved candidate
snapshot and its decision remain available for audit.

## Retry Discovery

Retry initial discovery inside the same run after rate limiting, narrow
queries, or poor results. This option closes once a supplemental round
has been proposed:

```bash
literature-review retry-discovery RUN_ID \
  --providers arxiv \
  --max-results 20 \
  --query "memory augmented language agents" \
  --query "LLM agent memory benchmark"

literature-review discovery-attempts RUN_ID
```

Each retry is durable. Existing candidates and append-only human decisions are
preserved; new papers are deduplicated against the accumulated pool. Attempt
records store provider selection, queries, limits, failures, and the
retrieved/normalized/deduplicated/screened/new-candidate funnel.

Every corpus decision stores the exact candidate snapshot and a canonical
SHA-256 fingerprint. Screening scores, recommendations, and provider provenance
may be refreshed without invalidating a decision. A change to bibliographic,
identifier, source, abstract, or PDF metadata returns the candidate to `pending`
so the earlier human decision cannot authorize different material later.

Provider responses are cached in SQLite for 24 hours. arXiv calls are spaced by
at least three seconds, and Semantic Scholar calls use conservative throttling.
If every provider fails in initial discovery, the run enters `retry_wait`.
Partial failures remain inspectable and do not discard successful results.

## Supplemental Discovery

Add `--research-mode manual` or `--research-mode auto` to a `start`
command with `--discover`. Both allow a seedless start. Omitting the mode
keeps it `off`. The initial plan, any supplemental query proposal and the
candidate decisions are separate approvals. In auto mode **only** the
supplemental query decision is automatic.

```bash
literature-review start --topic "Memory-Augmented LLM Agents" \
  --discover --providers arxiv --max-results 5 \
  --research-mode manual --research-max-rounds 2 \
  --research-max-queries 3 --research-max-results 10 \
  --research-max-revisions 2 --research-timeout-minutes 30
```

Resolve the initial corpus gate and resume as above. If the panel check
identifies missing evidence, inspect the proposed queries and gap areas:

```bash
literature-review research-progress RUN_ID
```

Only at `awaiting_research_approval`, replace `PLAN_ID` with the exact
`pending_plan.plan_id`. Choose one action: `approve` allows this round
subject to a fresh budget check; `decline` ends supplemental searches.

```bash
literature-review research-decide RUN_ID --plan-id PLAN_ID --action approve
literature-review resume RUN_ID
```

Saving either decision starts no job. After resume, review any new
candidates as usual. The initial `--max-results` does not set the
supplemental limit. See [all limits and stop reasons](../site/supplemental-discovery.md)
and [API usage pricing](configuration.md#model-pricing-and-usage).

In a full-text run, you can also [request a search during evidence review](evidence_verification.md#inspect-and-repair-evidence)
for missing or partial passage support. This uses the existing supplemental
budget. Resume after the evidence decision, then approve the query proposal
separately in manual mode. New papers always require human review.

### Workbench JSON

The local Workbench accepts an optional `research_budget` object on
`POST /api/runs`. This seedless Memory example shows the defaults except
for opting into manual mode. Omit fields inside the object to use defaults.
Use JSON integers for counts and minutes, and a positive number or `null`
for the optional cost cap. Unknown fields are rejected.

```json
{
  "topic": "Memory-Augmented LLM Agents",
  "corpus_path": "",
  "discover": true,
  "providers": ["arxiv"],
  "max_results": 5,
  "research_budget": {
    "mode": "manual",
    "max_rounds": 2,
    "max_queries": 3,
    "max_results": 10,
    "max_revisions": 2,
    "timeout_minutes": 30,
    "max_cost_usd": null
  }
}
```

To check approved papers against source pages, add the optional
[full-text and OCR fields](evidence_verification.md#workbench-json) at the
top level of the start object, not inside `research_budget`.

`GET /api/runs/<id>` includes `research_progress`, the same object printed
by `research-progress`:

| Field | Meaning |
| --- | --- |
| `budget` | Run settings; absent legacy budgets default to mode `off`. |
| `rounds` | One-based `round`, `plan_id`, `queries`, `gaps`, `status`, `added_candidates`, `added_papers` and `resolved_gaps` per proposal. |
| `pending_plan` | Current manual proposal with ID, round, queries and gaps, or `null`. |
| `gaps`, `stop_reason` | Latest gaps as `kind` and `area` pairs; reason for ending supplemental searches, or `null`. |
| `usage` | Run `active_ms` and `waiting_ms`, totals for `calls`, `retries`, `failures`, `reused`, `input_tokens`, `output_tokens`, `cost_usd`, and an `agents` breakdown with `agent_id` and `duration_ms`. Unknown measurements are `null`. |

Send `{"action":"approve","plan_id":"PLAN_ID"}` or the corresponding
`decline` action to `POST /api/runs/<id>/research-decision` using the
current pending ID. The decision returns HTTP 200 without queuing a job.
Separately, `POST /api/runs/<id>/resume` with `{}` queues execution.
Resuming before a required decision returns HTTP 409
(`research_approval_required`). All mutations require the usual local
origin and Workbench token checks.

### Supplemental Recovery

Refresh progress after a disconnect. If the latest round is already
approved or declined and the run is still waiting at the query gate,
resume without sending a second decision. Stale IDs are rejected. Do not
use `retry-discovery` to bypass a supplemental decision or a stopped loop.

During `supplemental_discovery`, a provider/query dispatch is journaled
under the proposal ID. On replay, completed responses under
`discovery/supplemental/<plan_id>/` are checked against their recorded
hashes and counts. Failed requests, ambiguous dispatches and invalid
responses are skipped rather than reissued. Inspect
`literature-review events RUN_ID` and `literature-review discovery-attempts RUN_ID`
for partial results. If all supplemental
providers fail, check for `provider_failure` rather than assuming initial
discovery's retry policy. With no new candidates the workflow returns to
drafting; with pending candidates it waits for human decisions.

## Topic Scope

For a different topic, use a General or Custom plan. Supply your own corpus
or omit it and enable discovery. Using only a new topic string in the legacy
command changes retrieval but keeps the memory writing template. Retry uses
the approved queries unless you supply new ones for that attempt.
