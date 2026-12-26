"""In-memory retrieval and rule probes. No corpus, provider or workflow store."""

from types import SimpleNamespace
import unittest

from src.literature_review.verification.deterministic import assess_passages
from src.literature_review.verification.models import VerificationStatus as Status
from src.literature_review.verification.retrieval import CitationScopedRetriever


def verdict(claim, *passages):
    chunks = [SimpleNamespace(chunk_id=str(i), citation_key="source", section=None,
                              page_start=i, text=text)
              for i, text in enumerate(passages, 1)]
    hits = CitationScopedRetriever().retrieve(claim, "source", chunks)
    return assess_passages(claim, hits, 0.58, 0.30)[0].status if hits else Status.NOT_FOUND


class VerificationRecallTests(unittest.TestCase):
    def test_leading_decimal_is_not_sentence_punctuation(self):
        small = ".5% of samples were contaminated."
        large = "5% of samples were contaminated."
        self.assertEqual(verdict(small, "0.5% of samples were contaminated."), Status.SUPPORTED)
        self.assertEqual(verdict(large, small), Status.CONTRADICTED)
        self.assertEqual(verdict(small, large), Status.CONTRADICTED)

    def test_compound_data_units_preserve_byte_case(self):
        for unit in ("MB/s", "GB per second", "KiB/s", "B/s", "MBps", "TB/s"):
            with self.subTest(unit=unit):
                byte_rate = f"The link transmitted 10 {unit}."
                bit_rate = byte_rate.replace("B", "b")
                self.assertEqual(verdict(byte_rate, byte_rate), Status.SUPPORTED)
                self.assertNotEqual(verdict(byte_rate, bit_rate), Status.SUPPORTED)
                self.assertNotEqual(verdict(bit_rate, byte_rate), Status.SUPPORTED)

    def test_converted_conflict_is_independent_of_chunk_boundaries(self):
        claim = "Duration was 1 week."
        positive = "Duration was 7 days."
        negative = "Duration was 8 days."
        self.assertEqual(verdict(claim, negative), Status.CONTRADICTED)
        self.assertEqual(verdict(claim, positive, negative), Status.UNCERTAIN)
        self.assertEqual(verdict("It lasted 1 week.", "It lasted 7 days.", "It ran for 8 days."),
                         Status.UNCERTAIN)
        self.assertEqual(verdict(claim, positive + " " + negative), Status.UNCERTAIN)
        self.assertEqual(verdict(claim, positive, "Results follow. " + negative), Status.UNCERTAIN)
        self.assertEqual(verdict(claim, positive, "Duration was 168 hours."), Status.SUPPORTED)
        self.assertEqual(verdict(claim, positive, "Duration was 8 days in winter."), Status.SUPPORTED)

    def test_factor_conflicts_require_the_same_metric(self):
        claim = "The response rate doubled."
        positive = "The response rate rose from 20% to 40%."
        for negative in (
            "The response rate fell from 20% to 10%.",
            "The response rate halved.",
            "The response rate tripled.",
            "The response rate increased by 50%.",
        ):
            with self.subTest(negative=negative):
                self.assertEqual(verdict(claim, negative), Status.CONTRADICTED)
                self.assertEqual(verdict(claim, positive, negative), Status.UNCERTAIN)
                self.assertEqual(verdict(claim, positive + " " + negative), Status.UNCERTAIN)
        self.assertEqual(verdict(claim, positive, "The error rate halved."), Status.SUPPORTED)
        self.assertEqual(verdict("The response rate halved.", positive), Status.CONTRADICTED)
        self.assertEqual(verdict("The response rate tripled.",
                                 "The response rate rose from 20% to 60%."), Status.SUPPORTED)

    def test_exact_quantities_require_matching_population_and_predicate(self):
        for claim, evidence in [
            ("Half the files were selected.", "Of 80 files, reviewers selected 40."),
            ("A quarter of files were selected.", "15 out of 60 files were selected."),
            ("Two thirds of files were selected.", "2/3 of files were selected."),
            ("50% of files were selected.", "Reviewers selected 20 of 40 files."),
            ("We recorded 3 failures per 100 runs.", "We recorded 15 failures across 500 runs."),
            ("Latency fell by 25%.", "Latency declined from 80 ms to 60 ms."),
            ("Accuracy rose by 5 percentage points.", "Accuracy rose from 50% to 55%."),
            ("The response rate doubled.", "The response rate rose from 20% to 40%."),
            ("Every session lasted 90 seconds.", "Each session ran for a minute and a half."),
            ("The trial lasted 2 days.", "The trial lasted 48 hours."),
        ]:
            with self.subTest(evidence=evidence):
                self.assertEqual(verdict(claim, evidence), Status.SUPPORTED)
        self.assertEqual(verdict("Half the files were selected.", "Of 80 files, reviewers selected 39."),
                         Status.CONTRADICTED)

    def test_inexact_or_unbound_measurements(self):
        for claim, evidence in [
            ("Half the files were selected.", "Less than half the files were selected."),
            ("Half the files were selected.", "Of 80 files, reviewers may have selected 40."),
            ("Half the files were selected.", "Of 80 files, reviewers did not select 40."),
            ("Half the files were selected.", "Of 80 files, reviewers rejected 40."),
            ("Half the files were selected.", "0 of 0 files were selected."),
            ("10 of 20 files were selected.", "Half of files were selected."),
            ("10 of 20 files were selected.", "20 of 40 files were selected."),
            ("Reviewers selected 20 of 40 files.", "Administrators selected 20 of 40 files."),
            ("Reviewers selected 20 of 40 files.", "20 of 40 files were selected."),
            ("We recorded 3 failures per 100 runs.", "We recorded 3 failures per 500 runs."),
            ("We recorded 3 failures per 100 runs.", "We recorded 15 failures across 500 trials."),
            ("Accuracy rose by 5%.", "Accuracy rose from 50% to 55%."),
            ("Latency fell by 25%.", "Latency declined from 80 s to 60 ms."),
            ("The response rate doubled.", "The response rate rose from 0% to 0%."),
        ]:
            with self.subTest(evidence=evidence):
                self.assertNotEqual(verdict(claim, evidence), Status.SUPPORTED)

    def test_voice_preserves_negation_and_assertion_scope(self):
        self.assertEqual(verdict("Reviewers did not approve applications.",
                                 "Applications weren't approved by reviewers."), Status.SUPPORTED)
        for claim, evidence in [
            ("Reviewers approved applications.", "Applications were not approved by reviewers."),
            ("Reviewers approved applications.", "Other reviewers approved applications."),
            ("The encoder uses attention.", "A competing encoder uses attention."),
            ("Training improved accuracy.", "We hypothesized that training improved accuracy."),
            ("Training improved accuracy.", "Training hardly improved accuracy."),
        ]:
            with self.subTest(evidence=evidence):
                self.assertNotEqual(verdict(claim, evidence), Status.SUPPORTED)

    def test_ordered_paraphrases(self):
        for claim, evidence in [
            ("Analysts evaluated samples.", "Samples were assessed by analysts."),
            ("The encoder uses attention.", "The encoder employed attention."),
            ("Pooling reduced the error rate.", "Pooling resulted in a reduction in the error rate."),
            ("The model improved recall.", "We found that the model enhanced recall."),
            ("Throughput increased by 8%.", "Throughput rose by 8 percent."),
            ("Filtering reduced latency by 150 ms.", "Latency was lowered by filtering by 0.15 seconds."),
            ("On Corpus X, pruning reduced error by 2%.", "Pruning decreased error by 2% on Corpus X."),
            ("Under heavy load, caching improves throughput.", "Caching enhanced throughput under heavy load."),
            ("The trial lasted 2 weeks.", "The trial lasted 14 days."),
            ("The batch occupied 1.5 GB.", "The batch occupied 1500 MB."),
            ("The delay was 0.5 seconds.", "The delay was 500 ms."),
        ]:
            with self.subTest(evidence=evidence):
                self.assertEqual(verdict(claim, evidence), Status.SUPPORTED)

    def test_lexical_similarity_cannot_supply_arguments_or_conditions(self):
        for claim, evidence in [
            ("Analysts evaluated samples.", "Samples assessed analysts."),
            ("Mentors supervised trainees.", "Mentors were supervised by trainees."),
            ("Model A uses dropout.", "Model B used dropout."),
            ("The encoder uses attention.", "The encoder uses pooling while the decoder uses attention."),
            ("The encoder uses attention.", "The encoder may use attention."),
            ("The encoder uses attention.", "The encoder uses attention or pooling."),
            ("Caching reduced latency.", "The caching baseline method reduced latency."),
            ("Caching reduced latency.", "The caching method improved throughput and indexing reduced latency."),
            ("Caching reduced latency.", "The trial found no evidence that caching reduced latency."),
            ("The encoder uses attention.", "The encoder used attention when data were scarce."),
            ("The encoder uses attention.", "The encoder failed to use attention."),
            ("The encoder uses attention on split A.", "The encoder uses attention on split B."),
            ("Caching improved throughput.", "Caching improved throughput under low load."),
            ("Filtering caused better recall.", "Filtering was associated with better recall."),
            ("The trial lasted 2 weeks.", "The trial lasted at most 14 days."),
            ("The batch occupied 1 GB.", "The batch occupied 1024 MB."),
            ("The batch occupied 1 GB.", "The batch occupied 1000 Mb."),
            ("The batch occupied 1 GB.", "The batch occupied 1 GiB."),
            ("The delay was 500 ms.", "The delay was 0.5001 seconds."),
            ("The delay was 500 ms.", "The delay was 0.5 seconds per request."),
            ("Precision rose by 3%.", "Precision increased to 3%."),
            ("Precision rose by 3%.", "Precision increased by 3 percentage points."),
        ]:
            with self.subTest(evidence=evidence):
                self.assertNotEqual(verdict(claim, evidence), Status.SUPPORTED)

    def test_only_explicit_adjacent_links_within_one_passage(self):
        claim = "Model A achieved 75% accuracy on corpus Z."
        setup = "We evaluated Model A on corpus Z."
        outcome = "It attained 75% accuracy."
        self.assertEqual(verdict(claim, setup + " " + outcome), Status.SUPPORTED)
        self.assertEqual(verdict(claim, "Model A was tested on corpus Z. This model achieved 75% accuracy."),
                         Status.SUPPORTED)
        for passages in [
            (setup, outcome),
            (setup + "\n\n" + outcome,),
            (setup + " A separate experiment followed. " + outcome,),
            (setup + " Model B achieved 75% accuracy.",),
            ("We tested Model A and Model B on corpus Z. " + outcome,),
            ("We evaluated Model A on corpus Y. " + outcome,),
            (setup + " It did not achieve 75% accuracy.",),
            (setup + " It attained 75% precision.",),
        ]:
            with self.subTest(passages=passages):
                self.assertNotEqual(verdict(claim, *passages), Status.SUPPORTED)

    def test_delta_is_not_an_arbitrary_neighboring_number(self):
        claim = "Pruning reduced latency by 12%."
        first = "Pruning reduced latency. "
        self.assertEqual(verdict(claim, first + "This reduction was 12%."), Status.SUPPORTED)
        for second in ["This increase was 12%.", "Error was 12%.", "This reduction was 12 ms.",
                       "This reduction was 12%. Pruning reduced latency by 9%."]:
            with self.subTest(second=second):
                self.assertNotEqual(verdict(claim, first + second), Status.SUPPORTED)

    def test_conflict_survives_normalization(self):
        claim = "The delay was 0.5 seconds."
        positive = "The delay was 500 ms."
        negative = "The delay was 600 ms."
        self.assertEqual(verdict(claim, positive, negative), Status.UNCERTAIN)
        self.assertEqual(verdict(claim, positive + " " + negative), Status.UNCERTAIN)
        self.assertEqual(verdict(claim, positive + " " + claim), Status.SUPPORTED)
        self.assertEqual(verdict("Count was 7.", "Count was 7. Count was eight."), Status.UNCERTAIN)
        self.assertEqual(verdict("Pooling improved recall.", "Pooling enhanced recall.",
                                 "Pooling did not improve recall."), Status.UNCERTAIN)
