from contextlib import redirect_stdout
from dataclasses import replace
import io
import json
from pathlib import Path
import unittest
from unittest.mock import Mock

from benchmarks.claim_verification.__main__ import compare, main
from benchmarks.claim_verification.metrics import Observation, score
from benchmarks.claim_verification.runner import FORMAT, load_cases


class VerificationMetricsTests(unittest.TestCase):
    def test_mixed_verdicts_with_independent_attribution(self):
        result = score([
            Observation("supported", "supported", False),
            Observation("supported", "supported", True),
            Observation("supported", "not_found", False),
            Observation("supported", "uncertain", False),
            Observation("contradicted", "supported", False),
            Observation("contradicted", "contradicted", True),
            Observation("contradicted", "partially_supported", False),
            Observation("partially_supported", "contradicted", True),
            Observation("partially_supported", "partially_supported", True),
        ])
        counts = result["counts"]
        self.assertEqual([counts[k] for k in ("tp", "fp", "fn", "tn")], [2, 1, 2, 4])
        self.assertEqual(counts["total"], 9)
        self.assertEqual(counts["contradictions_detected"], 1)
        self.assertEqual(counts["predicted"]["contradicted"], 2)
        self.assertEqual(result["metrics"], {
            "precision": 2 / 3,
            "recall": 1 / 2,
            "f1": 4 / 7,
            "false_acceptance_rate": 1 / 5,
            "contradiction_detection": 1 / 3,
            "citation_attribution_accuracy": 4 / 9,
        })

    def test_undefined_rates_are_not_successes(self):
        self.assertTrue(all(value is None for value in score([])["metrics"].values()))
        metrics = score([Observation("supported", "uncertain", False)])["metrics"]
        self.assertIsNone(metrics["precision"])
        self.assertIsNone(metrics["false_acceptance_rate"])
        self.assertIsNone(metrics["contradiction_detection"])
        self.assertEqual(metrics["recall"], 0)
        self.assertEqual(metrics["f1"], 0)
        self.assertEqual(metrics["citation_attribution_accuracy"], 0)


class BenchmarkTests(unittest.TestCase):
    def test_dataset_integrity(self):
        cases = load_cases()
        self.assertGreaterEqual(len(cases), 30)
        self.assertEqual(len({case.id for case in cases}), len(cases))
        self.assertEqual(len({case.claim for case in cases}), len(cases))
        expected = {
            "supported": "supported",
            "contradicted": "contradicted",
            "partially_supported": "partially_supported",
            "numerical_errors": "contradicted",
            "paraphrases": "supported",
        }
        self.assertEqual({case.category for case in cases}, set(expected))
        for case in cases:
            with self.subTest(case=case.id):
                self.assertEqual(case.expected, expected[case.category])
                self.assertEqual(len(set(case.passages.values())), 2)
                self.assertEqual(case.supporting == case.cited, case.expected == "supported")
        with self.assertRaises(ValueError):
            replace(cases[0], supporting="unknown")

    def test_default_verifier_cli(self):
        output = io.StringIO()
        with redirect_stdout(output):
            main([])
        report = json.loads(output.getvalue())
        counts = report["counts"]
        self.assertEqual(counts["total"], len(load_cases()))
        self.assertEqual(sum(counts[k] for k in ("tp", "fp", "tn", "fn")), counts["total"])
        self.assertGreaterEqual(counts["tp"], 7)
        self.assertGreater(counts["contradictions_detected"], 0)
        self.assertGreater(report["metrics"]["citation_attribution_accuracy"], 0.5)
        self.assertTrue(report["verifier"].startswith("deterministic"))
        mistakes = report["mistakes"]
        self.assertEqual(len(mistakes), len({m["id"] for m in mistakes}))
        self.assertEqual(
            counts["correct_attributions"],
            counts["total"] - sum(not m["attribution_correct"] for m in mistakes),
        )
        for mistake in mistakes:
            self.assertTrue(mistake["evidence_in_scope"], mistake)
            if mistake["category"] == "supported":
                self.assertEqual(mistake["predicted"], "supported", mistake)
            self.assertTrue(
                mistake["expected"] != mistake["predicted"] or not mistake["attribution_correct"]
            )
        false_acceptances = [
            m for m in mistakes if m["expected"] != "supported" and m["predicted"] == "supported"
        ]
        self.assertEqual(len(false_acceptances), counts["fp"])
        self.assertFalse([m for m in false_acceptances if m["category"] == "numerical_errors"])

    def test_baseline_is_read_only_and_must_match(self):
        report = {
            "format": FORMAT,
            "dataset_sha256": "a" * 64,
            "metrics": {"precision": 0.75, "false_acceptance_rate": 0.125},
        }
        path = Mock(spec=Path)
        path.is_file.return_value = True
        path.stat.return_value.st_size = 500
        baseline = dict(report, metrics={"precision": 0.5, "false_acceptance_rate": 0.25})
        path.read_text.return_value = json.dumps(baseline)
        self.assertEqual(compare(report, path), {"precision": 0.25, "false_acceptance_rate": -0.125})
        path.read_text.return_value = json.dumps(dict(
            baseline, metrics={"precision": None, "false_acceptance_rate": 0.25},
        ))
        self.assertIsNone(compare(report, path)["precision"])
        path.write_text.assert_not_called()
        invalid = [
            [],
            dict(baseline, format="other"),
            dict(baseline, dataset_sha256="b" * 64),
            dict(baseline, metrics={}),
        ]
        for value in (True, "0.5", float("nan"), -1, 1.5):
            invalid.append(dict(baseline, metrics=dict(baseline["metrics"], precision=value)))
        for bad in invalid:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                path.read_text.return_value = json.dumps(bad)
                compare(report, path)
        path.stat.return_value.st_size = 1_000_001
        path.read_text.reset_mock()
        with self.assertRaises(ValueError):
            compare(report, path)
        path.read_text.assert_not_called()
