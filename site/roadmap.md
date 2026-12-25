# Roadmap

[v0.9.0](releases/v0.9.0.md) introduces editable research plans, profile-aware
reviews, an Agent timeline, and resumable agent execution.

## Next priorities

1. **Bounded supplemental discovery** for evidence gaps, with human approval,
   query budgets, and a limit on additional rounds.
2. **Usage reporting** for call counts, latency, tokens and cost when available.
3. **Model-backed semantic claim verifier** behind the existing citation-scoped,
   fail-closed verification contract.
4. **OCR provenance** for scanned or low-quality PDFs.
5. **Side-by-side evidence review** with PDF page and passage navigation.
6. **Platform-neutral activity locking** with Windows coverage.

## Compatibility commitments

- Deterministic mode remains available without model credentials.
- Corpus approval, citation, checkpoint, and final-verification gates remain
  protected.
- SQLite migrations and artifact contracts are versioned public behavior.
- Legacy `python3 -m src.memory_review_pipeline` commands remain supported until
  a documented major-version removal.

Detailed implementation status lives in
[`docs/implementation_plan.md`](https://github.com/DavidZ05/multi-agent-literature-review-system/blob/main/docs/implementation_plan.md).
