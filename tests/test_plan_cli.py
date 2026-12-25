from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from src.literature_review import cli
from src.literature_review.models import ResearchRun
from src.literature_review.planning import ResearchPlanner, resolve_plan_corpus
from src.literature_review.profiles import ReviewProfile
from src.literature_review.storage import LocalArtifactStore, SQLiteWorkflowStore


class PlanCLITests(unittest.TestCase):
    topic = "Urban heat mitigation"

    def setUp(self) -> None:
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.db = self.root / "workflow.db"
        self.artifacts = self.root / "artifacts"
        self.file = self.root / "plan.json"
        engine = patch.object(cli, "build_engine")
        self.build = engine.start()
        self.addCleanup(engine.stop)
        self.run_record = ResearchRun.create(self.topic)
        self.build.return_value.start.return_value = self.run_record
        self.build.return_value.resume.return_value = self.run_record

    def invoke(self, *args: str, expected: int = 0):
        stdout, stderr = io.StringIO(), io.StringIO()
        argv = ["--db", str(self.db), "--artifacts", str(self.artifacts), *args]
        with redirect_stdout(stdout), redirect_stderr(stderr):
            try:
                code = cli.main(argv)
            except SystemExit as exc:
                code = exc.code
        self.assertEqual(code, expected, stderr.getvalue())
        if expected:
            self.assertEqual(stdout.getvalue(), "")
            self.assertTrue(stderr.getvalue())
            return stderr.getvalue()
        self.assertEqual(stderr.getvalue(), "")
        return json.loads(stdout.getvalue())

    def test_plan_is_editable_json_without_workflow_state(self) -> None:
        for profile in ("general", "custom", "memory"):
            with self.subTest(profile=profile):
                result = self.invoke("plan", "--topic", self.topic, "--profile", profile)
                self.assertEqual(result, ResearchPlanner().plan(self.topic, profile).to_dict())
        for topic in (" ", "x" * 251):
            self.invoke("plan", "--topic", topic, expected=2)
        self.assertFalse(self.db.exists())
        self.assertFalse(self.artifacts.exists())
        self.build.assert_not_called()

    def test_plan_file_preserves_edits_and_refuses_overwrite(self) -> None:
        preview = ("plan", "--topic", self.topic, "--output", str(self.file))
        plan = self.invoke(*preview)
        self.assertEqual(plan["profile"], "general")
        self.assertEqual(json.loads(self.file.read_text(encoding="utf-8")), plan)
        plan["queries"] = ["reflective roofs"]
        plan["sections"] = ["Abstract", "Field studies", "References"]
        self.file.write_text(json.dumps(plan), encoding="utf-8")
        self.invoke(*preview, expected=2)
        self.invoke(
            "start", "--topic", self.topic, "--plan", str(self.file),
            "--approve-plan", "--discover",
        )
        options = self.build.call_args.kwargs
        self.assertEqual(options["review_profile"].to_dict(), plan)
        self.assertTrue(options["discovery_enabled"])
        self.assertEqual(options["query_texts"], ())
        self.build.return_value.start.assert_called_once_with(
            self.topic, resolve_plan_corpus(ReviewProfile.from_dict(plan), None, True)
        )

    def test_inline_custom_plan_with_explicit_corpus(self) -> None:
        corpus = self.root / "corpus.json"
        paper = {
            "citation_key": "lee2025", "title": "Cool roofs", "authors": ["A. Lee"],
            "year": 2025, "venue": "Urban Studies", "url": "https://example.org/roofs",
            "category": "Field studies", "contribution": "Compared roof coatings.",
            "evidence": "Temperature measurements", "tags": ["roofs"],
        }
        corpus.write_text(json.dumps([paper]), encoding="utf-8")
        plan = ResearchPlanner().plan(self.topic, "custom")
        self.invoke(
            "start", "--topic", self.topic, "--corpus", str(corpus),
            "--plan-json=" + json.dumps(plan.to_dict()), "--approve-plan",
        )
        self.assertEqual(self.build.call_args.kwargs["review_profile"], plan)
        self.build.return_value.start.assert_called_once_with(self.topic, corpus)

    def test_missing_or_ambiguous_consent_cannot_start_a_run(self) -> None:
        raw = json.dumps(ResearchPlanner().plan(self.topic).to_dict())
        self.file.write_text(raw, encoding="utf-8")
        for options in (
            ("--plan", str(self.file)),
            ("--plan-json", raw),
            ("--plan-json", ""),
            ("--plan-json", raw, "--approve"),
            ("--approve-plan",),
            ("--plan", str(self.file), "--plan-json", raw, "--approve-plan"),
            ("--plan-json", raw, "--plan-json", raw, "--approve-plan"),
        ):
            with self.subTest(options=options):
                self.invoke("start", "--topic", self.topic, "--discover", *options, expected=2)
        self.build.assert_not_called()
        self.assertFalse(self.db.exists())

    def test_invalid_or_conflicting_plan_fails_before_start(self) -> None:
        plan = ResearchPlanner().plan(self.topic).to_dict()
        inline = ("--plan-json", json.dumps(plan))
        for options in (
            ("--plan", str(self.file), "--discover"),
            ("--plan-json", "{", "--discover"),
            ("--plan-json", "null", "--discover"),
            ("--plan-json", json.dumps(dict(plan, topic="Different topic")), "--discover"),
            ("--plan-json", json.dumps(dict(plan, queries=[])), "--discover"),
            ("--plan-json", json.dumps(dict(plan, version=2)), "--discover"),
            (*inline, "--discover", "--query", "different query"),
            (*inline, "--corpus", str(cli._default_corpus_path()), "--discover"),
            inline,
        ):
            with self.subTest(options=options):
                error = self.invoke(
                    "start", "--topic", self.topic, "--approve-plan", *options, expected=2
                )
                self.assertEqual(json.loads(error)["error"], "invalid_request")
        self.build.assert_not_called()
        self.assertFalse(self.db.exists())

    def test_legacy_queries_and_explicit_memory_use_default_seed(self) -> None:
        start = ("start", "--topic", self.topic)
        self.invoke(*start, "--query", "legacy query")
        self.assertIsNone(self.build.call_args.kwargs["review_profile"])
        self.assertEqual(self.build.call_args.kwargs["query_texts"], ("legacy query",))
        self.build.return_value.start.assert_called_once_with(self.topic, cli._default_corpus_path())
        plan = ResearchPlanner().plan(self.topic, "memory")
        self.invoke(*start, "--plan-json", json.dumps(plan.to_dict()), "--approve-plan")
        self.assertEqual(self.build.call_args.kwargs["review_profile"], plan)
        self.build.return_value.start.assert_called_with(self.topic, cli._default_corpus_path())

    def test_resume_uses_stored_edits_or_legacy_none(self) -> None:
        store = SQLiteWorkflowStore(self.db)
        store.initialize()
        artifacts = LocalArtifactStore(self.artifacts)
        edited = ResearchPlanner().plan(self.topic).to_dict()
        edited["questions"] = ["Which coatings were tested?"]
        for plan in (ReviewProfile.from_dict(edited), None):
            with self.subTest(plan=plan):
                run = ResearchRun.create(self.topic)
                store.create_run(run)
                config = {} if plan is None else {
                    "research_plan": plan.to_dict(),
                    "plan_sha256": plan.fingerprint,
                }
                artifacts.write_json(
                    run.run_id, "inputs/research_request.json",
                    {"topic": self.topic, "runtime_config": config},
                )
                self.invoke("resume", run.run_id)
                self.assertEqual(self.build.call_args.kwargs["review_profile"], plan)
                self.build.return_value.resume.assert_called_with(run.run_id)

    def test_resume_rejects_changed_plan(self) -> None:
        store = SQLiteWorkflowStore(self.db)
        store.initialize()
        store.create_run(self.run_record)
        plan = ResearchPlanner().plan(self.topic)
        config = {
            "research_plan": dict(plan.to_dict(), queries=["changed"]),
            "plan_sha256": plan.fingerprint,
        }
        LocalArtifactStore(self.artifacts).write_json(
            self.run_record.run_id, "inputs/research_request.json",
            {"topic": self.topic, "runtime_config": config},
        )
        error = self.invoke("resume", self.run_record.run_id, expected=2)
        self.assertEqual(json.loads(error)["error"], "invalid_request")
        self.build.assert_not_called()
