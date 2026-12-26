from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from src.literature_review import cli, storage
from src.literature_review.models import ResearchRun, StageCheckpoint, WorkflowStage
from src.literature_review.storage import sqlite


class ModularCommandTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.store = storage.SQLiteWorkflowStore(root / "workflow.db")
        self.store.initialize()
        self.artifacts = root / "artifacts"
        self.run = ResearchRun.create("Review")
        self.store.create_run(self.run)
        engine = patch.object(cli, "build_engine")
        self.build = engine.start()
        self.addCleanup(engine.stop)
        self.build.return_value.start.return_value = self.run
        self.build.return_value.resume.return_value = self.run

    def invoke(self, *arguments):
        output, errors = StringIO(), StringIO()
        with patch.dict(os.environ, {}, clear=True), redirect_stdout(output), redirect_stderr(errors):
            code = cli.main([
                "--db", str(self.store.path), "--artifacts", str(self.artifacts), *arguments,
            ])
        self.assertEqual((output if code else errors).getvalue(), "")
        return code, json.loads((errors if code else output).getvalue())

    def save_request(self, **config):
        storage.LocalArtifactStore(self.artifacts).write_json(
            self.run.run_id, "inputs/research_request.json", {"runtime_config": config}
        )

    def test_start_preserves_default_engine_contract(self):
        self.assertEqual(self.invoke("start", "--topic", self.run.topic), (0, self.run.to_dict()))
        self.build.assert_called_once()
        self.assertEqual(self.build.call_args.kwargs, {
            "discovery_enabled": False, "full_text_enabled": False,
            "providers": ("arxiv", "semantic_scholar"), "max_results": 10,
            "query_texts": (), "review_profile": None,
        })
        self.build.return_value.start.assert_called_once_with(
            self.run.topic, cli._default_corpus_path()
        )

    def test_resume_legacy_full_text_request(self):
        self.save_request(full_text_enabled=True, discovery_query_texts=["old query"])
        self.assertEqual(self.invoke("resume", self.run.run_id), (0, self.run.to_dict()))
        self.assertEqual(self.build.call_args.kwargs, {
            "discovery_enabled": False, "full_text_enabled": True,
            "providers": ("arxiv", "semantic_scholar"), "max_results": 10,
            "query_texts": ("old query",), "review_profile": None,
            "verification_mode": "deterministic",
        })
        self.build.return_value.resume.assert_called_once_with(self.run.run_id)

    def test_start_ocr_is_opt_in_with_an_english_default(self):
        start = ("start", "--topic", self.run.topic, "--full-text")
        self.assertEqual(self.invoke(*start)[0], 0)
        self.assertNotIn("ocr_language", self.build.call_args.kwargs)
        for language in (None, "eng", "chi_sim", "eng+chi_sim"):
            with self.subTest(language=language):
                options = [] if language is None else ["--ocr-language", language]
                self.assertEqual(self.invoke(*start, "--ocr", *options)[0], 0)
                settings = self.build.call_args.kwargs
                self.assertTrue(settings["full_text_enabled"])
                self.assertEqual(settings["ocr_language"], language or "eng")
                self.assertNotIn("ocr", settings)

    def test_invalid_ocr_options_rejected_before_opening_store(self):
        with patch.object(cli, "SQLiteWorkflowStore") as store:
            for options, required in (
                (("--ocr",), "--full-text"),
                (("--full-text", "--ocr-language", "eng"), "--ocr"),
                (("--ocr-language", "chi_sim"), "--ocr"),
            ):
                with self.subTest(options=options):
                    code, error = self.invoke("start", "--topic", self.run.topic, *options)
                    self.assertEqual((code, error["error"]), (2, "invalid_request"))
                    self.assertIn("requires " + required, error["message"])
            with self.assertRaises(SystemExit) as invalid:
                self.invoke(
                    "start", "--topic", self.run.topic, "--full-text",
                    "--ocr", "--ocr-language", "fra",
                )
            self.assertEqual(invalid.exception.code, 2)
            store.assert_not_called()
        self.build.assert_not_called()

    def test_resume_restores_language_after_rejecting_invalid_settings(self):
        for enabled, language in ((False, "eng"), (True, "unknown")):
            self.save_request(full_text_enabled=enabled, ocr_language=language)
            code, error = self.invoke("resume", self.run.run_id)
            self.assertEqual((code, error["error"]), (2, "invalid_request"))
        self.build.assert_not_called()
        self.save_request(full_text_enabled=True, ocr_language="eng+chi_sim")
        self.assertEqual(self.invoke("resume", self.run.run_id)[0], 0)
        self.assertEqual(self.build.call_args.kwargs["ocr_language"], "eng+chi_sim")
        self.assertEqual(self.build.call_args.kwargs["verification_mode"], "deterministic")

    def test_store_queries_and_missing_run_error(self):
        self.assertEqual(self.invoke("list"), (0, [self.run.to_dict()]))
        self.assertEqual(self.invoke("claims", self.run.run_id), (0, []))
        self.assertEqual(self.invoke("status", "missing"), (
            2, {"error": "run_not_found", "run_id": "missing"},
        ))
        self.build.assert_not_called()

    def test_run_creation_rollback_and_checkpoint_survive_reopen(self):
        def fail_request():
            raise ValueError("no request")

        other = ResearchRun.create("Other")
        with self.assertRaisesRegex(ValueError, "no request"):
            self.store.create_run_with_event(other, fail_request)
        checkpoint = StageCheckpoint(
            self.run.run_id, WorkflowStage.PLANNING, "a" * 64, {},
            "completed", self.run.created_at, WorkflowStage.DRAFTING,
        )
        self.store.put_checkpoint(checkpoint)
        reopened = sqlite.SQLiteWorkflowStore(self.store.path)
        reopened.initialize()
        self.assertIs(sqlite.RunNotFoundError, storage.RunNotFoundError)
        with self.assertRaises(storage.RunNotFoundError):
            reopened.get_run(other.run_id)
        self.assertEqual(reopened.get_checkpoint(self.run.run_id, checkpoint.stage), checkpoint)
