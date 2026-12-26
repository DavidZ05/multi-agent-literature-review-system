# Supplemental discovery

Suppose a review covers laboratory results but the approved papers say
nothing about field experiments. A follow-up search may help. If those
papers already describe field experiments and the draft omits them, the
problem belongs with Writer.

The local gap check compares approved metadata, the draft and panel feedback.
It can flag `evidence`, `writing`, `full_text` and `conflict` gaps. Only
`evidence` can prompt a search. These are coverage hints, not proof that a
claim is true or that the literature is complete.

## Choose a mode at start

Enable discovery in the Workbench and set **Supplemental research**, or pass
`--research-mode` to `start`. Both active modes require `--discover`. You
can omit the seed corpus in either mode.

| Mode | What happens after panel review |
| --- | --- |
| `off` (default) | No supplemental search. Initial discovery still runs if enabled. |
| `manual` | Inspect the gaps and exact queries before deciding on each round. |
| `auto` | Allow new queries within the budget without a query approval pause. |

**Every new paper still needs human approval before citation.** In manual
mode you see supplemental queries before they go to providers. Initial
discovery runs in either mode, so keep sensitive terms out of the topic
and plan.

## Try a manual round

This example uses the Memory template without seed papers. For another
subject, use an [approved General or Custom plan](research-plans.md).

```bash
literature-review start --topic "Memory-Augmented LLM Agents" \
  --discover --providers arxiv --max-results 5 \
  --research-mode manual --research-max-rounds 1 \
  --research-max-queries 2 --research-max-results 4
```

1. Replace `RUN_ID` with the returned ID. At `awaiting_corpus_approval`,
   review every pending candidate. Without seeds, approve at least one
   paper. If none qualify, retry initial discovery before resuming.
2. Resume to draft and review. Open **Research progress** or run
   `literature-review research-progress RUN_ID`. A round is possible,
   not guaranteed. Check `stop_reason` if there is no proposal.
3. At `awaiting_research_approval`, read `pending_plan.queries` and
   `pending_plan.gaps`. Use **Approve search** or **Decline**. In the CLI,
   replace `PLAN_ID` with the current `pending_plan.plan_id`, not the
   initial profile fingerprint. Use `decline` instead of `approve` to
   continue with the current corpus.

```bash
literature-review research-decide RUN_ID --plan-id PLAN_ID --action approve
literature-review resume RUN_ID
```

**Saving a decision does not start a job.** Resume separately. Approval allows
`supplemental_discovery` if the budget still permits it. Declining ends
supplemental research, not the review. If new candidates appear, decide on
each at the corpus gate and resume again. A search with no new candidates
does not require another empty-corpus review.

## Request a search during evidence review

For [full-text runs](claim-verification.md), `request_search` is a separate
way to raise an evidence gap. Every blocker on the claim must be `not_found`
or `partially_supported`. The run must still allow a supplemental round.
A missing PDF, contradiction or cross-study conflict does not qualify.
Save the decision and resume. The same budget, manual query decision (when
enabled) and human paper approvals apply. This does not reset the round count.

## Set limits

Use these `start` options or the matching fields in the Workbench.
Limits are saved with the run. Counts and minutes are integers.

| CLI option | Default | Range and scope |
| --- | --- | --- |
| `--research-max-rounds` | 2 | 1–5 supplemental rounds, excluding initial discovery |
| `--research-max-queries` | 3 | 1–8 query texts per round |
| `--research-max-results` | 10 | 1–50 results per query per provider |
| `--research-max-revisions` | 2 | 0–5 Writer revisions per drafting execution, excluding the initial draft |
| `--research-timeout-minutes` | 30 | 1–240 minutes of active run time, excluding waits |
| `--research-max-cost-usd` | Unset | Positive USD amount up to 1,000,000 |

In the example, `--max-results 5` applies to initial discovery. The extra
round can return up to eight records from arXiv before deduplication:
two queries times four results. Selecting a second provider gives it the
same allowance. Neither number guarantees new papers.

!!! warning "Not a billing ceiling"
    The workflow checks cumulative active time and estimated model cost
    before supplemental searches. Earlier run activity counts. During a
    round the workflow also checks time between searches. These checks
    do not cancel ordinary model calls or prevent later writing and review
    from incurring charges. With a cost cap, unknown API usage or
    [missing pricing](configuration.md#model-pricing) blocks another round.

## Read the result

Rounds start at 1. Compare `added_candidates` (new records to screen) with
`added_papers` (growth of the approved corpus). For example, declining all
three new papers means three candidates but zero added papers.
`resolved_gaps` lists evidence areas no longer flagged on reassessment.
Check the remaining `gaps` against the sources before relying on the draft.

| `stop_reason` | What to check |
| --- | --- |
| `gaps_resolved` | No evidence gap remains; writing or full-text issues can still be open. |
| `declined` | A human declined the proposal. |
| `no_new_queries`, `no_new_evidence` | No fresh query, no new candidates or no growth in approved papers. |
| `no_improvement` | Two consecutive rounds resolved no evidence gaps. |
| `round_limit`, `timeout`, `cost_limit` | The round, active-time or estimated cost threshold was reached. |
| `cost_unknown` | Check model names, pricing and reported token counts. |
| `provider_failure` | Inspect provider events and discovery attempts. |

A stop reason ends the current search loop. If `gaps_resolved` was recorded,
a later eligible evidence request can still use a remaining round.
A stop reason does not mark the review
successful or waive a blocking check. For interruptions or stale decisions,
see [recovery after interruption](reliability.md#recovery-after-interruption).
