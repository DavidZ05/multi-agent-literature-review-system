# Offline claim verification benchmark

During development, run from the repository root:

```sh
python3 -B -m benchmarks.claim_verification --split dev
python3 -B -m unittest tests.test_verification_benchmark
```

Routine test discovery checks the frozen file's SHA-256 only. The CLI,
aggregation, redaction and baseline tests use a synthetic stand-in for the
holdout. They never parse or score the real holdout.

After locking the rules, explicitly evaluate the frozen split or both splits:

```sh
python3 -B -m benchmarks.claim_verification --split holdout
python3 -B -m benchmarks.claim_verification --split all
```

Omitting `--split` defaults to `all`, including when using `--baseline`.
Reports go to stdout; no cases are sampled.

To establish a baseline, redirect a report to a **new** file. Run the same
split on the same data with `--baseline previous-report.json` to get
`delta_vs_baseline` (current minus previous, in fractions). For example:

```sh
python3 -B -m benchmarks.claim_verification --split dev > dev-before.json
# After changing the verifier:
python3 -B -m benchmarks.claim_verification --split dev --baseline dev-before.json
```

A negative false acceptance delta is an improvement.
Never redirect output onto the baseline file: the shell would truncate it.
The comparator requires a regular JSON file of at most 1 MB, the same report
format, split, dataset hash and metric names, and rates in [0, 1] or null.
The old 36-case reports are not comparable with the expanded corpus.
The comparator does not execute the baseline, write files or apply pass/fail
thresholds. For an all-split baseline it validates and compares each nested
summary as well as the aggregate.

## Data and procedure

These are 120 **synthetic**, author-labeled English examples, not real study
results or independently human-reviewed annotations. The cases are designed
to expose specific errors, not to estimate performance on published papers.

| Split | Cases | Source |
| --- | ---: | --- |
| dev | 84 | Original 36 in five category files, unchanged, plus 48 in `dev.jsonl` |
| holdout | 36 | Separately authored, frozen `holdout.jsonl` |

Both splits exercise all five categories. The additional cases vary the
setting and wording, including changes of voice, synonyms, negation, adjacent
sentences, dataset and population scope, numeric comparisons and plausible
but misattributed statements. Labels were fixed before evaluating these
additions. The holdout is not a random partition of development examples.
Its SHA-256 is pinned in the runner (UTF-8 with LF line endings). Do not
inspect its examples during rule development, share them with rule authors,
or revise labels in response to scores. The file is local, not access
controlled; once used for tuning it is no longer an independent test.

`supported` tests direct evidence;
`contradicted` tests incompatible facts including negation and reversed roles;
`partially_supported` tests missing qualifications or unjustified inferences;
`numerical_errors` tests incompatible values, units, signs, bounds and metric
bindings; `paraphrases` tests valid restatements including simple arithmetic.
A numerical mismatch is labeled contradicted when the reported facts cannot
both hold. Missing information alone is partial, not a contradiction.

The original files specify category by filename; the new files include
`category` on each line. Each line contains a unique `id`, a `claim`, its primary citation `cited`, the
primary gold verdict `expected`, the sole fully `supporting` key and two
`passages` keyed by source. Keys are local to a case. On negative examples the
other paper really does support the claim: borrowing its passage is an error.

The runner constructs one in-memory parsed document and chunk per passage.
It calls the default `ClaimVerifier().verify` separately for each citation,
with both documents and both chunks available each time. The verifier gets
only a factual atomic claim, a single citation key and the source material,
not labels or category. This isolates verification from extraction, PDF
parsing, multi-claim consistency, search and model calls. No database,
credentials or network access are required.

## Reading the report

For `all`, top-level counts and metrics pool the observations, not the
two splits' rates. `splits.dev` and `splits.holdout` give the corresponding
standalone counts, rates and fingerprints. Each split uses a fresh verifier.

The primary citation alone contributes to the support confusion matrix.
Only `supported` is positive, both for gold and predictions. All other
verdicts, including partial and uncertain, count as rejection.

- Precision = TP / (TP + FP); recall = TP / (TP + FN).
- F1 = 2 TP / (2 TP + FP + FN).
- False acceptance rate = FP / (FP + TN), over all gold negatives.
- Contradiction detection = exact `contradicted` predictions / gold
  contradictions, including numerical errors. A partial verdict on a wrong
  number avoids false acceptance but misses the contradiction.
- Citation attribution accuracy = cases where exactly the gold supporting
  source is accepted / all cases. Acceptance requires a returned chunk from
  that source; any out-of-scope evidence on either probe fails attribution.
  Accepting both papers or neither earns no credit.

Zero denominators produce JSON null, including deltas with an undefined side.
`counts` includes the confusion matrix, status distributions, contradiction
counts, correct attributions and the number of cases with an exact primary
status mismatch or attribution failure (`counts.mistakes`). A correct primary
decision can still have a distractor error. The top-level `mistakes` list
contains **only dev details** with both passages and verdicts. It is empty
for holdout regardless of performance. The dataset hash covers split membership,
case order, IDs, categories, labels, claims, keys and passages, not generated
document or chunk IDs.
