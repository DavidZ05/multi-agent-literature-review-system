from dataclasses import replace
import unittest

from src.literature_review.corpus import PROJECT_TITLE
from src.literature_review.discovery.gap_analysis import GapAnalysisAgent
from src.literature_review.planning import ResearchPlanner


def panel(*missing, coverage=None):
    return {
        "status": "accepted",
        "expert_panel": {
            "domain_review": {
                "status": "advisory",
                "missing_or_weak_areas": list(missing),
                "coverage": coverage or {},
            }
        },
    }


class GapAnalysisTests(unittest.TestCase):
    def analyze(self, topic="Urban heat", **options):
        params = {
            "profile": ResearchPlanner().plan(topic),
            "papers": [{"title": "Urban heat"}],
            "draft": "Urban heat [lee].",
            "review_report": panel(),
            "previous_queries": [],
            "max_queries": 3,
        }
        return GapAnalysisAgent().analyze(topic=topic, **{**params, **options})

    def test_uncovered_topic_even_when_question_passes_and_draft_claims_coverage(self):
        topic = "Urban heat and mortality"
        profile = ResearchPlanner().plan(topic)
        report = panel(*profile.rubric, coverage={profile.questions[0]: True})
        result = self.analyze(topic, draft=topic, review_report=report)
        self.assertEqual(result["gaps"], [{"kind": "evidence", "area": "mortality"}])
        self.assertTrue(result["queries"])

    def test_approved_metadata_changes_evidence_to_writing_then_resolves(self):
        topic = "Urban heat and mortality"
        papers = [{"title": "Urban heat", "tags": ["Mortality"]}]
        draft = f"# {topic}\n**Research question:** Which methods and study designs are reported for {topic}?\n"
        draft += "Urban heat [mortality].\n## References\nMortality"
        result = self.analyze(topic, papers=papers, draft=draft)
        self.assertEqual(result, {"gaps": [{"kind": "writing", "area": "mortality"}], "queries": []})
        self.assertEqual(self.analyze(topic, papers=papers, draft=topic), {"gaps": [], "queries": []})

    def test_weak_discussion_in_panel_even_when_mentioned(self):
        profile = replace(ResearchPlanner().plan("Urban heat"), keywords=("mortality",))
        report = panel("mortality", coverage={"Mortality": False, "Cooling": "present"})
        for field in ("title", "abstract", "contribution", "category", "evidence", "tags"):
            with self.subTest(field=field):
                value = ["mortality"] if field == "tags" else "mortality"
                result = self.analyze(
                    papers=[{"title": "Urban heat"}, {field: value}],
                    profile=profile, draft="Urban heat and mortality", review_report=report,
                )
                self.assertEqual(result["gaps"], [{"kind": "writing", "area": "mortality"}])
                self.assertFalse(result["queries"])

    def test_specific_question_does_not_pass_on_topic_overlap(self):
        profile = replace(ResearchPlanner().plan("Urban heat"), questions=("How does urban heat affect mortality?",))
        result = self.analyze(profile=profile, review_report=panel(coverage={profile.questions[0]: True}))
        self.assertEqual(result["gaps"], [{"kind": "evidence", "area": profile.questions[0]}])
        self.assertTrue(result["queries"])
        self.assertNotIn(profile.questions[0], str(result["queries"]))
        result = self.analyze(profile=profile, papers=[{"title": "Urban heat and mortality"}])
        self.assertFalse(result["queries"])
        self.assertEqual(result["gaps"][0]["kind"], "writing")

    def test_default_rubric_questions_and_recommendations_do_not_trigger_search(self):
        profile = ResearchPlanner().plan("Urban heat")
        report = panel(*profile.questions, *profile.rubric, "Limitations", "Citation integrity")
        report["revision_plan"] = {"should_fix": ["Search for secret data"]}
        self.assertEqual(self.analyze(review_report=report), {"gaps": [], "queries": []})

    def test_review_and_verification_problems_are_not_discovery_requests(self):
        report = panel("Unavailable full-text PDFs", "Conflicting findings", "Missing discussion of heat")
        report["unsupported_claims"] = [{"sentence": "private draft"}]
        report["claim_verification"] = {"status_counts": {"full_text_unavailable": 1, "contradicted": 2}}
        result = self.analyze(review_report=report)
        self.assertEqual({gap["kind"] for gap in result["gaps"]}, {"conflict", "full_text", "writing"})
        self.assertFalse(result["queries"])
        self.assertNotIn("private draft", str(result))

    def test_memory_facets_check_sources_not_just_template_prose(self):
        papers = [{"title": "LLM agent memory", "tags": ["retrieval", "benchmark", "hallucinations"],
                   "evidence": "metadata verified; full-text verification pending"}]
        draft = "Retrieval, evaluation, reliability and human governance."
        abbreviated = self.analyze("Memory-Augmented LLM Agents", profile=None, papers=papers, draft=draft)
        self.assertIn({"kind": "evidence", "area": "human governance"}, abbreviated["gaps"])
        for profile in (None, ResearchPlanner().plan(PROJECT_TITLE, "memory")):
            with self.subTest(profile=profile):
                result = self.analyze(PROJECT_TITLE, profile=profile, papers=papers, draft=draft)
                self.assertEqual(result["gaps"], [{"kind": "evidence", "area": "human governance"}])
                self.assertIn("human governance", result["queries"][0])
                result = self.analyze(PROJECT_TITLE, profile=profile, papers=papers + [{"tags": ["provenance"]}],
                                      draft=draft)
                self.assertEqual(result, {"gaps": [], "queries": []})

    def test_unicode_topics_keywords_and_word_boundaries(self):
        profile = replace(ResearchPlanner().plan("城市降温"), keywords=("城市降温", "热岛效应"))
        result = self.analyze(profile.topic, profile=profile, papers=[{"title": "城市降温研究"}], draft="城市降温。")
        self.assertEqual(result["gaps"], [{"kind": "evidence", "area": "热岛效应"}])
        self.assertTrue(result["queries"])
        self.assertTrue(all(profile.topic in query for query in result["queries"]))
        self.assertEqual(result["queries"][0], "城市降温 热岛效应")
        result = self.analyze("城市降温与热岛效应", papers=[{"title": "城市降温研究"}], draft="城市降温。")
        self.assertEqual(result["gaps"], [{"kind": "evidence", "area": "热岛效应"}])
        result = self.analyze("Urban heat", papers=[{"title": "Urban wheat"}])
        self.assertEqual(result["gaps"], [{"kind": "evidence", "area": "heat"}])

    def test_trusted_missing_keywords_take_priority_and_respect_history(self):
        profile = replace(
            ResearchPlanner().plan("Urban heat"),
            keywords=("urban", "mortality", "privacy", "occupational exposure"),
        )
        options = {
            "profile": profile,
            "papers": [{"title": "Urban heat mortality"}],
            "review_report": panel("financial data", "PRIVACY", "mortality"),
            "max_queries": 2,
        }
        first = self.analyze(**options)
        self.assertEqual(first["queries"], ["Urban heat privacy", "Urban heat occupational exposure"])
        self.assertNotIn("financial data", str(first))
        next_round = self.analyze(**options, previous_queries=["  URBAN   HEAT PRIVACY "])
        self.assertEqual(next_round["queries"][0], first["queries"][1])
        self.assertNotIn(first["queries"][0], next_round["queries"])

    def test_partially_covered_keyword_stays_targeted_in_followup(self):
        profile = replace(ResearchPlanner().plan("Urban heat"), keywords=("data privacy",))
        options = {"profile": profile, "papers": [{"title": "Urban heat data"}], "max_queries": 1}
        first = self.analyze(**options)
        self.assertEqual(first["queries"], ["Urban heat data privacy"])
        second = self.analyze(**options, previous_queries=first["queries"])
        self.assertNotEqual(first["queries"], second["queries"])
        self.assertIn("data privacy", second["queries"][0])

    def test_question_entered_as_a_keyword_is_not_a_query(self):
        question = "What cooling options benefit renters?"
        profile = replace(ResearchPlanner().plan("Urban heat"), keywords=(question,), questions=(question,))
        result = self.analyze(profile=profile)
        self.assertTrue(result["queries"])
        self.assertNotIn("renters", str(result["queries"]))

    def test_query_source_is_independent_of_untrusted_text(self):
        result = self.analyze(
            draft="Urban heat and PRIVATE_DRAFT",
            papers=[{"title": "Urban heat", "abstract": "PRIVATE_PAPER"}],
            review_report=panel("external validation SECRET_TOKEN https://private.invalid"),
        )
        safe = self.analyze(review_report=panel(coverage={"unrelated outcome": False}))
        self.assertTrue(result["queries"])
        self.assertEqual(result["queries"], safe["queries"])
        self.assertTrue(all(q.startswith("Urban heat ") for q in result["queries"]))
        for secret in ("SECRET_TOKEN", "PRIVATE_DRAFT", "PRIVATE_PAPER", "private.invalid"):
            self.assertNotIn(secret, str(result))

    def test_query_history_normalized_bounded_and_eventually_exhausted(self):
        topic = "Urban heat and mortality"
        history = list(ResearchPlanner().plan(topic).queries)
        for index in range(12):
            result = self.analyze(topic, previous_queries=history, max_queries=3)
            self.assertEqual(result, self.analyze(topic, previous_queries=history, max_queries=3))
            queries = result["queries"]
            if not queries:
                self.assertGreaterEqual(index, 2)
                self.assertTrue(result["gaps"])
                break
            self.assertLessEqual(len(queries), 3)
            self.assertEqual(len(queries), len(set(queries)))
            self.assertTrue(set(queries).isdisjoint(" ".join(q.split()).lower() for q in history))
            history.extend("  " + q.upper().replace(" ", "  ") for q in queries)
        else:
            self.fail("query pool did not terminate")

    def test_validation_and_malformed_advisory(self):
        for value in (True, 0, -1, 9, 1.5, "3"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.analyze(max_queries=value)
        with self.assertRaises(ValueError):
            self.analyze(profile=ResearchPlanner().plan("Different topic"))
        for report in ({"expert_panel": None}, panel(None, [], coverage={"mortality": []})):
            self.assertEqual(self.analyze(review_report=report), {"gaps": [], "queries": []})
