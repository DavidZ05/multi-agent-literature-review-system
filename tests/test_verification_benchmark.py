from contextlib import redirect_stdout
from dataclasses import replace
import hashlib
import io
import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from benchmarks.claim_verification import runner
from benchmarks.claim_verification.__main__ import compare, main
from benchmarks.claim_verification.metrics import Observation, score
from benchmarks.claim_verification.runner import FORMAT, load_cases, run_benchmark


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
        self.assertEqual(counts["mistakes"], 6)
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


class FrozenDatasetTests(unittest.TestCase):
    def test_frozen_checksum(self):
        with (runner.DATA / "holdout.jsonl").open("rb") as stream:
            self.assertEqual(hashlib.file_digest(stream, "sha256").hexdigest(), runner.HOLDOUT_SHA256)


class BenchmarkTests(unittest.TestCase):
    def setUp(self):
        # Exercise the real split loader and CLI, including redaction of a known
        # mistake, without parsing or evaluating any frozen example.
        fixture = json.dumps({
            "category": "supported", "id": "fixture-only",
            "claim": "The telescope detected a new comet.",
            "cited": "left", "expected": "supported", "supporting": "left",
            "passages": {"left": "Bread requires flour.", "right": "Water freezes."},
        })
        self.frozen = Mock(spec=Path)
        self.frozen.read_text.return_value = fixture
        root = runner.DATA
        data = self.enterContext(patch.object(runner, "DATA"))
        data.__truediv__.side_effect = lambda name: (
            self.frozen if name == "holdout.jsonl" else root / name
        )
        self.enterContext(patch.object(runner, "HOLDOUT_SHA256", hashlib.sha256(fixture.encode()).hexdigest()))

    def test_original_labels_and_regression_checks(self):
        original = {
            "supported": "archive accuracy blind cache partition runtime sampling",
            "contradicted": "masking correction reranking edges ordering review roles",
            "partially_supported": "languages duration sites interval comparison protocol causality",
            "numerical_errors": "decimal units swapped endpoints sign baseline bound fraction-mismatch",
            "paraphrases": "passive synonym fraction exclusion method trend frequency",
        }
        dev = {case.id: case for case in load_cases("dev")}
        legacy = []
        for category, ids in original.items():
            for case_id in ids.split():
                self.assertEqual(dev[case_id].category, category)
                legacy.append(dev[case_id])

        # Preserve the old checks on exactly the old corpus, not the new challenge cases.
        with patch("benchmarks.claim_verification.runner._load_splits", return_value={"dev": legacy}):
            report = run_benchmark("dev")
        self.assertGreaterEqual(report["counts"]["tp"], 7)
        self.assertGreater(report["counts"]["contradictions_detected"], 0)
        self.assertGreater(report["metrics"]["citation_attribution_accuracy"], 0.5)
        for mistake in report["mistakes"]:
            if mistake["category"] == "supported":
                self.assertEqual(mistake["predicted"], "supported", mistake)
            if mistake["category"] == "numerical_errors":
                self.assertNotEqual(mistake["predicted"], "supported", mistake)

    def test_dev_dataset_integrity(self):
        cases = load_cases("dev")
        self.assertGreaterEqual(len(cases), 84)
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
            with self.subTest(category=case.category):
                self.assertEqual(case.expected, expected[case.category])
                self.assertEqual(len(set(case.passages.values())), 2)
                self.assertEqual(case.supporting == case.cited, case.expected == "supported")
        with self.assertRaises(ValueError):
            replace(cases[0], supporting="unknown")
        with self.assertRaises(ValueError):
            load_cases("other")

    def test_holdout_lock_and_dev_isolation(self):
        with patch("benchmarks.claim_verification.runner.HOLDOUT_SHA256", "0" * 64):
            self.assertTrue(load_cases("dev"))
            self.frozen.read_text.assert_not_called()
            for split in ("all", "holdout"):
                with self.assertRaisesRegex(ValueError, "checksum"):
                    load_cases(split)

    def _cli(self, *args):
        output = io.StringIO()
        with redirect_stdout(output):
            main(list(args))
        return json.loads(output.getvalue())

    def test_default_verifier_cli(self):
        report = self._cli()
        self.assertEqual(report["split"], "all")
        self.assertEqual(set(report["splits"]), {"dev", "holdout"})
        self.assertEqual(load_cases(), load_cases("dev") + load_cases("holdout"))
        self.assertEqual(report["splits"]["holdout"]["counts"]["mistakes"], 1)
        counts = report["counts"]
        self.assertEqual(counts["total"], len(load_cases()))
        self.assertEqual(sum(counts[k] for k in ("tp", "fp", "tn", "fn")), counts["total"])
        for key, value in counts.items():
            if isinstance(value, int):
                self.assertEqual(value, sum(s["counts"][key] for s in report["splits"].values()))
        self.assertEqual(report["metrics"]["recall"], counts["tp"] / (counts["tp"] + counts["fn"]))
        self.assertTrue(report["verifier"].startswith("deterministic"))
        for name, summary in report["splits"].items():
            single = self._cli("--split", name)
            self.assertEqual(single["mistakes"], report["mistakes"] if name == "dev" else [])
            for key in ("format", "split", "dataset_sha256", "counts", "metrics"):
                self.assertEqual(single[key], summary[key])
        serialized = json.dumps(report)
        self.assertFalse(any(case.claim in serialized for case in load_cases("holdout")))
        counts = report["splits"]["dev"]["counts"]
        mistakes = report["mistakes"]
        self.assertEqual(len(mistakes), counts["mistakes"])
        dev_ids = {case.id for case in load_cases("dev")}
        self.assertTrue(all(m["id"] in dev_ids for m in mistakes))
        self.assertEqual(len(mistakes), len({m["id"] for m in mistakes}))
        self.assertEqual(
            counts["correct_attributions"],
            counts["total"] - sum(not m["attribution_correct"] for m in mistakes),
        )
        for mistake in mistakes:
            self.assertTrue(mistake["evidence_in_scope"], mistake)
            self.assertTrue(
                mistake["expected"] != mistake["predicted"] or not mistake["attribution_correct"]
            )
        false_acceptances = [
            m for m in mistakes if m["expected"] != "supported" and m["predicted"] == "supported"
        ]
        self.assertEqual(len(false_acceptances), counts["fp"])

    def test_split_baseline_comparison(self):
        report = run_benchmark("all")
        path = Mock(spec=Path)
        path.is_file.return_value = True
        path.stat.return_value.st_size = 1000
        path.read_text.return_value = json.dumps(report)
        with patch("benchmarks.claim_verification.__main__.Path", return_value=path), \
                patch("benchmarks.claim_verification.__main__.run_benchmark", return_value=report):
            compared = self._cli("--split", "all", "--baseline", "previous.json")
        for summary in (compared, *compared["splits"].values()):
            self.assertEqual(summary["delta_vs_baseline"], {
                key: None if value is None else 0 for key, value in summary["metrics"].items()
            })
        with self.assertRaises(ValueError):
            compare(report["splits"]["dev"], path)
        for bad in ({"split": "dev"}, {"dataset_sha256": "f" * 64}, {"metrics": {}}):
            baseline = json.loads(json.dumps(report))
            baseline["splits"]["holdout"].update(bad)
            path.read_text.return_value = json.dumps(baseline)
            with self.assertRaises(ValueError):
                compare(report, path)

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
