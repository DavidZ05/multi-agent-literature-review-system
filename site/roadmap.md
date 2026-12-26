# Roadmap

[v0.9.2](releases/v0.9.2.md) adds optional semantic review, independent
adjudication and conflict checks to [claim verification](claim-verification.md).
Evidence requests share the [supplemental discovery](supplemental-discovery.md)
budget introduced in [v0.9.1](releases/v0.9.1.md).

## Next priorities

1. **OCR provenance** for scanned or low-quality PDFs.
2. **Side-by-side evidence review** with PDF page and passage navigation.
3. **Platform-neutral activity locking** with Windows coverage.

## Compatibility commitments

- Deterministic mode remains available without model credentials.
- Corpus approval, citation, checkpoint, and final-verification gates remain
  protected.
- SQLite migrations and artifact contracts are versioned public behavior.
- Legacy `python3 -m src.memory_review_pipeline` commands remain supported until
  a documented major-version removal.

Detailed implementation status lives in
[`docs/implementation_plan.md`](https://github.com/DavidZ05/multi-agent-literature-review-system/blob/main/docs/implementation_plan.md).
