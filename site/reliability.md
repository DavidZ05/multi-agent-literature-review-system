# Reliability and audit

## Blocking gates

| Gate | What it checks |
| --- | --- |
| Corpus approval | Which discovered papers the user approved for inclusion alongside the seed corpus |
| Citation-key validation | Whether each key belongs to the approved corpus |
| Writer revision loop | Blocking feedback, repeated drafts and revision limits |
| Post-polish verification | Citation order, headings, references and selected factual terms |
| Evidence review | Term coverage, numerical agreement and possible conflicts in the cited passage |

## Durable artifacts

Each run stores versioned drafts, reviewer reports, revision instructions,
evaluation results, events, manifests, and final exports. Agent execution
journals preserve attempts even when an execution is interrupted.

## Full-text evidence verification

PDF verification is opt-in and citation-scoped. Imported PDFs are validated,
parsed, chunked with provenance, and matched against claims associated with that
citation. Human decisions apply to the fingerprints of the blocking verification
results reviewed. Risk acceptance requires every blocker for the claim to be
`full_text_unavailable`.

!!! note "Numerical checks"
    A claim of 92% requires matching evidence. A passage reporting only 12%
    leaves the claim blocked. Reversing 20% and 80% during polishing triggers
    a return to the accepted draft. The rules may flag faithful paraphrases
    and equivalent unit conversions. Check the study population, experimental
    conditions and interpretation against the original pages.

## Recovery after interruption

The Workbench attempts automatic recovery up to three times per eligible job.
Inspect interrupted jobs in the event history before continuing.

- Queued Resume jobs can run after restart. Check the run stage for new
  decisions that need your attention.
- Replaying screening restores the approval wait even with zero candidates.
  With seeds, resume when you are ready to use them. Without seeds, retry
  discovery and approve at least one paper before resuming.
- Interrupted PDF indexing checks the source checksum before rebuilding
  missing evidence. Restore the original PDF if it has changed.
- Background completion preserves the selected run and its in-progress form.
  If a refresh fails, you can keep editing the candidate draft. Decision
  buttons are disabled until the data refreshes successfully.
  Submit your decisions before closing or reloading the browser.

## Duplicate sources

The approved corpus retains the seed key for a matching DOI, arXiv ID or
normalized source URL. The candidate and its decision stay in the audit trail.
Review probable duplicates manually when the records lack common identifiers.

## Export

The audit ZIP can include run state, decisions, model attempts, review reports,
evidence results, and final Markdown. Inspect exports before sharing: depending
on options, they may contain local paths, extracted text, prompts, or source
PDFs. The CLI option `--no-pdfs` excludes PDF files. Extracted passages remain
in the archive.
