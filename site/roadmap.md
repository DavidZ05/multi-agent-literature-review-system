# Roadmap

[v0.9.1](releases/v0.9.1.md) adds [bounded supplemental discovery](supplemental-discovery.md)
and per-agent usage reporting to the editable research plans and resumable
agent execution introduced in [v0.9.0](releases/v0.9.0.md).

## Next priorities

1. **Model-backed semantic claim verifier** behind the existing citation-scoped,
   fail-closed verification contract.
2. **OCR provenance** for scanned or low-quality PDFs.
3. **Side-by-side evidence review** with PDF page and passage navigation.
4. **Platform-neutral activity locking** with Windows coverage.

## Compatibility commitments

- Deterministic mode remains available without model credentials.
- Corpus approval, citation, checkpoint, and final-verification gates remain
  protected.
- SQLite migrations and artifact contracts are versioned public behavior.
- Legacy `python3 -m src.memory_review_pipeline` commands remain supported until
  a documented major-version removal.

Detailed implementation status lives in
[`docs/implementation_plan.md`](https://github.com/DavidZ05/multi-agent-literature-review-system/blob/main/docs/implementation_plan.md).
