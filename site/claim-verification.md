# Claim verification

Use full text to check what each cited paper says about a specific claim.
For example, a paper reporting 92% **recall** does not establish 92%
**accuracy**, even if another paper reports that accuracy.

## Choose a mode

In the Workbench, enable full text and select **Claim verification mode**.
From the CLI, set the mode when starting the run:

```bash
literature-review start --topic "Memory-Augmented LLM Agents" \
  --corpus data/papers.json --full-text --verification-mode deterministic
```

| Mode | How the verifier checks a claim |
| --- | --- |
| `deterministic` (default) | Local rules check wording, polarity, quantities and units. No verification model is called. |
| `hybrid` | A model also assesses the claim against the selected passages. Support requires agreement with local checks. |
| `hybrid_adjudication` | On disagreement or semantic uncertainty, a second role assesses the same evidence without seeing the first verdict. |

Both hybrid modes require full text and [model credentials](configuration.md#claim-verification).
They send the claim, citation key, chunk IDs and passage text to the configured
endpoint, even with a deterministic Writer. The second role may use the same
model. Neither role can clear a local block. Full text can download PDFs in
any mode. Check [data handling](security.md#full-text-verification) first.

To keep supplemental search available, also start with
`--discover --research-mode manual` and [set a budget](supplemental-discovery.md#set-limits).
Resolve the initial corpus review before drafting.

## Read the evidence

Open **Claim evidence review**. Filter by status, select a claim, then compare
the clause with its original sentence and each cited passage. For CLI inspection:

```bash
literature-review documents RUN_ID
literature-review claims RUN_ID
literature-review evidence RUN_ID
```

1. Check the citation key and page range. The verifier searches only that
   paper in this run. Local BM25 retrieval shortlists up to 10 passages,
   reranks to five and checks the top three by default.
2. Compare the local verdict with any semantic and adjudication results.
   The Workbench shows source text and validated quotations as plain text.
   Quotes must match the identified chunks. A model explanation is not evidence.
   An `uncertain` result blocks completion.
3. Inspect possible cross-study conflicts. Two supported claims can report
   different values or opposite directions. Compare populations, metrics,
   methods and conditions before deciding whether the difference matters.

Use **View in PDF** in the [evidence workspace](evidence-workspace.md) to
compare a passage with its page. Evidence grades describe source provenance,
not support. Check the page even for grade A: offsets alone do not ensure
that the viewer can draw a precise highlight.

**Coverage** counts each citation-requiring claim once, using its worst
verdict. If one of two citations is only partially supportive, the claim
does not count as supported. Conflicts are counted separately by affected
claim. Even 100% coverage can leave a conflict awaiting review.

## Resolve a blocked claim

At `awaiting_evidence_review`, first check whether the correct PDF is present.
Import a searchable copy you have permission to use if necessary:

```bash
literature-review import-pdf RUN_ID CITATION_KEY /path/to/paper.pdf
literature-review evidence RUN_ID
```

Import can call the configured verifier again. Refresh after replacement.
A decision is valid only for the exact blocking results reviewed. If their
fingerprints change, the previous decision remains history.

For each unresolved claim in the latest draft, choose an action and give a reason.

| Action | When to use it |
| --- | --- |
| `require_revision` | Ask Writer to correct, narrow or remove the claim. The run allows two rounds of human-requested evidence revisions, separate from the panel's revision limit. |
| `accept_risk` | Every blocker for the claim is `full_text_unavailable`. This records missing evidence, not support. |
| `request_search` | All blockers are `not_found` or `partially_supported`. Supplemental research must be enabled with a round available and budget remaining. |
| `acknowledge_conflict` | Every blocker is `supported` with a flagged cross-study conflict. Record why the difference is acceptable in context. |

No action waives a `contradicted` result. Correct the source or request revision.
For example, for one blocking result use its current `fingerprint`:

```bash
literature-review evidence-decide RUN_ID CLAIM_ID \
  --action require_revision --verification-fingerprint FINGERPRINT \
  --reason "The passage reports recall, not accuracy."
literature-review resume RUN_ID
```

Repeat `--verification-fingerprint` for each blocker on that claim. The
fingerprints are mandatory for conflict acknowledgements. Save
decisions for all affected claims, **then resume**. A search request is not
query approval. In manual mode, [review the proposal](supplemental-discovery.md)
and resume separately. Even in auto mode, new papers require human approval
before use. A search does not guarantee a new paper or a supported claim.

## Limits and recovery

Scans, tables, unfamiliar phrasing and equivalent units can defeat extraction
or matching. The shortlist can miss a relevant passage. An exact quotation
can still lack context. Read the original pages before relying on a finding.

Resume uses the [original verification settings](reliability.md#full-text-evidence-verification).
Start a new run to switch modes. If the generated survey changed on disk,
restore the draft from that run before resuming. When sharing an audit ZIP, remember that
`--no-pdfs` does not remove extracted passages.

## Offline benchmark

From the repository root, use the development split while changing rules:

```bash
python3 -B -m benchmarks.claim_verification --split dev
python3 -B -m benchmarks.claim_verification --split dev --baseline previous-dev.json
```

Reserve `--split holdout` and `--split all` (the default) for evaluation
after the rules are fixed. Compare only reports with the same split,
dataset hash and format.

The [benchmark](https://github.com/DavidZ05/multi-agent-literature-review-system/blob/main/benchmarks/claim_verification/README.md)
uses synthetic claims and prebuilt passages. It probes the deterministic
verifier and citation attribution, not OCR, PDF parsing, claim extraction, hybrid
models or performance on real reviews.

### v0.9.3 results

These percentages are for the local `deterministic-v4` rules. Precision
and recall count only a verdict of **supported** as acceptance. Attribution
requires identifying the correct source and rejecting the distractor.

| Split | Cases | Precision | Recall | F1 | Contradictions detected | Attribution |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Development | 84 | 100.0% | 73.5% | 84.7% | 54.5% | 65.5% |
| Frozen holdout | 36 | 100.0% | 37.5% | 54.5% | 0.0% | 22.2% |
| Combined | 120 | 100.0% | 62.0% | 76.5% | 39.1% | 52.5% |

The verifier accepted 31 of 50 supported claims and none of the 70
negative cases. On the holdout it explicitly identified **0 of 13**
contradictions, although it blocked all 13. A blocked claim can be true,
false or missing context. Read the original page before resolving it.
These results do not establish that automated approval is reliable.
