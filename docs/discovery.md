# Literature Discovery and Approval

The search accepts any topic. Screening gives extra weight to mechanism,
evaluation, reliability and multi-agent terms. Review matches against your
research question and seed corpus before approving them.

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

Successful discovery pauses at `awaiting_corpus_approval`, including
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
is the only source for drafting. Before assigning a citation key the merger
checks DOI, arXiv ID and normalized source URLs across the seeds and approved
candidates. Linked records retain the seed key even when one candidate
provides the DOI and another connects it to the seed URL. The approved candidate
snapshot and its decision remain available for audit.

## Retry Discovery

Retry inside the same run after rate limiting, narrow queries, or poor results:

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
If every provider fails, the run enters `retry_wait`. Partial failures remain
inspectable and do not discard successful results.

## Topic Scope

Discovery queries can target any scholarly topic. The bundled deterministic
Writer, Citation Auditor, Domain Expert, and structure template are currently
optimized for the included memory-augmented LLM agent survey. For a different
domain, discovery can still build and approve a corpus, but final synthesis
requires a future topic-general ReviewProfile. Replacing Writer alone does not
replace the protected review rubric.
