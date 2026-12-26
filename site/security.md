# Security model

The Workbench is a single-user local application. GitHub Pages hosts only this
static documentation and never receives workflow state, API keys, paper text,
or local artifacts.

## Deployment boundary

- Workbench accepts only `127.0.0.1` or `localhost`.
- Mutation requests require a per-process token and loopback origin checks.
- The application has no user accounts or multi-user authorization.
- Do not expose it through public port forwarding or a shared reverse proxy.

## Data boundary

SQLite state, source PDFs, extracted passages, prompts, drafts, and audit exports
inherit local filesystem permissions. They are not encrypted by the project.
Remote providers receive only the queries or prompts needed for enabled features.
Research plans can appear in equivalent CLI commands, model prompts and
audit exports. Keep secrets out of plans and inspect saved agent outputs
before sharing an export.

## Full-text verification

PDF acquisition can contact remote hosts. The default `deterministic`
verifier checks extracted text locally, even with API drafting. To keep
verification local when the environment sets a hybrid default, choose
`--full-text --verification-mode deterministic` explicitly.

`hybrid` sends each assessed claim, its citation key, selected chunk IDs and
passage text to the semantic verifier. `hybrid_adjudication` can send that
material to a second endpoint. This applies even with local drafting and
can include newly imported PDFs. Check that you may share those extracts
and review each provider's retention terms before opting in.

The evidence panel renders text, not model HTML. It checks quoted text
against stored passages; that cannot establish that the interpretation
is correct. Treat explanations, source content and exports as untrusted.

## PDF pages and OCR

The [evidence workspace](evidence-workspace.md) renders individual pages
locally with pypdfium2 and Pillow. Its page endpoint identifies the current
document by run and document ID, checks the PDF checksum and accepts an
optional chunk ID belonging to that document. It returns a PNG inside JSON,
not a PDF download or a filesystem path. Page images and screenshots can
still reveal the full contents of a page.

Optional OCR invokes the local `tesseract` executable on `PATH`. Use a
trusted installation and language data. OCR does not upload pages to a
recognition service. A hybrid verifier can still receive selected OCR
text, including after an import. Keep local OCR caches private. Audit
exports omit the working OCR cache, but `--no-pdfs` does **not** remove
extracted text or provenance. Review the archive before sharing.

## Supplemental queries

The local gap check can build queries from the topic, approved keywords and
fixed search terms. It does not copy draft passages or free-form reviewer
instructions into queries. **Auto** permits those searches without a
round-by-round prompt. Use **Manual** to inspect each proposal before it
leaves the machine. Initial discovery still contacts providers in both
modes. Keep confidential terms out of the topic and plan.

Approving queries never approves returned metadata or resolves conflicting
evidence. Treat proposals, queries and provider results in local artifacts
and exports as potentially sensitive. Usage counters and
[estimated prices](configuration.md#model-pricing) are not billing controls.

## Content and plugin risks

PDF parsers process complex files and plugins execute trusted Python code without
sandboxing. Import PDFs from trusted sources and install only reviewed plugins.

## Reporting

Use a private GitHub security advisory when available. Include the affected
command, operating system, Python version, a minimal reproduction, and whether
private data or credentials may be exposed.

Read the maintained
[`SECURITY.md`](https://github.com/DavidZ05/multi-agent-literature-review-system/blob/main/SECURITY.md)
before sharing a Workbench instance or audit export.
