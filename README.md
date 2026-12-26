# Multi-Agent Literature Review System

[![CI](https://github.com/DavidZ05/multi-agent-literature-review-system/actions/workflows/ci.yml/badge.svg)](https://github.com/DavidZ05/multi-agent-literature-review-system/actions/workflows/ci.yml) [![Documentation](https://github.com/DavidZ05/multi-agent-literature-review-system/actions/workflows/docs.yml/badge.svg)](https://davidz05.github.io/multi-agent-literature-review-system/)

A local-first, inspectable workflow for literature discovery, human corpus
approval, multi-agent drafting and review, citation verification, optional PDF
evidence checking, and reproducible audit export.

Select **General** for a new topic, **Custom** to supply your own outline, or
**Memory** for the original agent-memory survey. Preview and approve the
[research plan](site/research-plans.md) before discovery. Deterministic drafts
organize approved records; verify the findings before citing them.

## Quick Start

Supported platforms: macOS or Linux with Python 3.11 or 3.12.

```bash
git clone https://github.com/DavidZ05/multi-agent-literature-review-system.git
cd multi-agent-literature-review-system
python3 -m pip install -e .
literature-review --help
literature-review doctor
```

`doctor` initializes local storage and checks the packaged corpus and runtime
configuration without contacting a model or literature provider.

Run the bundled deterministic review once:

```bash
literature-review
```

## Workbench

Start the local bilingual Workbench:

```bash
literature-review-workbench
```

`literature-review ui` is equivalent. The server only accepts `127.0.0.1` or
`localhost` and uses the same SQLite database and artifacts as the CLI:

```text
.review-workflow/workflow.db
.review-workflow/artifacts/
```

Only one Workbench backend may own a database at a time. Inspect **Research
progress** for rounds, gaps and usage per agent. The Agent timeline shows
which results were reused [after interruption](site/reliability.md).

Custom paths precede the subcommand:

```bash
literature-review --db /path/to/workflow.db --artifacts /path/to/artifacts \
  ui --port 8766 --no-browser
```

## Persistent CLI

Start the memory example (for other topics use [plan and approve](site/research-plans.md)):

```bash
literature-review start \
  --topic "Memory-Augmented LLM Agents" \
  --corpus data/papers.json
```

The command returns a `run_id` used by management commands:

```bash
literature-review status RUN_ID
literature-review events RUN_ID
literature-review list
literature-review resume RUN_ID
literature-review cancel RUN_ID
literature-review delete RUN_ID
```

`Ctrl+C` pauses an executable stage. Resume continues from the latest valid
checkpoint only when its input fingerprint and artifact hashes still match.
Deletion is permanent and is restricted to terminal runs.

The legacy entrypoint remains available: `python3 -m src.memory_review_pipeline`.

## Deterministic and API Modes

Deterministic mode is the default and requires no model API:

```env
AGENT_BACKEND=deterministic
AGENT_API_MODE=single
```

For an OpenAI-compatible API, create `.env` once and edit its existing values.

```bash
cp -n .env.example .env
```

```env
AGENT_BACKEND=api
AGENT_API_MODE=single
AGENT_API_BASE_URL=https://api.example.com/v1
AGENT_API_KEY=replace-with-your-key
AGENT_MODEL=replace-with-model-name
```

Load your edits before launching the CLI or Workbench.

```bash
set -a
source .env
set +a
literature-review doctor
```

Multi-agent mode supports separate models, temperatures, keys, and timeouts for
Writer, Domain Expert, Structure Mentor, Review Synthesizer, Polish, and
Evaluation / Reflection. Search, Citation Auditor, and Final Verification remain
deterministic protected roles.

See [Runtime Configuration](docs/configuration.md) for single and per-agent
profiles, local model endpoints, validation rules, and secret handling.

## Automatic Literature Discovery

Search arXiv and Semantic Scholar before drafting:

```bash
literature-review start \
  --topic "Memory-Augmented LLM Agents" \
  --corpus data/papers.json \
  --discover \
  --providers arxiv semantic_scholar \
  --max-results 10
```

New papers are normalized, deduplicated, screened, and held at
`awaiting_corpus_approval`. They cannot be cited until a human approves them.
A decision records the exact candidate snapshot and fingerprint reviewed;
material metadata changes discovered later require a new decision.
Matches retain the seed key. Even zero initial candidates require review.

```bash
literature-review candidates RUN_ID --status pending
# Optional before approval. Review any new candidates after retrying.
literature-review retry-discovery RUN_ID --providers arxiv --max-results 20
# After all decisions, check readiness and continue.
literature-review close-discovery RUN_ID
literature-review resume RUN_ID
```

arXiv needs no key. Semantic Scholar supports limited anonymous use; configure
`SEMANTIC_SCHOLAR_API_KEY` for steadier quota. See
[Literature Discovery and Approval](docs/discovery.md) for approval, rejection,
deferral, exact queries, retries, and failure behavior.

### Supplemental discovery

Add `--research-mode manual` to a `start --discover` command to review
proposed queries for evidence gaps.
`auto` authorizes queries only; `off` is the default. Both active modes allow
seedless starts. New papers always need human approval before citation.

```bash
literature-review research-progress RUN_ID
# At awaiting_research_approval, use pending_plan.plan_id and choose approve or decline.
literature-review research-decide RUN_ID --plan-id PLAN_ID --action approve
literature-review resume RUN_ID
```

Saving a decision does not start a job. Resume separately. The workflow checks
[active time and cost limits](site/supplemental-discovery.md) before supplemental
searches, not during ordinary calls. Unknown API usage or
[pricing](docs/configuration.md#model-pricing-and-usage) blocks additional rounds when capped.

## Full-Text Evidence Verification

Check each claim against its own cited PDFs in [v0.9.2](site/releases/v0.9.2.md):

```bash
literature-review start \
  --topic "Memory-Augmented LLM Agents" \
  --corpus data/papers.json \
  --full-text --verification-mode deterministic
```

The default verifier ranks passages locally. With credentials, `hybrid` sends
claims and selected passages to a model; `hybrid_adjudication` can request an
independent second assessment. Neither can clear a local block. Explicit mode
overrides `CLAIM_VERIFICATION_MODE`. PDF downloads may still use the network.

```bash
literature-review documents RUN_ID
literature-review evidence RUN_ID
literature-review import-pdf RUN_ID CITATION_KEY /path/to/paper.pdf
literature-review export RUN_ID --output RUN_ID-audit.zip
```

In **Claim evidence review**, inspect passages and conflicts, record a decision,
then resume. See [decision rules](docs/evidence_verification.md) for revision,
search, risk and conflict handling. Run the [offline benchmark](benchmarks/claim_verification/README.md)
from the repository root with `python3 -B -m benchmarks.claim_verification`.

## Safety Model

- Writer receives the supplied seed corpus plus approved discovery records.
- Writer citations must belong to the approved allowlist.
- Citation Auditor checks unknown keys, high-risk facts without citations,
  required structure, and lightweight metadata alignment.
- Reviewer feedback returns to Writer; deterministic and API Writers consume the
  same blocking claim fields, and an unchanged revision is marked stalled.
- Polish is prompted to make wording-only changes. Final Verification rejects
  citation count, order, context, heading, reference, high-risk factual, or
  protected semantic-anchor drift and retains the accepted pre-polish draft.
- Optional full-text verification checks numerical agreement with cited passages.
- Full-text Evaluation runs after claim verification and includes the final
  evidence decision; it is not emitted while human evidence review is pending.
- Each Drafting attempt keeps versioned drafts, panel reports, and Agent events
  under `agent_runs/attempt_NNN/` for interruption-safe auditing.

Check numbers, units and comparison direction against the cited pages even when
verification passes. See [Workflow Design](docs/workflow_design.md) and [Security](SECURITY.md).

## Plugins

Inspect installed plugins with `literature-review plugins` and `literature-review doctor`.

Plugins use standard Python entry points. Provider plugins extend discovery;
agent plugins may replace generative roles. Protected Search, Citation Auditor,
and Final Verification roles cannot be replaced. Plugins are trusted Python code
and are not sandboxed.

See [Plugin Development](docs/plugin_development.md) for contracts and packaging
examples.

## Documentation

- [Public Documentation Website](https://davidz05.github.io/multi-agent-literature-review-system/)
- [中文快速开始](https://davidz05.github.io/multi-agent-literature-review-system/zh/quick-start/)
- [Documentation Map](docs/README.md)
- [Development Status and Roadmap](docs/implementation_plan.md)
- [Security](SECURITY.md)
- [Contributing](CONTRIBUTING.md)
- [Changelog](CHANGELOG.md)

## Project Structure

```text
data/                         verified seed corpus
docs/                         maintained guides and course archive
site/                         GitHub Pages documentation source
outputs/                      default one-shot artifacts
prompts/                      archived course role specifications
src/literature_review/        canonical package
  profiles/ and planning/     review contracts and local planning
  documents/                  PDF acquisition and parsing
  discovery/                  search, normalization, screening, approval
  observability/              run timing and per-agent usage
  plugins/                    provider and agent registries
  storage/                    artifacts and SQLite persistence
  verification/               claims, retrieval, evidence decisions
  workbench/                  local HTTP UI and application services
  workflow/                   persistent state machine and handlers
tests/                        unit, integration, and browser tests
```

## Troubleshooting

- `configuration_error`: validate `.env` with `literature-review doctor`.
- `retry_wait`: inspect events and resume after the provider becomes available.
- No initial candidates: adjust queries or retry one provider at a time.
- Supplemental search stopped: check `stop_reason` in `research-progress RUN_ID`.
- Workbench does not open: run `literature-review ui --no-browser` and open the
  printed loopback URL.
- `awaiting_evidence_review`: inspect evidence, import a PDF, or record a human
  decision before resuming.
- SSL errors: clients use `certifi`; check `SSL_CERT_FILE` and local proxy
  settings when certificate overrides are active.

## Development

```bash
python3 -m unittest discover -s tests -v
python3 -m compileall -q src tests
python3 -m pip wheel . --no-deps --wheel-dir dist
```

Only browser tests need Node.js 20+. Restore test dependencies with `npm ci`.

```bash
npm ci
npx playwright install chromium
npm run test:browser
python3 -m pip install -r requirements-docs.txt
mkdocs build --strict
npm run test:docs:browser
```

CI runs on branch pushes and pull requests, not on tag pushes. To check a
tag separately, use `gh workflow run ci.yml --ref TAG`. CI tests the package
on macOS and Linux with Python 3.11 and 3.12, and the Workbench and docs
in Chromium with Node.js 24. Live provider checks are opt-in:

```bash
RUN_LIVE_PROVIDER_TESTS=1 python3 -m unittest tests.test_live_providers -v
```

## Course Project Archive

The original assignment-facing materials remain under `docs/course-project/`,
including `docs/course-project/FINAL_SUBMISSION.md`. They preserve the project
history and are not the current product manual.
