# Offline claim verification benchmark

Run from the repository root:

```sh
python3 -B -m benchmarks.claim_verification
python3 -B -m benchmarks.claim_verification --baseline previous-report.json
python3 -B -m unittest tests.test_verification_benchmark
```

The first command prints a JSON report to stdout. To establish a baseline,
redirect that output to a **new** file. The second command reads a previous
report and prints the current report with `delta_vs_baseline` (current minus
previous, in fractions). A negative false acceptance delta is an improvement.
Never redirect output onto the baseline file: the shell would truncate it.
The comparator requires a regular JSON file of at most 1 MB, the same report
format, dataset hash and metric names, and rates in [0, 1] or null. It does
not execute the baseline, write files or apply pass/fail thresholds.

## Data and procedure

These are 36 **synthetic**, author-labeled English examples, not real study
results or independently human-reviewed annotations. The cases are designed
to expose specific errors, not to estimate performance on published papers.

Each JSONL file has seven cases except `numerical_errors`, which has eight.
The fraction examples test both matching and mismatched observed counts.
`supported` tests direct evidence;
`contradicted` tests incompatible facts including negation and reversed roles;
`partially_supported` tests missing qualifications or unjustified inferences;
`numerical_errors` tests incompatible values, units, signs, bounds and metric
bindings; `paraphrases` tests valid restatements including simple arithmetic.
A numerical mismatch is labeled contradicted when the reported facts cannot
both hold. Missing information alone is partial, not a contradiction.

Each line contains a unique `id`, a `claim`, its primary citation `cited`, the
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
counts and correct attributions. `mistakes` lists one entry per exact primary
status mismatch or attribution failure, with both passages and verdicts.
A correct primary decision can still have a distractor error. The dataset
hash covers category, labels, claims, keys and passages, not generated IDs.
