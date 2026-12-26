# Configuration

The deterministic backend is the default and requires no model credentials.

```env
AGENT_BACKEND=deterministic
AGENT_API_MODE=single
```

## OpenAI-compatible API

Create a local environment file:

```bash
cp -n .env.example .env
```

In `.env`, set `AGENT_BACKEND=api` and fill in `AGENT_API_BASE_URL`,
`AGENT_API_KEY` and `AGENT_MODEL`. Load the file in the shell used to launch
the CLI or Workbench.

```bash
set -a
source .env
set +a
literature-review doctor
```

Single-provider mode shares one endpoint and model configuration across eligible
generative agents. Multi-provider mode permits per-agent overrides while
preserving the same artifacts and protected verification roles.

!!! danger "Keep credentials local"
    `.env` is ignored by Git. Never put real credentials in Markdown, source
    files, screenshots, Issues, or audit bundles.

## Claim verification

Full-text verification has its own settings, independent of the Writer backend.
These are the defaults:

```env
CLAIM_VERIFICATION_MODE=deterministic
EVIDENCE_TOP_K=3
SEMANTIC_VERIFICATION_MAX_RETRIES=2
```

Choose `deterministic`, `hybrid` or `hybrid_adjudication`.
`start --full-text --verification-mode hybrid` or an explicit Workbench
`verification_mode` overrides the environment for that run. Omitting the
mode uses the environment for full text. The environment does not turn on
PDF acquisition. `EVIDENCE_TOP_K` selects 1–5 reranked passages per citation;
`SEMANTIC_VERIFICATION_MAX_RETRIES` allows 0–5 retries after the first
request for a retryable model error.

Both hybrid modes require an API base URL, key and model. Use shared
`AGENT_` settings or configure `SEMANTIC_VERIFIER_AGENT_API_BASE_URL`,
`SEMANTIC_VERIFIER_AGENT_API_KEY` and `SEMANTIC_VERIFIER_AGENT_MODEL`.
For independent adjudication, set the corresponding `CONSISTENCY_REVIEWER_AGENT_`
overrides to choose a different endpoint or model. Changing the host, port
or scheme requires a key for that role. Never put credentials
in a start request. See [what the verifier sends](security.md#full-text-verification)
and [how to review its results](claim-verification.md).

## Local OCR

OCR is a per-run choice, independent of the verification mode. Viewing a
PDF page needs only the local pypdfium2 and Pillow renderer. For recognition,
make the optional Tesseract binary available as `tesseract` on the launching
process's `PATH`. Confirm the engine with `tesseract --version` and the
installed language data with `tesseract --list-langs`.

| CLI start options | Fields to add to the Workbench start request | Required traineddata |
| --- | --- | --- |
| `--full-text` | `"full_text": true` | None |
| `--full-text --ocr` | `"full_text": true, "ocr": true` | `eng.traineddata` |
| `--full-text --ocr --ocr-language chi_sim` | `"full_text": true, "ocr": true, "ocr_language": "chi_sim"` | `chi_sim.traineddata` |
| `--full-text --ocr --ocr-language eng+chi_sim` | `"full_text": true, "ocr": true, "ocr_language": "eng+chi_sim"` | Both |

The default language is `eng` only when OCR is enabled. Omit both OCR
fields when disabled. A language by itself does not enable OCR. Resume
and PDF replacement follow the saved choice. To switch languages, start
a new run. See [page review](evidence-workspace.md) and
[OCR recovery](reliability.md#local-ocr-recovery).

## Model pricing

To estimate model costs, set `LITERATURE_REVIEW_PRICING_JSON` before
launching the CLI or Workbench. Replace the example model name and rates
with your own. Prices are **USD per million tokens**, not per request.

```bash
export LITERATURE_REVIEW_PRICING_JSON='{"example-model":{"input":2.5,"output":10}}'
```

Use the exact configured model name for each model, including per-agent
overrides. Both rates must be finite, nonnegative JSON numbers. With the
illustrative rates above, 100 input and 25 output tokens cost an estimated
USD 0.0005. No prices are fetched automatically.

Read **Research progress** or run `literature-review research-progress RUN_ID`.
Missing prices can leave token counts visible but cost unknown (`null`).
Missing API usage also makes total cost unknown. With
`--research-max-cost-usd` set, that prevents another supplemental round.
This cap does not stop ordinary model calls. Set an account-level limit
with your provider if you need a billing safeguard.

See [search limits](supplemental-discovery.md#set-limits) for the separate
active-time threshold. It does not replace a model request timeout.

## Literature providers

arXiv requires no API key and is conservatively throttled. Semantic Scholar can
run without a key at a lower quota; set `SEMANTIC_SCHOLAR_API_KEY` locally when
you have one. Provider responses are cached and partial failures remain visible
in discovery events.

For the complete variable reference, see
[`docs/configuration.md`](https://github.com/DavidZ05/multi-agent-literature-review-system/blob/main/docs/configuration.md).
