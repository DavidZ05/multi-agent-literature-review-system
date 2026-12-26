# Evidence workspace

Use the Workbench to compare a claim with the cited passage and the original
PDF page side by side. For example, if a passage says “92%”, check the table
heading on the page: the value might describe recall rather than accuracy.

![Claim evidence review with the source passage and PDF page side by side](assets/images/evidence-workspace.png)

## Open a cited page

1. Start a [full-text run](getting-started.md#check-the-cited-passages).
   You do not need OCR to view a page.
2. Open **Claim evidence review** and select a claim. Check its original
   sentence, citation key and verdict. Choose **View in PDF** on a passage
   or switch between citations and passages with **Source passage**.
3. Check the PDF page number, source and quality. Use the page controls
   to read adjacent pages, zoom in on a table or select **Fit to width**.
   **Text only** hides the viewer without changing the evidence.
4. At `awaiting_evidence_review`, [resolve the blockers](claim-verification.md#resolve-a-blocked-claim),
   save your decisions and select **Resume**. Viewing a page is not approval.

The viewer highlights the selected passage only when its offsets and the
page's word positions agree. A rotated page, an ambiguous layout or a passage
from an older index can leave the image unmarked. Compare the page manually:
an empty overlay does not mean the passage is absent. A highlight locates
text, not necessarily the exact words supporting a claim.

## Read the evidence grade

The grade describes the source available for a citation. **It is not a
verdict.** A grade A passage can contradict the claim, and a high OCR
confidence does not establish support.

| Grade | Source | What to check |
| --- | --- | --- |
| A | Native PDF text with a page number and character offsets | Compare the wording and context. Visual matching is separate and may fail. |
| B | Accepted OCR text | Verify digits, signs and units against the scan. |
| C | Abstract on record, no usable passage | Obtain the full text before relying on the finding. |
| D | Metadata only | Check the citation and locate the paper. |
| E | No document record for the citation | Check for a missing or incorrect citation. |

Grades C, D and E do not substitute for full-text evidence. An older
assessment without a grade may show **Not graded**. Page quality describes
text extraction, not the reliability of a study.

## Enable local OCR

For scans, install the optional **Tesseract** executable on the `PATH` of
the CLI or Workbench process. Check it in the same shell used to launch
the application:

```bash
tesseract --version
tesseract --list-langs
```

Choose **Download PDFs and verify claims against full text**, then **Use OCR
for scanned pages** and **OCR language**. For mixed English and Simplified
Chinese pages, the equivalent CLI command is:

```bash
literature-review start --topic "Memory-Augmented LLM Agents" \
  --corpus data/papers.json --full-text --verification-mode deterministic \
  --ocr --ocr-language eng+chi_sim
```

`--ocr` requires `--full-text`. Omit both OCR switches to leave OCR off.
With OCR enabled, `--ocr-language` accepts `eng` (default, `eng.traineddata`),
`chi_sim` (`chi_sim.traineddata`) or `eng+chi_sim` (both language files).

The parser tries native text first. It requests OCR only for pages with
missing, sparse or corrupt text. Rejected OCR does not become evidence.
Short readable native text is kept when recognition is rejected. A low
confidence digit can disqualify a scan even when its average is high.
Chinese OCR is for text extraction; the local claim rules focus on English.
Page rendering uses **pypdfium2** and **Pillow** locally; Tesseract runs
locally too. PDF downloads and [hybrid verification](security.md#full-text-verification)
can still contact remote services.

## When a page is missing

- **No image:** Try **Retry page** or continue in **Text only**. Inspect
  `literature-review documents RUN_ID`. If the PDF is missing or unreadable,
  [import a permitted copy](claim-verification.md#resolve-a-blocked-claim)
  and review the refreshed results.
- **Image but no usable text:** Inspect the scan directly. A clearer,
  searchable copy may help. Start a new run to enable OCR or change language.
- **Indexing in `retry_wait`:** Check `literature-review events RUN_ID`.
  If Tesseract or language data is missing, restore it in the backend's
  environment and [resume the same run](reliability.md#local-ocr-recovery).
  Older runs without OCR settings keep native extraction.
