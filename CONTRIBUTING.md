# Contributing

Thanks for improving this literature review workflow. The project is designed to stay useful as a local-first research assistant, so contributions should keep reproducibility, citation integrity, and clear failure modes in mind.

## Development Setup

Use Python 3.11 or newer.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
```

Run the test suite before opening a pull request:

```bash
python3 -m unittest discover -s tests -v
```

Provider smoke tests may contact external services and should only be run when you explicitly want live network checks:

```bash
RUN_LIVE_PROVIDER_TESTS=1 python3 -m unittest tests.test_live_providers -v
```

Routine pushes and PRs run Ubuntu 3.11/3.12, macOS 3.12 and Chromium.
Use **Actions → CI → Run workflow** for all combinations including macOS
3.11. The same full matrix runs Mondays at 04:17 UTC. A hosted runner
cancellation is not a passing test. Inspect the annotations before retrying.

Use `python3 -B -m benchmarks.claim_verification --split dev` during development.
Keep the frozen holdout separate from rule tuning. PDF tests use temporary
documents. Ordinary tests simulate the OCR executable. For a real local
smoke test, install Tesseract and English trained data, then run
`python -m unittest tests.ocr_smoke -v`. Weekly and manual CI also run
this check on Ubuntu 3.12.

## Pull Request Guidelines

- Keep changes scoped to one behavior or workflow improvement.
- Add or update tests for behavior changes.
- Preserve deterministic citation and final verification gates.
- Do not commit local databases, generated run artifacts, API keys, or personal paper collections.
- Keep macOS and Linux behavior working unless the change is explicitly platform-specific.

## Commit Style

Use short imperative commit messages, for example:

```text
Add provider timeout diagnostics
```
