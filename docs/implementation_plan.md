# Development Status and Roadmap

This document describes the maintained product as of v0.9.2. The original
course submission is archived under `docs/course-project/`.

## Implemented

- Deterministic and optional OpenAI-compatible multi-agent execution.
- Versioned Memory, General and Custom review profiles and editable local
  research plans. The same approved plan guides retrieval, writing and review.
- Per-agent checkpoints for interrupted drafts, with protected gates rechecked
  and lifecycle events visible in the bilingual Workbench.
- Persistent SQLite workflow state, checkpoints, resume, cancellation, recovery,
  retention, and reproducible run artifacts.
- arXiv and Semantic Scholar discovery with durable retries, deduplication,
  screening, and mandatory human corpus approval.
- Optional [supplemental discovery](../site/supplemental-discovery.md)
  for evidence gaps, with manual or automatic query authorization, saved
  budgets, replay checks and explicit stop reasons. Paper approval stays manual.
- Run and agent usage reporting for calls, retries, failures, reuse, timing,
  token counts and [estimated costs](configuration.md#model-pricing-and-usage).
- A local bilingual Workbench backed by the same services and database as the
  CLI.
- A thin `WorkbenchService` compatibility facade delegating to focused run,
  discovery, evidence, export, diagnostics, and presentation modules.
- Plugin registries for literature providers and replaceable generative agents,
  with protected citation and final-verification roles.
- Citation-key validation, Writer feedback loops, post-polish verification, and
  opt-in citation-scoped PDF evidence verification.
- [Claim verification](evidence_verification.md) with local BM25 retrieval,
  reranking, optional semantic review and independent adjudication, per-assessment
  checkpoints, checked quotes and cross-study conflict review.
- Workbench claim coverage, bounded evidence revisions and supplemental
  search requests, plus an [offline benchmark](../benchmarks/claim_verification/README.md).
- Append-only Agent execution journals with per-attempt manifests, versioned
  Writer drafts, expert reports, and SQLite stage events that survive failure or
  interruption.
- Versioned claims, fingerprint-bound human evidence decisions, historical PDF
  evidence retention, and deterministic audit ZIP export.
- Fingerprint-bound corpus decisions, run-scoped evidence chunk identities,
  fail-closed post-Polish semantic anchors, and staged transactional PDF import.
- Exclusive per-database Workbench ownership that prevents one backend from
  interrupting another backend's live durable Jobs.
- Replayable Job requests with bounded automatic restart recovery and a durable
  SQLite event feed consumed through Server-Sent Events.
- macOS/Linux packaging and CI across Python 3.11 and 3.12, plus real Chromium
  Workbench tests for completion, refresh recovery, selection, and localization.
- Public GitHub Pages documentation with strict builds, an English core guide,
  a Chinese quick start, and an explicit static-site security boundary.

## Reliability fixes in v0.8.2

- Compare numbers and units with the cited passage and preserve ordered
  comparisons during polishing.
- Restore approval waits from checkpoints, validate interrupted PDF indexing
  and replay queued Resume jobs using execution history.
- Preserve the selected run and unsaved review notes when background jobs finish.
- Match approved candidates against seed identifiers before assigning keys.

## Next Priorities

1. Continue the compatibility-preserving modularization with
   `storage/sqlite.py`, followed by `workbench/server.py` and `cli.py`. Keep thin
   facades at existing import paths and do not change public commands, artifacts,
   database behavior, or plugin contracts.
2. Add optional OCR for scanned or low-quality PDFs, recording the OCR engine,
   version, and derived-text provenance in document artifacts.
3. Improve evidence review with side-by-side PDF page viewing and passage-level
   navigation in the Workbench.
4. Add Windows-compatible activity locking after preserving the current
   interruption and concurrency semantics in platform-neutral tests.

## Compatibility Rules

- Keep deterministic mode available without model credentials.
- Preserve the approved profile across all writing and review roles. Keep
  metadata-based synthesis distinct from optional source-passage verification.
- Preserve citation, corpus-approval, checkpoint, and final-verification gates.
- Treat SQLite migrations and artifact contracts as versioned public behavior.
- Keep legacy `python3 -m src.memory_review_pipeline` imports and commands working
  until a documented major-version removal.
- Add characterization tests before moving behavior between modules.
