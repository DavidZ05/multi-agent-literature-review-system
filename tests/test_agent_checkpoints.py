import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from src.literature_review.api import prompts
from src.literature_review.config import AgentRuntimeConfig
from src.literature_review.orchestrator import Orchestrator
from src.literature_review.planning import ResearchPlanner
from src.literature_review.plugins import build_agent_factory
from src.literature_review.workflow.checkpoints import fingerprint_inputs
from src.literature_review.writing import WriterAgent
from tests.test_pipeline import write_sample_corpus


class AgentCheckpointTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.corpus = self.root / "papers.json"
        write_sample_corpus(self.corpus)
        self.directory = self.root / "agent_checkpoints"
        self.attempt = 0
        self.events = []

    def orchestrator(self, **kwargs):
        self.attempt += 1
        self.events.clear()
        kwargs.setdefault("checkpoint_dir", self.directory)
        kwargs.setdefault("runtime_config", AgentRuntimeConfig())
        kwargs.setdefault("agent_factory", build_agent_factory(load_entry_points=False))
        return Orchestrator(
            self.corpus,
            self.root / f"attempt_{self.attempt}",
            event_callback=lambda name, payload: self.events.append((name, payload)),
            **kwargs,
        )

    def roles(self, event):
        return [data["agent_id"] for name, data in self.events if name == event]

    def test_legacy_and_replayed_journals_match_and_gates_run(self):
        legacy = self.orchestrator(checkpoint_dir=None)
        self.assertEqual(legacy.run()["status"], "accepted")
        self.assertFalse(self.directory.exists())
        self.assertEqual(self.events[0][0], "search")
        self.orchestrator().run()
        replay = self.orchestrator()
        self.assertEqual(replay.run()["status"], "accepted")
        log = json.loads((legacy.output_dir / "revision_log.json").read_text())
        count = log["writer_iteration_count"]
        self.assertEqual(
            self.roles("agent_completed"),
            ["search"] + ["reviewer"] * count + ["final_verification"],
        )
        panel_roles = ["writer", "domain_expert", "structure_mentor", "review_synthesizer"]
        self.assertEqual(
            self.roles("agent_reused"),
            panel_roles * count + ["polish", "evaluation_reflection"],
        )
        for path in legacy.output_dir.rglob("*"):
            if path.is_file():
                target = replay.output_dir / path.relative_to(legacy.output_dir)
                self.assertEqual(path.read_bytes(), target.read_bytes(), path.name)

        for iteration in range(1, count + 1):
            label = f"iteration_{iteration:03d}"
            journal = replay.output_dir / "intermediate" / "iterations" / label
            links = {
                name: fingerprint_inputs(json.loads((journal / f"{name}.json").read_text()))
                for name in ("citation_audit", "domain_review", "structure_review")
            }
            record = json.loads(
                (self.directory / f"{label}_review_synthesizer.json").read_text()
            )
            self.assertEqual(record["input_reports"], links)
            self.assertIn(links, [
                data.get("input_reports") for _, data in self.events
                if data.get("iteration") == iteration
            ])
        standalone = self.orchestrator(checkpoint_dir=None)
        with patch.object(standalone, "_run_writer", wraps=standalone._run_writer) as writer:
            standalone.run()
            self.assertEqual(writer.call_count, count)

    def test_interrupted_api_run_resumes_without_repeating_writer_or_leaking_inputs(self):
        draft = Path(self.orchestrator(checkpoint_dir=None).run()["survey"]).read_text()
        client = Mock()
        client.complete_json.side_effect = [
            {"markdown": draft, "change_summary": "Drafted."},
            KeyboardInterrupt("private-key"),
            {"status": "accepted", "coverage": {}, "missing_or_weak_areas": [],
             "recommendations": []},
            {"status": "accepted", "word_count": 400, "missing_headings": [],
             "recommendations": []},
            {"status": "accepted", "must_fix": [], "should_fix": [],
             "blocking_agents": [], "iteration_stop_rule": "No blockers."},
            {"markdown": draft, "change_summary": "Polished."},
        ]
        kwargs = dict(
            runtime_config=AgentRuntimeConfig(
                backend="api", api_key="private-key", model="model-a",
                api_base_url="https://example.org",
            ),
            api_client=client,
            initial_review_feedback={"private": "private-feedback"},
            checkpoint_context={"revision_count": 0, "token": "private-token"},
            defer_evaluation=True,
        )
        with self.assertRaises(KeyboardInterrupt):
            self.orchestrator(**kwargs).run()
        self.assertEqual(self.roles("agent_failed"), ["domain_expert"])
        self.assertNotIn("private-key", json.dumps(self.events))
        retry = self.orchestrator(**kwargs)
        self.assertEqual(retry.run()["status"], "accepted")
        self.assertEqual(self.roles("agent_reused"), ["writer"])
        self.assertEqual(
            [call.args[0].agent_id for call in client.complete_json.call_args_list],
            ["writer", "domain_expert", "domain_expert", "structure_mentor",
             "review_synthesizer", "polish"],
        )
        self.assertFalse((retry.output_dir / "evaluation_report.json").exists())
        for path in self.directory.iterdir():
            record = json.loads(path.read_text())
            self.assertNotIn("private-", json.dumps(record))
            self.assertNotIn(
                json.dumps(prompts.load_prompt(record["agent_id"]))[1:-1],
                json.dumps(record),
            )
            self.assertNotIn("system_prompt", record)

    def test_interrupted_synthesis_leaves_all_three_inputs_in_the_journal(self):
        interrupted = self.orchestrator()
        with patch.object(
            interrupted.review_synthesizer_agent, "synthesize", side_effect=KeyboardInterrupt
        ):
            with self.assertRaises(KeyboardInterrupt):
                interrupted.run()
        journal = interrupted.output_dir / "intermediate" / "iterations" / "iteration_001"
        for name in ("citation_audit", "domain_review", "structure_review"):
            self.assertTrue((journal / f"{name}.json").is_file())
        self.assertFalse((journal / "revision_plan.json").exists())
        self.assertEqual(self.orchestrator().run()["status"], "accepted")
        self.assertEqual(
            self.roles("agent_reused"), ["writer", "domain_expert", "structure_mentor"]
        )

    def test_rejected_chain_restarts_even_if_first_draft_is_identical(self):
        valid = Path(self.orchestrator(checkpoint_dir=None).run()["survey"]).read_text()
        drafts = iter(["bad", "bad", "bad", valid])

        class LegacyWriter:
            def run(self, report):
                return next(drafts)

        factory = build_agent_factory(load_entry_points=False)
        factory.register_plugin("writer", lambda *_: LegacyWriter())
        first = self.orchestrator(agent_factory=factory, defer_evaluation=True)
        self.assertEqual(first.run()["status"], "revise")
        retry = self.orchestrator(agent_factory=factory, defer_evaluation=True)
        self.assertEqual(retry.run()["status"], "accepted")
        self.assertEqual(self.roles("agent_reused"), [])
        self.assertEqual(self.roles("agent_completed").count("writer"), 2)

    def test_final_gate_rejection_also_restarts_drafting(self):
        runner = self.orchestrator(defer_evaluation=True)
        verify = runner.final_verification_reviewer.review
        with patch.object(
            runner.final_verification_reviewer, "review",
            side_effect=lambda *args: {**verify(*args), "status": "revise"},
        ):
            result = runner.run()
        self.assertEqual(json.loads(Path(result["review_report"]).read_text())["status"], "accepted")
        self.assertEqual(result["status"], "revise")
        self.assertEqual(self.orchestrator(defer_evaluation=True).run()["status"], "accepted")
        self.assertEqual(self.roles("agent_reused"), [])

    def test_plugins_cannot_change_gate_inputs_or_release_rejected_drafts(self):
        class Writer:
            def run(self, report):
                paper = next(iter(report["grouped_papers"].values()))[0]
                paper["citation_key"] = "invented"
                return "## Abstract\n[invented]\n## References"

        class Evaluator:
            def evaluate(self, search, review, verification, log):
                review["status"] = verification["status"] = "accepted"
                return {"score": 5}

            def to_markdown(self, report):
                return "Done"

        factory = build_agent_factory(load_entry_points=False)
        factory.register_plugin("writer", lambda *_: Writer())
        factory.register_plugin("evaluation_reflection", lambda *_: Evaluator())
        for directory in (None, self.directory):
            with self.subTest(directory=directory):
                runner = self.orchestrator(agent_factory=factory, checkpoint_dir=directory)
                result = runner.run(max_revision_loops=0)
                self.assertEqual(result["status"], "revise")
                for key in ("review_report", "final_verification"):
                    report = json.loads(Path(result[key]).read_text())
                    self.assertEqual(report["unknown_citations"], ["invented"])
                self.assertFalse((self.directory / "iteration_001_writer.json").exists())

    def test_synthesizer_cannot_edit_audit_or_waive_panel_blockers(self):
        class Synthesizer:
            def synthesize(self, reports):
                for report in reports:
                    report["status"] = "accepted"
                    report.get("recommendations", []).clear()
                return {"status": "accepted", "blocking_agents": []}

        factory = build_agent_factory(load_entry_points=False)
        factory.register_plugin("review_synthesizer", lambda *_: Synthesizer())
        runner = self.orchestrator(agent_factory=factory)
        with patch.object(runner.writer_agent, "run", return_value="bad"), patch.object(
            runner.domain_expert_agent, "review",
            return_value={"agent": "Expert", "status": "revise", "recommendations": ["Fix X"]},
        ):
            result = runner.run(max_revision_loops=0)
        report = json.loads(Path(result["review_report"]).read_text())
        plan = report["revision_plan"]
        self.assertEqual(plan["status"], "revise")
        self.assertIn("Citation Auditor Agent", plan["blocking_agents"])
        self.assertIn("Expert", plan["blocking_agents"])
        self.assertIn("Expert: Fix X", plan["must_fix"])
        self.assertNotIn("polish", self.roles("agent_started"))
        event = next(data for name, data in self.events
                     if name == "agent_completed" and data["agent_id"] == "review_synthesizer")
        self.assertEqual(event["output_fingerprint"], fingerprint_inputs(plan))
        journal = runner.output_dir / "intermediate" / "iterations" / "iteration_001"
        for name, review in report["expert_panel"].items():
            self.assertEqual(json.loads((journal / f"{name}.json").read_text()), review)
            self.assertEqual(event["input_reports"][name], fingerprint_inputs(review))

    def test_pdf_issues_survive_panel_revisions_and_interrupted_replay(self):
        feedback = {"issues": [{"claim": "Disputed claim"}], "instruction": "Withdraw"}
        seen = []

        class Writer:
            def run(self, report, review_feedback=None):
                seen.append((review_feedback["issues"][0]["claim"], review_feedback["instruction"]))
                review_feedback["issues"].clear()
                if len(seen) == 2:
                    raise KeyboardInterrupt
                return f"Draft {len(seen)}"

        factory = build_agent_factory(load_entry_points=False)
        factory.register_plugin("writer", lambda *_: Writer())
        kwargs = dict(agent_factory=factory, initial_review_feedback=feedback)
        with self.assertRaises(KeyboardInterrupt):
            self.orchestrator(**kwargs).run()
        self.orchestrator(**kwargs).run()
        self.assertEqual(self.roles("agent_reused").count("writer"), 1)
        self.assertEqual(seen, [("Disputed claim", "Withdraw")] * 4)
        self.assertEqual(feedback["issues"], [{"claim": "Disputed claim"}])

    def test_corruption_invalidates_suffix_even_after_a_second_interruption(self):
        self.orchestrator().run()
        path = self.directory / "iteration_001_domain_expert.json"
        record = json.loads(path.read_text())
        record["output"]["status"] = "revise"
        path.write_text(json.dumps(record))
        interrupted = self.orchestrator()
        with patch.object(interrupted.structure_mentor_agent, "review", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                interrupted.run()
        self.assertEqual(self.roles("agent_reused"), ["writer"])
        self.assertEqual(self.orchestrator().run()["status"], "accepted")
        self.assertEqual(self.roles("agent_reused"), ["writer", "domain_expert"])
        (self.directory / "iteration_001_writer.json").write_text("{")
        self.orchestrator().run()
        self.assertEqual(self.roles("agent_reused"), [])

    def test_changed_gate_output_and_prompt_invalidate_downstream(self):
        self.orchestrator().run()
        retry = self.orchestrator()
        original = retry.reviewer_agent.review
        with patch.object(
            retry.reviewer_agent, "review",
            side_effect=lambda *args: {**original(*args), "audit_version": 2},
        ):
            retry.run()
        self.assertEqual(self.roles("agent_reused"), ["writer"])
        self.orchestrator().run()
        load = prompts.load_prompt
        with patch.object(
            prompts, "load_prompt",
            side_effect=lambda role: "new" if role == "structure_mentor" else load(role),
        ):
            self.orchestrator().run()
        self.assertEqual(self.roles("agent_reused"), ["writer", "domain_expert"])

    def test_inputs_invalidate_the_chain(self):
        factory = build_agent_factory(load_entry_points=False)
        factory.register_plugin(
            "writer", lambda config, client: WriterAgent(config), source="writer-v2"
        )
        settings = {}
        self.orchestrator().run()
        for name, value in [
            ("runtime_config", AgentRuntimeConfig(model="model-b")),
            ("runtime_config", AgentRuntimeConfig(model="model-b", temperature=0.7)),
            ("checkpoint_context", {"revision_count": 1}),
            ("checkpoint_context", {"revision_count": 2}),
            ("initial_review_feedback", {"comment": "recheck claims"}),
            ("agent_factory", factory),
            ("review_profile", ResearchPlanner().plan("Memory", profile="memory")),
        ]:
            with self.subTest(name=name):
                settings[name] = value
                self.orchestrator(**settings).run()
                self.assertEqual(self.roles("agent_reused"), [])
        papers = json.loads(self.corpus.read_text())
        papers[0]["tags"].append("updated")
        self.corpus.write_text(json.dumps(papers))
        self.orchestrator(**settings).run()
        self.assertEqual(self.roles("agent_reused"), [])

    def test_profile_reaches_all_agents(self):
        profile = ResearchPlanner().plan("Solar storage")
        runner = self.orchestrator(review_profile=profile)
        for agent in (
            runner.search_agent, runner.writer_agent, runner.reviewer_agent,
            runner.domain_expert_agent, runner.structure_mentor_agent,
            runner.review_synthesizer_agent, runner.polish_agent,
            runner.final_verification_reviewer, runner.evaluation_reflection_agent,
        ):
            self.assertIs(agent.review_profile, profile)
        result = runner.run()
        survey = Path(result["survey"]).read_text()
        self.assertIn(profile.topic, survey)
        self.assertNotIn("Taxonomy of Agent Memory", survey)
        self.assertEqual(result["status"], "accepted")
