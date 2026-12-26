# Roadmap

[v0.9.3](releases/v0.9.3.md) adds an [evidence workspace](evidence-workspace.md)
for side-by-side PDF review, optional local OCR and page provenance.
Source grades complement [claim verification](claim-verification.md);
they do not change the approval rules. The expanded
[offline benchmark](claim-verification.md#offline-benchmark) separates
development and holdout cases.

The SQLite facade, CLI commands and Workbench routes now delegate to
focused modules. Existing databases and commands remain supported.

## Next priorities

Improve recognition of paraphrases and explicit contradictions while
preserving citation scope. The [holdout results](claim-verification.md#v093-results)
show that many supported claims still need manual review.

Test activity locking and interruption recovery across platforms before
adding Windows support. A second Workbench must not take over a live
database, and concurrent operations on the same run must remain protected.

## Compatibility commitments

- Deterministic mode remains available without model credentials.
- Corpus approval, citation, checkpoint, and final-verification gates remain
  protected.
- SQLite migrations and artifact contracts are versioned public behavior.
- Legacy `python3 -m src.memory_review_pipeline` commands remain supported until
  a documented major-version removal.

Detailed implementation status lives in
[`docs/implementation_plan.md`](https://github.com/DavidZ05/multi-agent-literature-review-system/blob/main/docs/implementation_plan.md).
