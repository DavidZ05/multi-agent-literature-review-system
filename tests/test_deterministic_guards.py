import unittest
from types import SimpleNamespace

from src.literature_review.verification.deterministic import assess_passage, assess_passages
from src.literature_review.verification.models import VerificationStatus as Status
from src.literature_review.verification.retrieval import RetrievalHit


class DeterministicGuardTests(unittest.TestCase):
    def test_cause_inflections_preserve_roles(self):
        active = "Flooding causes erosion."
        passive = "Erosion is caused by flooding."
        self.check(active, passive, Status.SUPPORTED, 2 / 3)
        self.check(active, "Flooding is caused by erosion.", Status.CONTRADICTED, 2 / 3)
        self.check(passive, "Erosion causes flooding.", Status.CONTRADICTED, 2 / 3)

    def test_half_requires_matching_outcome_and_total(self):
        claim = "Half of the submissions were rejected."
        for template in [
            "Of 80 submissions, the committee rejected {}.",
            "Of the 80 submissions, {} were rejected.",
            "The committee rejected {} of the 80 submissions.",
            "{} of 80 submissions were rejected.",
            "{} out of the 80 submissions were rejected.",
        ]:
            self.check(claim, template.format(40), Status.SUPPORTED, 2 / 3)
            self.check(claim, template.format(20), Status.CONTRADICTED, 2 / 3)
        self.check(claim, claim, Status.SUPPORTED)
        self.check(claim, "40 submissions were rejected.", Status.PARTIALLY_SUPPORTED)
        self.check(claim, "Of 80 submissions, 40 were reviewed and 20 rejected.",
                   Status.PARTIALLY_SUPPORTED)

    def test_negation_belongs_to_the_local_predicate(self):
        evidence = "The model used dropout but did not use batch normalization."
        self.check("The model did not use dropout.", evidence, Status.CONTRADICTED)
        self.check("The model did not use batch normalization.", evidence, Status.SUPPORTED)
        self.check("The model used dropout.", evidence, Status.SUPPORTED)
        self.check("The model does not support multilingual input.",
                   "The model supports multilingual input and does not support speech.",
                   Status.CONTRADICTED)

    def test_conflict_veto_below_support_coverage(self):
        for claim, contrary in (("Latency was 100 ms.", "Latency was 200 ms."),
                                ("Accuracy increased.", "Accuracy decreased.")):
            with self.subTest(claim=claim):
                hits = tuple(RetrievalHit(SimpleNamespace(chunk_id=str(i), text=text), 1.0, score, ())
                             for i, (text, score) in enumerate([(claim, 1.0), (contrary, 0.5)]))
                result, audit = assess_passages(claim, hits, 0.58, 0.30)
                self.assertEqual(audit[1]["status"], "contradicted")
                self.assertEqual(result.status, Status.UNCERTAIN)

    def check(self, claim, evidence, expected, coverage=1.0):
        with self.subTest(claim=claim, evidence=evidence):
            result = assess_passage(claim, evidence, coverage, 0.58, 0.30)
            self.assertEqual(result.status, expected, result.reason)

    def test_event_order_follows_events_not_connective_alone(self):
        claim = "Calibration ran before acquisition."
        self.check(claim, "Calibration ran after acquisition.", Status.CONTRADICTED, 0.75)
        self.check(claim, "Acquisition ran before calibration.", Status.CONTRADICTED)
        self.check(claim, "Acquisition ran after calibration.", Status.SUPPORTED, 0.75)
        self.check(claim, "Before acquisition, calibration ran.", Status.SUPPORTED)
        self.check(claim, "Calibration was followed by acquisition.", Status.SUPPORTED, 0.65)
        self.check(claim, "Calibration was preceded by acquisition.", Status.CONTRADICTED, 0.65)
        self.check(claim, "Calibration and acquisition ran.", Status.PARTIALLY_SUPPORTED)
        self.check(claim, "After setup, the system initialized. " + claim, Status.SUPPORTED)

    def test_roles_and_voice(self):
        claim = "Only technicians could train operators."
        self.check(claim, "Only operators could train technicians.", Status.CONTRADICTED)
        self.check("Mentors supervised trainees.", "Trainees supervised mentors.", Status.CONTRADICTED)
        self.check("Mentors supervised trainees.", "Trainees were supervised by mentors.", Status.SUPPORTED)
        self.check("Mentors supervised trainees.", "Mentors were supervised by trainees.", Status.CONTRADICTED)
        self.check("Mentors supervised trainees.", "Mentors interviewed trainees supervised by staff.",
                   Status.PARTIALLY_SUPPORTED)
        self.check("Junior mentors supervised senior trainees.",
                   "Senior trainees were supervised by junior mentors.", Status.SUPPORTED)

    def test_qualifiers_are_material(self):
        for claim, passage in [
            ("Readers understood Welsh and Dutch texts.", "Readers understood Welsh texts."),
            ("Readers understood Dutch texts.", "Readers understood texts."),
            ("Sensors recorded pressure and humidity.", "Sensors recorded humidity."),
            ("Participants were grouped by occupation.", "Participants were grouped by income."),
            ("Fitting used data from rural hospitals.", "Fitting used data from hospitals."),
            ("Only adults completed screening.", "Adults completed screening."),
            ("The policy produced significant savings.", "The policy produced savings."),
            ("The policy significantly changed spending.", "The policy changed spending."),
        ]:
            self.check(claim, passage, Status.PARTIALLY_SUPPORTED, 0.75)
            self.check(claim, claim, Status.SUPPORTED)

    def test_causation_needs_local_causal_evidence(self):
        claim = "Shorter queues led to higher sales."
        self.check(claim, "Shorter queues were associated with higher sales.",
                   Status.PARTIALLY_SUPPORTED, 0.8)
        self.check("Exercise caused better sleep.", "Exercise correlated with better sleep. "
                   "Noise caused delays.", Status.PARTIALLY_SUPPORTED, 0.75)
        self.check("Exercise caused better sleep.", "Exercise did not cause better sleep.",
                   Status.CONTRADICTED, 0.75)
        self.check("Exercise caused better sleep.", "Exercise correlated with better sleep "
                   "but causality was not established.", Status.PARTIALLY_SUPPORTED, 0.75)
        self.check("Exercise caused better sleep.", "The trial found exercise caused better sleep.",
                   Status.SUPPORTED)

    def test_direct_conflicts_require_comparable_facts(self):
        for claim, evidence in [
            ("The process retained outliers.", "The process removed outliers."),
            ("The sample required less power.", "The sample required more power."),
            ("Throughput was 7.8%.", "Throughput was 78 percent."),
            ("Duration was 12 ms.", "Duration was 12 s."),
            ("The offset was -3.", "The offset was +3."),
            ("Width was 6 and depth was 8.", "Width was 8 and depth was 6."),
            ("There were at least 30 sessions.", "There were fewer than 30 sessions."),
        ]:
            self.check(claim, evidence, Status.CONTRADICTED, 0.65)
        for evidence in ["Duration was measured.", "Duration was 12.", "Duration was 0.012 s.",
                         "Duration was 12.0 ms.", "Maximum duration was 45 ms."]:
            self.check("Duration was 12 ms.", evidence, Status.PARTIALLY_SUPPORTED, 0.7)
        self.check("Duration was at least 12 ms.", "Duration was at least 12 s.",
                   Status.PARTIALLY_SUPPORTED)
        self.check("Duration was 12 ms.", "Voltage was 45 mV.", Status.NOT_FOUND, 0.1)

    def test_absolute_change_requires_comparable_endpoints(self):
        claim = "Participation fell by 10 percentage points."
        self.check(claim, "Participation fell by 10% from 50% to 45%.", Status.CONTRADICTED, 0.6)
        self.check(claim, "Participation fell by 10% from 100% to 90%.", Status.PARTIALLY_SUPPORTED)
        self.check(claim, "Participation fell by 10% relative to baseline.", Status.PARTIALLY_SUPPORTED)
        self.check(claim, "Participation fell by 10% and attendance fell from 50% to 45%.",
                   Status.PARTIALLY_SUPPORTED)

    def test_conflicting_sentences_do_not_donate_evidence(self):
        claim = "Completion was 32%."
        self.check(claim, "Completion was 32%. Completion was 45%.", Status.UNCERTAIN)
        self.check(claim, "Completion was 32%. Completion was 32.", Status.UNCERTAIN)
        self.check(claim, "No failures occurred. Completion was 32%.", Status.SUPPORTED)
        self.check("The process retained outliers.", "The process removed flags but retained outliers.",
                   Status.SUPPORTED)

    def test_shared_subject_keeps_its_own_direction_and_metric(self):
        claim = "Reflective memory reduced repeated errors across later agent trials."
        evidence = ("The reflective memory method improved evaluation accuracy and "
                    "reduced repeated errors across later agent trials.")
        self.check(claim, evidence, Status.SUPPORTED)
        self.check(claim, ("Results\n" + evidence + " ") * 3, Status.SUPPORTED)
        self.check("Cooling lowered latency.", "Cooling improved yield and lowered latency.",
                   Status.SUPPORTED)
        for passage in [
            "Cooling increased latency and reduced costs.",
            "Cooling improved yield and heating reduced latency.",
            "Cooling improved yield while heating increased output and reduced latency.",
            "Cooling improved yield whereas heating ran and reduced latency.",
            "Cooling might have improved yield and reduced latency.",
            "Cooling did not improve yield and reduced latency.",
        ]:
            with self.subTest(passage=passage):
                result = assess_passage("Cooling reduced latency.", passage, 0.9, 0.58, 0.30)
                self.assertNotEqual(result.status, Status.SUPPORTED)
        self.check("Cooling reduced latency by 7%.", "Cooling improved yield and reduced latency by 5%.",
                   Status.PARTIALLY_SUPPORTED)

    def test_per_hit_audit_and_veto(self):
        claim = "Teachers evaluated applicants."
        hits = tuple(RetrievalHit(SimpleNamespace(chunk_id=str(i), text=text), 1.0, 1.0, ())
                     for i, text in enumerate((claim, "Applicants evaluated teachers.")))
        result, audit = assess_passages(claim, hits, 0.58, 0.30)
        self.assertEqual(result.status, Status.UNCERTAIN)
        self.assertEqual([row["status"] for row in audit], ["supported", "contradicted"])
        self.assertEqual([row["chunk_id"] for row in audit], ["0", "1"])
        self.assertEqual(set(audit[0]), {"chunk_id", "status", "reason", "coverage"})
