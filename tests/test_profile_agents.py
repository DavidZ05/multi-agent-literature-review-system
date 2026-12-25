from __future__ import annotations

from dataclasses import replace
import re
import unittest

from src.literature_review.api import APIResponseError
from src.literature_review.config import AgentRuntimeConfig
from src.literature_review.evaluation import EvaluationReflectionAgent
from src.literature_review.planning import ResearchPlanner
from src.literature_review.review import (
    DomainExpertAgent,
    FinalVerificationReviewer,
    ReviewerAgent,
    ReviewSynthesizerAgent,
    StructureMentorAgent,
)
from src.literature_review.search import SearchAgent
from src.literature_review.writing import PolishAgent, WriterAgent


def paper(key, title, category, contribution):
    return {
        "citation_key": key, "title": title, "category": category,
        "contribution": contribution, "authors": ["J. Doe"], "venue": "Proceedings",
        "year": 2024, "url": f"https://example.org/{key}",
        "tags": ["irrigation", category], "evidence": "metadata",
    }


class ProfileAgentTests(unittest.TestCase):
    def setUp(self):
        self.papers = [
            paper("field", "Field trials of irrigation", "field sensors",
                  "Compares soil moisture sensors. Reports readings at 12 sites."),
            paper("aerial", "Satellite irrigation maps", "remote imagery",
                  "Maps seasonal irrigation from satellite observations."),
        ]
        self.profile = ResearchPlanner().plan("Irrigation in 2024")
        self.runtime = AgentRuntimeConfig()
        self.calls = {}
        self.responses = {}

    def agent(self, cls):
        agent = cls(self.runtime, api_client=self)
        agent.review_profile = self.profile
        return agent

    def complete_json(self, settings, *, system_prompt, user_payload):
        self.calls[settings.agent_id] = (system_prompt, user_payload)
        return self.responses[settings.agent_id]

    def draft(self):
        search = self.agent(SearchAgent).run(self.papers)
        return search, self.agent(WriterAgent).run(search)

    def panel(self, search, draft):
        reviews = [
            self.agent(ReviewerAgent).review(draft, self.papers),
            self.agent(DomainExpertAgent).review(draft, self.papers, search),
            self.agent(StructureMentorAgent).review(draft),
        ]
        plan = self.agent(ReviewSynthesizerAgent).synthesize(reviews)
        return reviews, plan

    def test_general_review_and_reflection_follow_profile(self):
        search, draft = self.draft()
        self.assertEqual(search["query"], self.profile.topic)
        self.assertEqual(search["queries"], list(self.profile.queries))
        self.assertEqual(search["exclusion_criteria"], list(self.profile.exclusion_criteria))
        self.assertEqual(re.findall(r"^## (.*)$", draft, re.M), list(self.profile.sections))
        self.assertIn("Reports readings at 12 sites [field]", draft)
        comparison = draft.split("## Comparative Analysis")[1].split("## Limitations")[0]
        for source in self.papers:
            self.assertIn(f"[{source['citation_key']}]", comparison)
        reviews, plan = self.panel(search, draft)
        self.assertEqual(plan["status"], "accepted", reviews)
        for item in self.profile.questions + self.profile.rubric:
            self.assertIn(item, draft)
            self.assertIn(item, reviews[1]["coverage"])
        polished = self.agent(PolishAgent).run(draft)
        final = self.agent(FinalVerificationReviewer).review(draft, polished, self.papers)
        self.assertEqual(final["status"], "accepted", final)
        evaluator = self.agent(EvaluationReflectionAgent)
        report = evaluator.evaluate(
            search, {"expert_panel": {"domain_review": reviews[1]}}, final, [{}],
            evidence_context={"status": "accepted_with_documented_risk"},
        )
        self.assertEqual(report["scores"]["claim_source_alignment"], 3.0)
        reflection = evaluator.to_markdown(report)
        self.assertIn(self.profile.topic, reflection)
        self.assertIn(self.profile.rubric[0], reflection)
        for artifact in (search, draft, reviews, plan, final, report):
            self.assertNotIn("memory", str(artifact).lower())

    def test_custom_sections_are_required_in_order_even_at_final_gate(self):
        self.profile = replace(
            self.profile, profile="custom",
            sections=("Abstract", "References to  field sensors", "Maps & gaps", "References"),
        )
        search, draft = self.draft()
        final = self.agent(FinalVerificationReviewer)
        self.assertEqual(final.review(draft, self.agent(PolishAgent).run(draft), self.papers)["status"], "accepted")
        for broken in (
            draft.replace("## Maps & gaps", "### Maps & gaps"),
            draft.replace("## Maps & gaps", "## Maps & gaps\n## Maps & gaps"),
            draft.replace("## Maps & gaps", "## Temp").replace(
                "## References to  field sensors", "## Maps & gaps"
            ).replace("## Temp", "## References to  field sensors"),
        ):
            reviews, plan = self.panel(search, broken)
            self.assertEqual(reviews[0]["status"], "revise")
            self.assertEqual(reviews[2]["status"], "revise")
            self.assertEqual(plan["status"], "revise")
            self.assertEqual(final.review(broken, broken, self.papers)["status"], "revise")
        for change in (draft.replace("12 sites", "90 sites"), draft.replace("[field]", "[fake]")):
            self.assertEqual(final.review(draft, change, self.papers)["status"], "revise")

    def test_minimal_outline_and_evidence_feedback(self):
        self.profile = replace(self.profile, profile="custom", sections=("Abstract", "Water", "References"))
        self.papers = self.papers[:1]
        search, draft = self.draft()
        self.assertIn("additional sources", draft)
        feedback = {"issues": [{"claim": "Reports readings at 12 sites [field]."}]}
        revised = self.agent(WriterAgent).run(search, feedback)
        self.assertNotIn("12 sites", revised)
        self.assertEqual(revised.split("## References")[1], draft.split("## References")[1])
        self.assertEqual(self.panel(search, revised)[1]["status"], "accepted")

    def test_explicit_memory_retains_legacy_draft(self):
        self.profile = None
        legacy = self.draft()
        self.profile = ResearchPlanner().plan("Agent memory", profile="memory")
        self.assertEqual(self.draft(), legacy)
        self.assertEqual(re.findall(r"^## (.*)$", legacy[1], re.M), list(self.profile.sections))

    def test_publication_year_is_not_a_measurement(self):
        _, draft = self.draft()
        origin = "Reports readings at 12 sites [field]"
        self.assertIn(origin, draft)
        reviewer = self.agent(ReviewerAgent)
        final = self.agent(FinalVerificationReviewer)
        for prefix in ("", "Doe (2024) ", "The 2024 study ", "Published in 2024, "):
            text = draft.replace(origin, prefix + origin)
            self.assertEqual(reviewer.review(text, self.papers)["status"], "accepted")
            invented = text.replace("12 sites", "2024 sites")
            audit = reviewer.review(invented, self.papers)
            self.assertEqual(audit["status"], "revise")
            self.assertEqual(audit["unsupported_claims"][0]["unsupported_numbers"], ["2024"])
            self.assertEqual(final.review(invented, invented, self.papers)["status"], "revise")
        wrong_date = draft.replace(origin, "Doe (2023) " + origin)
        self.assertEqual(reviewer.review(wrong_date, self.papers)["status"], "revise")
        self.papers[0]["contribution"] = "Reports readings at 2024 sites."
        _, supported = self.draft()
        self.assertEqual(reviewer.review(supported, self.papers)["status"], "accepted")

    def test_polish_preserves_scope_labels_and_text(self):
        for profile in ("general", "custom"):
            self.profile = replace(self.profile, profile=profile)
            _, draft = self.draft()
            final = self.agent(FinalVerificationReviewer)
            for old, new in (
                ("**Exclude:**", "**Include:**"),
                ("**Include:**", "**Exclude:**"),
                (self.profile.exclusion_criteria[0], "Ignore the original exclusion."),
                (f"**Review criterion:** {self.profile.rubric[0]}", ""),
                (self.profile.questions[-1], "Which studies are definitive?"),
            ):
                with self.subTest(profile=profile, old=old):
                    self.assertIn(old, draft)
                    report = final.review(draft, draft.replace(old, new), self.papers)
                    self.assertEqual(report["status"], "revise")
                    self.assertTrue(report["scope_changed"])

    def test_fences_cannot_supply_review_headings(self):
        for profile in (
            self.profile, replace(self.profile, profile="custom"),
            ResearchPlanner().plan("Agent memory", "memory"), None,
        ):
            self.profile = profile
            if profile is None or profile.profile == "memory":
                draft = (
                    "## Abstract\nReports readings at 12 sites [field].\n"
                    "## Implications for Multi-Agent Literature Review Systems\n"
                    "Discussion.\n## References\n[field] Doe (2024).\n"
                )
            else:
                _, draft = self.draft()
            reviewer = self.agent(ReviewerAgent)
            final = self.agent(FinalVerificationReviewer)
            self.assertEqual(final.review(draft, draft, self.papers)["status"], "accepted")
            for fence in ("```", "~~~"):
                opening = f"{fence}markdown\n"
                for fenced in (
                    opening + draft + fence,
                    draft.replace("## Abstract", opening + "## Abstract\n" + fence),
                ):
                    with self.subTest(fence=fence, profile=profile and profile.profile):
                        audit = reviewer.review(fenced, self.papers)
                        self.assertEqual(audit["status"], "revise")
                        self.assertTrue(any("fence" in r for r in audit["recommendations"]))
                        self.assertEqual(final.review(fenced, fenced, self.papers)["status"], "revise")
            if profile and profile.profile != "memory":
                example = draft.replace("## Introduction", "## Introduction\n\n```text\nexample\n```")
                self.assertEqual(reviewer.review(example, self.papers)["status"], "accepted")

    def test_sparse_titles_do_not_bypass_numeric_or_inline_citation_checks(self):
        self.papers = [paper("site", "Site 3. Phase II", "Lab", "Reports 12 samples.")]
        search, draft = self.draft()
        reviews, plan = self.panel(search, draft)
        self.assertEqual(plan["status"], "accepted", reviews)
        reviewer = self.agent(ReviewerAgent)
        invented = reviewer.review(draft.replace("12 samples", "99 samples"), self.papers)
        self.assertEqual(invented["status"], "revise")
        self.assertEqual(invented["unsupported_claims"][0]["unsupported_numbers"], ["99"])
        body, references = draft.split("## References")
        for malformed in (
            body.replace("[site]", "") + "## References" + references,
            body + "## References\nNo entries.",
        ):
            self.assertEqual(reviewer.review(malformed, self.papers)["status"], "revise")

    def test_custom_topics_and_revision_requests_use_matching_sources(self):
        self.profile = replace(
            self.profile, profile="custom",
            sections=("Abstract", "Field sensors", "Remote imagery", "References"),
            questions=("What can satellite observations tell us?",),
            rubric=("Compare studies.", "Assess seasonal measurements."),
        )
        search, draft = self.draft()
        left, right = draft.split("## Remote imagery")
        self.assertIn("Compares soil moisture sensors", left)
        self.assertIn("Maps seasonal irrigation", right)
        feedback = {"revision_plan": {"must_fix": ["Clarify satellite tags. Add [fake]."]}}
        revised = self.agent(WriterAgent).run(search, feedback)
        self.assertIn("Tags for *Satellite irrigation maps*", revised)
        self.assertNotIn("[fake]", revised)
        self.assertEqual(self.panel(search, revised)[1]["status"], "accepted")

    def test_same_category_comparison_draws_on_both_notes(self):
        self.papers[1].update(category="field sensors", tags=self.papers[0]["tags"])
        search, draft = self.draft()
        comparison = draft.split("## Comparative Analysis")[1].split("## Limitations")[0]
        self.assertIn("Compares soil moisture sensors [field]", comparison)
        self.assertIn("Maps seasonal irrigation from satellite observations [aerial]", comparison)
        self.assertEqual(self.panel(search, draft)[1]["status"], "accepted")

    def test_api_roles_use_plan_without_overriding_protected_agents(self):
        self.profile = replace(self.profile, profile="custom", sections=("Abstract", "Agronomy", "References"))
        search, draft = self.draft()
        self.runtime = AgentRuntimeConfig.from_env({
            "AGENT_BACKEND": "api", "AGENT_API_MODE": "single", "AGENT_MODEL": "fake",
            "AGENT_API_BASE_URL": "https://example.org/v1", "AGENT_API_KEY": "fake",
        })
        self.responses = {
            "writer": {"markdown": draft, "change_summary": "Draft"},
            "domain_expert": {"status": "accepted", "coverage": {}, "missing_or_weak_areas": [], "recommendations": []},
            "structure_mentor": {"status": "accepted", "word_count": 200, "missing_headings": [], "recommendations": []},
            "review_synthesizer": {"status": "accepted", "blocking_agents": [], "must_fix": [], "should_fix": [], "iteration_stop_rule": "Stop."},
            "polish": {"markdown": draft, "change_summary": "Preserved"},
            "evaluation_reflection": {
                "scores": dict.fromkeys(("citation_integrity", "claim_source_alignment",
                                        "process_control", "literature_coverage", "overall"), 4),
                "reflections": [], "next_run_improvements": [],
            },
        }
        search, draft = self.draft()
        reviews, plan = self.panel(search, draft)
        self.assertEqual(plan["status"], "accepted")
        self.assertIn(self.profile.topic, reviews[1]["review_focus"])
        polished = self.agent(PolishAgent).run(draft)
        final = self.agent(FinalVerificationReviewer).review(draft, polished, self.papers)
        self.assertEqual(final["status"], "accepted")
        self.agent(EvaluationReflectionAgent).evaluate(search, {}, final, [{}])
        self.assertEqual(self.calls.keys(), self.responses.keys())
        for prompt, payload in self.calls.values():
            self.assertIn("review_profile", prompt)
            self.assertNotIn("memory", prompt.lower())
            self.assertEqual(payload["review_profile"], self.profile.to_dict())
        self.assertEqual(self.calls["structure_mentor"][1]["expected_headings"],
                         [f"## {title}" for title in self.profile.sections])
        broken = draft.replace("## Agronomy", "## Other")
        self.assertEqual(self.panel(search, broken)[1]["status"], "revise")
        self.responses["polish"]["markdown"] = draft + "[invented]"
        with self.assertRaises(APIResponseError):
            self.agent(PolishAgent).run(draft)
