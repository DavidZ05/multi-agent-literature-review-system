# Runtime Configuration

The deterministic backend is the default and requires no model credentials:

```env
AGENT_BACKEND=deterministic
AGENT_API_MODE=single
```

The review profile controls the topic and outline independently of API
settings. Without a plan, the original memory template remains the default.
Plan preview is local. Discovery contacts providers when enabled, and full-text
mode can fetch PDFs. Model-backed agents receive the approved plan as data.

## Load Local Environment Variables

Create a local file from the checked-in template:

```bash
cp -n .env.example .env
```

Edit the existing settings in `.env` using one of the profiles below. After
each edit, reload the file in the shell used to launch the CLI or Workbench.

```bash
set -a
source .env
set +a
```

`set -a` makes variables loaded by `source` available to child processes;
`set +a` restores normal shell behavior. Never commit `.env`.

## Single API Profile

```env
AGENT_BACKEND=api
AGENT_API_MODE=single
AGENT_API_BASE_URL=https://api.example.com/v1
AGENT_API_KEY=replace-with-your-key
AGENT_MODEL=replace-with-model-name
AGENT_TEMPERATURE=0.2
AGENT_TIMEOUT_SECONDS=60
```

All replaceable model-backed agents use this profile. Incomplete API settings
fail fast; the system does not silently fall back to deterministic generation.

## Per-Agent Profiles

```env
AGENT_BACKEND=api
AGENT_API_MODE=multi
AGENT_API_BASE_URL=https://api.example.com/v1
AGENT_API_KEY=replace-with-your-key
AGENT_MODEL=default-model

WRITER_AGENT_MODEL=writer-model
WRITER_AGENT_TEMPERATURE=0.4
POLISH_AGENT_MODEL=polish-model
POLISH_AGENT_TEMPERATURE=0.2
```

Supported prefixes are:

- `WRITER_AGENT_`
- `DOMAIN_EXPERT_AGENT_`
- `STRUCTURE_MENTOR_AGENT_`
- `REVIEW_SYNTHESIZER_AGENT_`
- `POLISH_AGENT_`
- `EVALUATION_REFLECTION_AGENT_`

Each prefix may override `API_BASE_URL`, `API_KEY`, `MODEL`, `TEMPERATURE`, and
`TIMEOUT_SECONDS`. Search, Citation Auditor, and Final Verification remain
protected deterministic roles.

Remote API base URLs must use HTTPS. Loopback endpoints such as
`http://127.0.0.1:11434/v1` are allowed for local OpenAI-compatible servers.
Temperatures must be between `0.0` and `2.0`; timeouts must be between `1` and
`600` seconds. Model API redirects are rejected so authenticated requests are
not forwarded to another location; configure the final endpoint directly.

## Claim Verification

Full text is opt-in. `AGENT_BACKEND=api` does not enable semantic verification,
and a deterministic Writer can be paired with a hybrid verifier. The following
defaults keep claim checks local:

```env
CLAIM_VERIFICATION_MODE=deterministic
EVIDENCE_TOP_K=3
SEMANTIC_VERIFICATION_MAX_RETRIES=2
```

- `CLAIM_VERIFICATION_MODE` applies to new full-text runs. The CLI
  `--verification-mode` or Workbench string `verification_mode` takes
  precedence. `hybrid` and `hybrid_adjudication` require explicit
  `--full-text` or `"full_text": true` and working API credentials.
- `EVIDENCE_TOP_K` is an integer from 1 to 5. It controls how many reranked
  passages per claim and citation are checked locally and supplied to each
  enabled verification role.
- `SEMANTIC_VERIFICATION_MAX_RETRIES` is an integer from 0 to 5. It limits
  retries for retryable transport failures per assessment. Zero still allows
  the initial request. Invalid model output is not a reason to grant support.

Both optional roles accept `API_BASE_URL`, `API_KEY`, `MODEL`, `TEMPERATURE`
and `TIMEOUT_SECONDS` overrides, even in single-provider mode. The semantic
verifier inherits the shared `AGENT_` settings unless overridden. With API
drafting, the consistency reviewer also inherits the shared profile. With
deterministic drafting it inherits the semantic verifier's profile. When an
override changes the endpoint origin (scheme, host or port), supply a dedicated
key for that role. Keys never implicitly follow an origin change. To
configure verification separately from writing, for example:

```env
AGENT_BACKEND=deterministic
SEMANTIC_VERIFIER_AGENT_API_BASE_URL=https://api.example.com/v1
SEMANTIC_VERIFIER_AGENT_API_KEY=
SEMANTIC_VERIFIER_AGENT_MODEL=verification-model
CONSISTENCY_REVIEWER_AGENT_MODEL=review-model
```

Supply the key locally. Selecting `hybrid_adjudication` can send the same
claim, citation key, passage IDs and passage text to both endpoints, without
passing the first verdict to the reviewer. Check provider permissions before
starting, resuming or importing a replacement PDF. To avoid model verification
regardless of the environment, pass `--verification-mode deterministic`.
Discovery, PDF downloads and API-backed drafting have separate network behavior.

The run request stores `runtime_config.verification` for full-text runs:
`mode`, `top_k`, `max_retries` and enabled role settings (model, endpoint
fingerprint, temperature, timeout and prompt SHA-256, not credentials).
Restore the original settings and prompt versions before resuming or
reverifying an import. Start a new run to change them. Legacy full-text
runs without this configuration stay deterministic.
See [evidence review](evidence_verification.md).

## Local OCR and Page Rendering

Page viewing uses pypdfium2 and Pillow locally and does not require OCR.
To recognize scans, enable full text and opt into OCR at run creation:

```bash
literature-review start --topic "Memory-Augmented LLM Agents" \
  --corpus data/papers.json --full-text --ocr --ocr-language eng
```

`--ocr` is a flag, not a language argument. `--ocr-language` requires
`--ocr`. Install the optional Tesseract executable on the CLI or Workbench
process's `PATH`. Check `tesseract --version` and `tesseract --list-langs`.
Use `eng` (default, `eng.traineddata`), `chi_sim` (`chi_sim.traineddata`) or
`eng+chi_sim` (both). No model key is needed for recognition.

For `POST /api/runs`, add `"full_text": true, "ocr": true` and optionally
`"ocr_language": "eng"` to the start object. Omit both OCR fields when off.
Python callers use `runtime.build_engine(..., full_text_enabled=True, ocr_language="eng")`.
The language is a `str | None`; `None` disables OCR. Only enabled runs store
`runtime_config["ocr_language"]` in `inputs/research_request.json`.
`runtime.load_resume_ocr_language(artifacts, run_id)` returns the saved
language or `None` for runs without the field, including older runs.

The choice applies to indexing and PDF imports. If indexing needs a missing
engine or language pack, fix the installation and resume from `retry_wait`.
Start a new run to change the OCR settings. See the
[page endpoint and audit fields](evidence_verification.md#workbench-json).

## Model Pricing and Usage

Set `LITERATURE_REVIEW_PRICING_JSON` in the process environment before
starting or resuming an API run. Match each effective model name exactly,
including overrides. For the multi-agent example above, an illustrative
price table is:

```bash
export LITERATURE_REVIEW_PRICING_JSON='{"default-model":{"input":1,"output":4},"writer-model":{"input":2.5,"output":10},"polish-model":{"input":1,"output":2}}'
```

Use finite, nonnegative JSON numbers in USD per million tokens for both
`input` and `output`. Strings and booleans are invalid. The estimate is
`(input_tokens * input + output_tokens * output) / 1000000`. For example,
1,000 input and 500 output tokens for the example Writer cost USD 0.0075.
Only include model IDs and rates, never credentials.

The client accepts nonnegative integer counts in `usage.prompt_tokens`
and `usage.completion_tokens` (or `input_tokens` and `output_tokens`).
Malformed pricing, missing model entries or incomplete usage leave cost
unknown without discarding an otherwise valid response. A missing measure
makes its aggregate `null`, not a sum over just the known calls. An
interrupted API request can also leave cost unknown. Pricing is applied
when usage is recorded; later edits cannot reprice past events.

Inspect `literature-review research-progress RUN_ID` for run totals and
`usage.agents`. Active time excludes human waits. A positive
`--research-max-cost-usd` checks estimated run cost before allowing
another supplemental search. Unknown cost blocks that search when capped.
Without a cap, unknown pricing alone does not block it. Neither the cap nor
`--research-timeout-minutes` terminates ordinary model calls. Use
`AGENT_TIMEOUT_SECONDS` for request timeouts and provider controls for
billing limits. See [supplemental discovery](discovery.md#supplemental-discovery).

## Literature Provider Credentials

arXiv requires no key. Semantic Scholar supports limited anonymous use; add a
key for steadier quota:

```env
SEMANTIC_SCHOLAR_API_KEY=
```

Run `literature-review doctor` after changing configuration. Public runtime
artifacts redact API keys, but a remote model provider receives the prompts and
source material assigned to its agents. Review [SECURITY.md](../SECURITY.md)
before using private corpora.
