from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from io import StringIO
import json
import os
from pathlib import Path
import shlex
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from src.literature_review import cli
from src.literature_review.documents import DocumentRecord, EvidenceChunk
from src.literature_review.job_state import WorkflowJob
from src.literature_review.models import ResearchRun, RunStatus, WorkflowStage
from src.literature_review.storage import LocalArtifactStore, SQLiteWorkflowStore
from src.literature_review.verification import (
    AtomicClaim, ClaimType, ClaimVerification, VerificationStatus,
)
from src.literature_review.verification.settings import VerificationSettings
from src.literature_review.workbench.jobs import StartRunRequest, WorkflowJobManager
from src.literature_review.workbench.server import WorkbenchRequestHandler
from src.literature_review.workbench.service import WorkbenchService
from tests.test_workbench_jobs import FakeEngine, ManualExecutor


class VerificationInterfaces(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        environment = patch.dict(os.environ, {}, clear=True)
        environment.start()
        self.addCleanup(environment.stop)
        root = Path(temp.name)
        self.artifacts = root / "artifacts"
        self.store = SQLiteWorkflowStore(root / "store.db")
        self.store.initialize()
        self.run = replace(
            ResearchRun.create("Verification"),
            status=RunStatus.WAITING,
            current_stage=WorkflowStage.AWAITING_EVIDENCE_REVIEW,
        )
        self.store.create_run(self.run)
        self.run_id = self.run.run_id
        self.service = WorkbenchService(self.store, artifact_root=self.artifacts)
        self.handler = WorkbenchRequestHandler.__new__(WorkbenchRequestHandler)
        self.handler.server = SimpleNamespace(
            workbench_service=self.service, job_manager=Mock(),
            default_corpus_path=str(cli._default_corpus_path()),
        )
        self.body = {
            "topic": self.run.topic, "corpus_path": "", "discover": False,
            "providers": ["arxiv"], "max_results": 5, "full_text": True,
        }

    def invoke(self, *args):
        output, errors = StringIO(), StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            code = cli.main([
                "--db", str(self.store.path), "--artifacts", str(self.artifacts), *args
            ])
        return code, json.loads((errors if code else output).getvalue())

    def manager(self):
        self.executor = ManualExecutor()
        self.builder = Mock(return_value=FakeEngine(self.run))
        manager = WorkflowJobManager(
            self.store, self.artifacts, executor=self.executor,
            provider_options=({"id": "arxiv"},), engine_builder=self.builder,
        )
        self.addCleanup(manager.shutdown)
        self.handler.server.job_manager = manager
        return manager

    def credentials(self):
        os.environ.update({
            "SEMANTIC_VERIFIER_AGENT_API_KEY": "fake-secret",
            "SEMANTIC_VERIFIER_AGENT_API_BASE_URL": "https://example.test/v1",
            "SEMANTIC_VERIFIER_AGENT_MODEL": "test-model",
        })

    def stored_mode(self, mode):
        config = {"full_text_enabled": True}
        if mode is not None:
            config["verification"] = {"mode": mode, "top_k": 3}
        LocalArtifactStore(self.artifacts).write_json(
            self.run_id, "inputs/research_request.json", {"runtime_config": config}
        )

    def test_invalid_mode_or_missing_credentials_rejected_before_admission(self):
        for options in (
            {"verification_mode": None}, {"verification_mode": 1},
            {"verification_mode": "bad"}, {"verification_mode": "hybrid"},
            {"verification_mode": "hybrid_adjudication", "full_text": False},
        ):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.handler._start_run({**self.body, **options})
        os.environ["CLAIM_VERIFICATION_MODE"] = "hybrid"
        with self.assertRaises(ValueError):
            self.handler._start_run(self.body)
        self.handler.server.job_manager.submit_start.assert_not_called()
        with patch.object(cli, "build_engine") as build:
            for args in (("--verification-mode", "hybrid"), ("--full-text",)):
                self.assertEqual(self.invoke("start", "--topic", "Study", *args)[0], 2)
            build.assert_not_called()

    def test_start_pins_mode_from_environment_and_cli_can_override(self):
        self.credentials()
        os.environ["CLAIM_VERIFICATION_MODE"] = "hybrid_adjudication"
        self.manager()
        accepted = self.handler._start_run(self.body)
        job = self.store.list_jobs()[0]
        self.assertEqual(job.request["verification_mode"], "hybrid_adjudication")
        self.assertEqual(
            job.request["verification_pin"], VerificationSettings.from_env(os.environ).public_pin()
        )
        self.assertNotIn("fake-secret", str(job))
        self.assertNotIn("example.test", str(job))
        tokens = shlex.split(accepted["equivalent_command"])
        self.assertIn("--verification-mode=hybrid_adjudication", tokens)
        os.environ["CLAIM_VERIFICATION_MODE"] = "deterministic"
        os.environ["SEMANTIC_VERIFIER_AGENT_API_KEY"] = "rotated"
        self.executor.run_next()
        self.assertEqual(self.builder.call_args.kwargs["verification_mode"], "hybrid_adjudication")
        with patch.object(cli, "build_engine", return_value=FakeEngine(self.run)) as build:
            self.assertEqual(self.invoke(*tokens[tokens.index("start"):])[0], 0)
            self.assertEqual(build.call_args.kwargs["verification_mode"], "hybrid_adjudication")

    def test_settings_change_before_submission_rejected_synchronously(self):
        self.credentials()
        manager = self.manager()
        request = StartRunRequest(
            topic="Study", corpus_path=cli._default_corpus_path(), providers=("arxiv",),
            full_text_enabled=True, verification_mode="hybrid",
        )
        os.environ["SEMANTIC_VERIFIER_AGENT_API_BASE_URL"] = "https://other.test"
        with self.assertRaisesRegex(ValueError, "original verification"):
            manager.submit_start(request)
        self.assertFalse(self.store.list_jobs())
        self.assertFalse(self.executor.tasks)

    def test_queued_start_checks_role_settings_before_engine_build(self):
        self.credentials()
        manager = self.manager()
        for changes in (
            {"SEMANTIC_VERIFIER_AGENT_API_BASE_URL": "https://other.test"},
            {"CONSISTENCY_REVIEWER_AGENT_MODEL": "other"},
            {"EVIDENCE_TOP_K": "5"},
        ):
            with self.subTest(changes=changes):
                job = self.handler._start_run({**self.body, "verification_mode": "hybrid_adjudication"})
                with patch.dict(os.environ, changes), self.assertLogs(
                    "src.literature_review.workbench.jobs", "ERROR"
                ):
                    self.executor.run_next()
                self.assertEqual(manager.get_job(job["job_id"])["status"], "failed")
                self.builder.assert_not_called()

    def test_built_engine_cannot_start_with_different_verification_settings(self):
        self.credentials()
        self.manager()
        self.handler._start_run({**self.body, "verification_mode": "hybrid"})
        engine = self.builder.return_value
        engine.runtime_config = {"verification": VerificationSettings().public_dict()}
        with self.assertLogs("src.literature_review.workbench.jobs", "ERROR"):
            self.executor.run_next()
        self.assertFalse(engine.calls)
        self.assertEqual(self.store.list_jobs()[0].status, "failed")

    def test_recovery_rejects_changed_or_missing_hybrid_pin(self):
        self.credentials()
        manager = self.manager()
        self.handler._start_run({**self.body, "verification_mode": "hybrid"})
        queued, = self.store.list_jobs()
        # Release the original reservation and replay the pre-execution snapshot.
        self.executor.run_next()
        manager.shutdown()
        self.store.put_job(queued)
        unpinned = dict(queued.request)
        del unpinned["verification_pin"]
        unpinned["prepared_run_id"] = ResearchRun.create("Study").run_id
        self.store.put_job(replace(queued, job_id="job_unpinned", request=unpinned))
        with patch.dict(os.environ, {"SEMANTIC_VERIFIER_AGENT_API_BASE_URL": "https://other.test"}):
            with self.assertLogs("src.literature_review.workbench.jobs", "WARNING"):
                restarted = self.manager()
            self.assertFalse(self.executor.tasks)
            self.assertTrue(all(job.status == "interrupted" for job in self.store.list_jobs()))
            restarted.shutdown()
        os.environ["SEMANTIC_VERIFIER_AGENT_API_KEY"] = "rotated"
        with self.assertLogs("src.literature_review.workbench.jobs", "WARNING"):
            recovered = self.manager()
        self.assertEqual(len(self.executor.tasks), 1)
        self.executor.run_next()
        self.assertEqual(recovered.get_job(queued.job_id)["status"], "succeeded")
        self.assertEqual(recovered.get_job("job_unpinned")["status"], "interrupted")

    def test_recovered_start_rechecks_prompt_before_dispatch(self):
        self.credentials()
        manager = self.manager()
        self.handler._start_run({**self.body, "verification_mode": "hybrid"})
        queued, = self.store.list_jobs()
        self.executor.run_next()
        manager.shutdown()
        self.store.put_job(queued)
        restarted = self.manager()
        self.assertEqual(len(self.executor.tasks), 1)
        with patch("src.literature_review.verification.settings.load_prompt", return_value="changed"):
            with self.assertLogs("src.literature_review.workbench.jobs", "ERROR"):
                self.executor.run_next()
        self.builder.assert_not_called()
        self.assertEqual(restarted.get_job(queued.job_id)["status"], "failed")

    def test_non_full_text_ignores_environment_and_preserves_payload(self):
        os.environ["CLAIM_VERIFICATION_MODE"] = "hybrid"
        self.manager()
        result = self.handler._start_run({**self.body, "full_text": False})
        self.assertNotIn("--verification-mode", result["equivalent_command"])
        self.assertNotIn("verification_mode", self.store.list_jobs()[0].request)
        self.executor.run_next()
        self.assertNotIn("verification_mode", self.builder.call_args.kwargs)

    def test_explicit_deterministic_overrides_hybrid_without_credentials(self):
        os.environ["CLAIM_VERIFICATION_MODE"] = "hybrid"
        self.manager()
        result = self.handler._start_run({**self.body, "verification_mode": "deterministic"})
        self.assertIn("--verification-mode=deterministic", result["equivalent_command"])
        self.executor.run_next()
        self.assertEqual(self.builder.call_args.kwargs["verification_mode"], "deterministic")

    def test_missing_resume_credentials_do_not_hide_history_or_queue_job(self):
        self.stored_mode("hybrid")
        manager = self.manager()
        with self.assertRaises(ValueError):
            manager.submit_resume(self.run_id)
        self.assertEqual(manager.list_jobs(), [])
        evidence = self.service.get_run_detail(self.run_id)["evidence"]
        self.assertEqual(evidence["verification_mode"], "hybrid")
        self.assertEqual(evidence["metrics"]["total"], 0)
        self.credentials()
        manager.submit_resume(self.run_id)
        self.executor.run_next()
        self.assertEqual(self.builder.call_args.kwargs["verification_mode"], "hybrid")

    def test_malformed_durable_mode_does_not_enable_hybrid_on_restart(self):
        self.credentials()
        os.environ["CLAIM_VERIFICATION_MODE"] = "hybrid"
        self.store.put_job(WorkflowJob(
            job_id="job_invalid_mode", kind="start", status="queued",
            equivalent_command="review start", request={
                "topic": "Study", "corpus_path": str(cli._default_corpus_path()),
                "discovery_enabled": False, "full_text_enabled": True,
                "verification_mode": None, "providers": ["arxiv"], "max_results": 5,
                "prepared_run_id": ResearchRun.create("Study").run_id,
            },
        ))
        with self.assertLogs("src.literature_review.workbench.jobs", "WARNING"):
            self.manager()
        self.assertFalse(self.executor.tasks)
        self.assertEqual(self.store.list_jobs()[0].status, "interrupted")

    def test_durable_start_replay_preserves_hybrid_and_legacy_defaults(self):
        self.credentials()
        os.environ["CLAIM_VERIFICATION_MODE"] = "hybrid_adjudication"
        for index, mode in enumerate(("hybrid", None)):
            request = {
                "topic": "Study", "corpus_path": str(cli._default_corpus_path()),
                "discovery_enabled": False, "full_text_enabled": True,
                "providers": ["arxiv"], "max_results": 5,
                "prepared_run_id": ResearchRun.create("Study").run_id,
            }
            if mode:
                request["verification_mode"] = mode
                request["verification_pin"] = VerificationSettings.from_env(os.environ, mode).public_pin()
            self.store.put_job(WorkflowJob(
                job_id=f"job_replay_{index}", kind="start", status="queued",
                equivalent_command="review start", request=request,
            ))
        self.manager()
        self.executor.run_next()
        self.executor.run_next()
        self.assertCountEqual(
            [call.kwargs["verification_mode"] for call in self.builder.call_args_list],
            ["hybrid", "deterministic"],
        )

    def test_resume_uses_saved_mode_even_when_environment_changes(self):
        self.credentials()
        os.environ["CLAIM_VERIFICATION_MODE"] = "hybrid_adjudication"
        manager = self.manager()
        for mode in ("hybrid", None):
            self.stored_mode(mode)
            manager.submit_resume(self.run_id)
            self.executor.run_next()
            expected = mode or "deterministic"
            self.assertEqual(self.builder.call_args.kwargs["verification_mode"], expected)
            with patch.object(cli, "build_engine", return_value=FakeEngine(self.run)) as build:
                self.assertEqual(self.invoke("resume", self.run_id)[0], 0)
                self.assertEqual(build.call_args.kwargs["verification_mode"], expected)

    def claim(self, version=1):
        claim = AtomicClaim.create(
            run_id=self.run_id, draft_version=version, text="Accuracy rose.",
            original_text="Speed fell, but accuracy rose.", clause_index=1,
            claim_type=ClaimType.FACTUAL, citation_keys=("study",),
            section="Results", paragraph_index=0, sentence_index=0, requires_citation=True,
        )
        self.store.replace_claims(self.run_id, version, (claim,))
        return claim

    def verdict(self, claim, status, fingerprint="a", **changes):
        result = ClaimVerification.create(**{
            "run_id": self.run_id, "claim_id": claim.claim_id, "citation_key": "study",
            "status": status, "evidence_chunk_ids": (), "evidence_pages": (),
            "reason": "Test verdict", "confidence": 1.0, "verifier": "deterministic",
            "blocking": True, "fingerprint": fingerprint * 64, **changes,
        })
        self.store.replace_claim_verifications(self.run_id, (claim.claim_id,), (result,))
        return result

    def decide(self, claim, action, **options):
        return self.handler._run_action(self.run_id, "evidence-decision", {
            "claim_id": claim.claim_id, "action": action, "reason": "Reviewed.", **options,
        })[1]

    def test_stale_fingerprints_after_replacement_and_old_draft_are_rejected(self):
        claim = self.claim()
        old = self.verdict(claim, VerificationStatus.FULL_TEXT_UNAVAILABLE)
        current = self.verdict(claim, VerificationStatus.NOT_FOUND, "b")
        for invalid in (None, current.fingerprint, [5], [], [old.fingerprint]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.decide(claim, "require_revision", verification_fingerprints=invalid)
        args = ("evidence-decide", self.run_id, claim.claim_id,
                "--action=require_revision", "--reason=Review")
        self.assertEqual(self.invoke(*args, "--verification-fingerprint", old.fingerprint)[0], 2)
        self.claim(version=2)
        with self.assertRaisesRegex(ValueError, "latest"):
            self.decide(claim, "require_revision")
        self.assertEqual(self.invoke(*args)[0], 2)
        self.assertEqual(self.store.list_evidence_review_decisions(self.run_id), [])

    def test_search_checks_budget_and_waits_for_explicit_resume(self):
        claim = self.claim()
        result = self.verdict(claim, VerificationStatus.PARTIALLY_SUPPORTED)
        with self.assertRaises(ValueError):
            self.decide(claim, "request_search")
        self.store.append_event(self.run_id, "run_created", {
            "research_budget": {"mode": "manual", "max_rounds": 1}
        })
        with self.assertRaises(ValueError):
            self.decide(claim, "acknowledge_conflict")
        response = self.decide(
            claim, "request_search", verification_fingerprints=[result.fingerprint]
        )
        self.assertEqual(response["decision"]["action"], "request_search")
        self.assertIn(f"--verification-fingerprint={result.fingerprint}", response["equivalent_command"])
        self.assertEqual(self.store.get_run(self.run_id).status, RunStatus.WAITING)
        self.assertEqual(self.store.list_jobs(), [])
        self.store.append_event(self.run_id, "research_proposed", {
            "plan_id": "one", "round": 1, "queries": ["accuracy"],
            "gaps": [{"kind": "evidence", "area": "accuracy"}],
        })
        with self.assertRaises(ValueError):
            self.decide(claim, "request_search")

    def test_revision_limit_is_enforced_for_workbench_and_cli(self):
        claim = self.claim()
        self.verdict(claim, VerificationStatus.NOT_FOUND)
        self.store.update_run(replace(self.run, revision_count=2))
        with self.assertRaisesRegex(ValueError, "revision limit"):
            self.decide(claim, "require_revision")
        code, error = self.invoke(
            "evidence-decide", self.run_id, claim.claim_id,
            "--action=require_revision", "--reason=Review",
        )
        self.assertEqual(code, 2)
        self.assertIn("revision limit", error["message"])
        self.assertEqual(self.store.list_evidence_review_decisions(self.run_id), [])

    def test_consumed_decisions_remain_in_history_only(self):
        claim = self.claim()
        self.verdict(claim, VerificationStatus.NOT_FOUND)
        self.store.update_run(replace(self.run, revision_count=1))
        self.store.append_event(self.run_id, "run_created", {
            "research_budget": {"mode": "manual", "max_rounds": 1}
        })
        for index, action in enumerate(("require_revision", "request_search"), start=1):
            with self.subTest(action=action):
                response = self.decide(claim, action)
                decision = response["decision"]
                self.assertEqual(response["evidence"]["claims"][0]["decision"], decision)
                self.store.append_event(self.run_id, "stage_transition", {
                    "consumed_evidence_decisions": [decision["decision_id"]]
                })
                row = self.service.get_run_detail(self.run_id)["evidence"]["claims"][0]
                self.assertIsNone(row["decision"])
                self.assertEqual(len(row["decision_history"]), index)
                self.assertIn(decision, row["decision_history"])

    def test_cli_conflict_requires_supported_blocker_and_current_fingerprint(self):
        claim = self.claim()
        args = ("evidence-decide", self.run_id, claim.claim_id,
                "--action=acknowledge_conflict", "--reason=Reviewed")
        self.verdict(claim, VerificationStatus.SUPPORTED)
        self.assertEqual(self.invoke(*args)[0], 2)
        conflict = {
            "claim_id": claim.claim_id, "citation_key": "study",
            "kind": "direction", "reason": "Different conditions.",
        }
        verdict = self.verdict(
            claim, VerificationStatus.SUPPORTED, "b", audit={"conflicts": [conflict]}
        )
        self.assertEqual(self.invoke(*args)[0], 2)
        with self.assertRaisesRegex(ValueError, "fingerprints"):
            self.decide(claim, "acknowledge_conflict")
        code, decision = self.invoke(*args, "--verification-fingerprint", verdict.fingerprint)
        self.assertEqual(code, 0)
        self.assertEqual(decision["actor"], "human-cli")
        self.assertEqual(decision["verification_fingerprints"], [verdict.fingerprint])
        self.assertEqual(self.store.get_run(self.run_id).status, RunStatus.WAITING)

    def test_presenter_limits_audit_to_current_document_run_and_citation(self):
        self.stored_mode("hybrid")
        self.verdict(self.claim(), VerificationStatus.NOT_FOUND)
        claim = self.claim(version=2)
        doc = DocumentRecord.acquired(
            self.run_id, "study", "https://example.test/paper",
            relative_path="documents/study.pdf", sha256="c" * 64, byte_size=10,
            access_method="imported",
        )
        self.store.put_document(doc)
        good = EvidenceChunk.create(
            run_id=self.run_id, document_id=doc.document_id, document_sha256=doc.sha256,
            citation_key="study", section="Results", page_start=1, page_end=1,
            text="Accuracy rose.", char_start=0, char_end=14, settings_fingerprint="test",
        )
        chunks = [
            good,
            replace(good, chunk_id="chunk_" + "a" * 32, citation_key="other"),
            replace(good, chunk_id="chunk_" + "b" * 32, document_id="doc_" + "d" * 32),
            replace(good, chunk_id="chunk_" + "c" * 32, run_id=ResearchRun.create("Other").run_id),
        ]
        quotes = [{"chunk_id": item.chunk_id, "text": item.text} for item in chunks]
        quotes.append({"chunk_id": good.chunk_id, "text": "<b>fabricated</b>"})
        self.verdict(
            claim, VerificationStatus.SUPPORTED, blocking=False,
            evidence_chunk_ids=tuple(item.chunk_id for item in chunks),
            evidence_pages=(1, 2), audit={"quotes": quotes, "adjudication_quotes": quotes},
        )
        with patch.object(self.store, "list_evidence_chunks", return_value=chunks):
            evidence = self.service.get_run_detail(self.run_id)["evidence"]
        self.assertEqual(evidence["verification_mode"], "hybrid")
        self.assertEqual(evidence["metrics"], {
            "total": 1, "supported": 1, "coverage": 1.0,
            "status_counts": {"supported": 1}, "conflict_count": 0,
        })
        row, = evidence["claims"]
        self.assertEqual(row["original_text"], claim.original_text)
        self.assertEqual(row["clause_index"], 1)
        verdict, = row["verifications"]
        self.assertEqual(verdict["evidence_chunk_ids"], [good.chunk_id])
        self.assertEqual(verdict["evidence_pages"], [1])
        self.assertEqual(verdict["evidence"], [good.to_dict()])
        self.assertEqual(verdict["audit"]["quotes"], quotes[:1])
        self.assertEqual(verdict["audit"]["adjudication_quotes"], quotes[:1])
