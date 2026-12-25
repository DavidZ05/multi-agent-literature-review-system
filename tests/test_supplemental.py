from dataclasses import dataclass, replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from src.literature_review.discovery.approval import ApprovalService
from src.literature_review.discovery.deduplication import deduplicate_papers
from src.literature_review.discovery.service import AllProvidersFailedError
from src.literature_review.discovery.supplemental import run_supplemental
from src.literature_review.models import (
    CandidateStatus,
    ProviderPaper,
    ProviderSearchResult,
    ResearchRun,
    RunStatus,
    WorkflowStage,
)
from src.literature_review.storage import LocalArtifactStore, SQLiteWorkflowStore


PLAN = "ab" * 32


def paper(key, provider="fixture"):
    return ProviderPaper(
        provider=provider,
        provider_id=key,
        title=key,
        authors=("Ada Author",),
        year=2025,
        venue=None,
        abstract=None,
        doi=f"10.1000/{key}",
        arxiv_id=None,
        semantic_scholar_id=None,
        source_url=f"https://example.test/{key}",
        open_access_pdf_url=None,
    )


class Fixture:
    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def search(self, query):
        self.calls.append((query.text, query.max_results))
        response = self.responses[query.text]
        if isinstance(response, BaseException):
            raise response
        return ProviderSearchResult(
            query.provider, query.query_id, "https://example.test/?secret",
            tuple(response), b"secret", {"authorization": "secret"},
        )


class SupplementalTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = SQLiteWorkflowStore(self.root / "workflow.db")
        self.store.initialize()
        self.artifacts = LocalArtifactStore(self.root / "artifacts")
        self.run_record = replace(
            ResearchRun.create("Memory evaluation"),
            current_stage=WorkflowStage.SUPPLEMENTAL_DISCOVERY,
        )
        self.run_id = self.run_record.run_id
        self.store.create_run(self.run_record)
        self.provider = Fixture({"memory": [paper("alpha")]})

    def discover(self, **changes):
        options = dict(
            run=self.run_record,
            artifact_store=self.artifacts,
            workflow_store=self.store,
            providers={"fixture": self.provider},
            profile=None,
            plan_id=PLAN,
            queries=["memory"],
            max_results=2,
            cancellation_check=lambda: False,
        )
        return run_supplemental(**{**options, **changes})

    def events(self, name):
        return [
            event.payload for event in self.store.list_events(self.run_id)
            if event.event_type == name
        ]

    def test_invalid_inputs_do_not_dispatch_or_fall_back_to_topic(self):
        for changes in (
            {"plan_id": "../" + PLAN}, {"plan_id": "a" * 63}, {"plan_id": "z" * 64},
            {"plan_id": None}, {"queries": []}, {"queries": ["  "]},
            {"queries": ["x" * 301]}, {"queries": ["x\0"]}, {"queries": [False]},
            {"queries": list("abcdefghi")}, {"queries": "memory"},
            {"max_results": 0}, {"max_results": 51}, {"max_results": True},
            {"max_results": 2.0}, {"providers": {"../bad": self.provider}},
            {"cancellation_check": None},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.discover(**changes)
        with self.assertRaises(AllProvidersFailedError):
            self.discover(providers={})
        self.assertFalse(self.provider.calls)
        self.assertFalse(self.store.list_events(self.run_id))

    def test_bounds_each_pair_and_deduplicates_without_approving(self):
        extra = paper("overflow")
        self.provider.responses = {
            "memory": [paper("alpha"), extra],
            "eval": [paper("beta"), extra],
        }
        other = Fixture({
            "memory": [paper("alpha", "other"), extra],
            "eval": [paper("gamma", "other"), extra],
        })
        outcome = self.discover(
            providers={"fixture": self.provider, "other": other},
            queries=["  memory ", "MEMORY", "eval"],
            max_results=1,
        )
        for provider in (self.provider, other):
            self.assertEqual(provider.calls, [("memory", 1), ("eval", 1)])
        self.assertEqual(outcome.attempt.raw_result_count, 4)
        self.assertEqual(outcome.attempt.new_candidate_count, 3)
        self.assertEqual({c.title for c in outcome.candidates}, {"alpha", "beta", "gamma"})
        self.assertTrue(all(c.status == CandidateStatus.PENDING for c in outcome.candidates))
        self.assertFalse(self.store.list_corpus_decisions(self.run_id))
        self.assertNotIn("discovery/candidates.json", outcome.output_artifacts)
        self.assertNotIn("secret", str(outcome.output_artifacts))
        for payload in self.events("query_completed"):
            self.assertEqual(payload["plan_id"], PLAN)
            stored = self.artifacts.read_json(self.run_id, payload["response_path"])
            self.assertEqual(len(stored), 1)
            self.assertNotIn("secret", str(stored))

    def test_journal_only_stores_public_paper_fields_and_replays_them(self):
        @dataclass(frozen=True)
        class PluginPaper(ProviderPaper):
            authorization: str = "private-plugin-field"

        original = paper("alpha")
        self.provider.responses["memory"] = [PluginPaper(**vars(original))]
        self.discover()
        path = self.events("query_completed")[0]["response_path"]
        self.assertEqual(self.artifacts.read_json(self.run_id, path), [original.to_dict()])
        self.discover()
        self.assertEqual(len(self.events("supplemental_query_reused")), 1)
        self.assertEqual(len(self.provider.calls), 1)

    def test_malformed_authors_fail_only_their_provider_and_are_not_replayed(self):
        bad = replace(paper("bad", "other"), authors=(",",))
        other = Fixture({"memory": [bad, bad]})
        providers = {"other": other, "fixture": self.provider}
        outcome = self.discover(providers=providers)
        self.assertEqual(outcome.failed_providers, ("other",))
        self.assertEqual([c.title for c in outcome.candidates], ["alpha"])
        self.assertEqual([e["provider"] for e in self.events("query_completed")], ["fixture"])
        self.discover(providers=providers)
        self.assertEqual(len(other.calls), 1)
        self.assertEqual(self.events("supplemental_query_skipped")[0]["reason"], "failed")

    def test_deduplication_ignores_empty_surname_tokens(self):
        original = paper("alpha")
        duplicate = replace(original, authors=("\uff0c", "Ada Author"))
        candidates, ambiguous = deduplicate_papers([original, duplicate])
        self.assertEqual(len(candidates), 1)
        self.assertFalse(ambiguous)

    def test_changed_ids_and_metadata_do_not_reset_prior_decisions(self):
        self.provider.responses["memory"] = [
            replace(paper("alpha"), doi=None, arxiv_id="2501.12345v1"),
            paper("beta"),
        ]
        approved, rejected = self.discover().candidates
        self.store.update_run(replace(
            self.run_record, status=RunStatus.WAITING,
            current_stage=WorkflowStage.AWAITING_CORPUS_APPROVAL,
        ))
        approval = ApprovalService(self.store)
        approval.approve(
            self.run_id, approved.candidate_id, reason="in scope",
            category="memory", contribution="evaluation", tags=("memory",),
        )
        approval.reject(self.run_id, rejected.candidate_id, reason="unrelated")
        self.store.update_run(self.run_record)
        before = self.store.list_candidates(self.run_id)
        decisions = self.store.list_corpus_decisions(self.run_id)
        self.provider.responses["memory"] = [
            replace(paper("changed"), arxiv_id="2501.12345v3"),
            replace(paper("beta"), abstract="changed"),
        ]
        with patch.object(self.store, "upsert_candidate") as upsert:
            self.assertFalse(self.discover(plan_id="c" * 64).candidates)
            upsert.assert_not_called()
        self.assertEqual(before, self.store.list_candidates(self.run_id))
        self.assertEqual(decisions, self.store.list_corpus_decisions(self.run_id))

    def test_resume_after_crash_reuses_completed_and_skips_uncertain_dispatch(self):
        self.provider.responses.update({"eval": KeyboardInterrupt(), "last": [paper("beta")]})
        queries = ["memory", "eval", "last"]
        with self.assertRaises(KeyboardInterrupt):
            self.discover(queries=queries)
        self.assertEqual(len(self.events("query_started")), 2)
        self.assertFalse(self.store.list_candidates(self.run_id))
        self.store = SQLiteWorkflowStore(self.root / "workflow.db")
        self.artifacts = LocalArtifactStore(self.root / "artifacts")
        outcome = self.discover(queries=[" MEMORY ", "eval", "last"], plan_id=PLAN.upper())
        self.assertEqual(self.provider.calls, [("memory", 2), ("eval", 2), ("last", 2)])
        self.assertEqual(len(self.store.list_search_queries(self.run_id)), 3)
        self.assertEqual(outcome.attempt.status, "partial")
        self.assertEqual({c.title for c in outcome.candidates}, {"alpha", "beta"})
        self.assertEqual(len(self.events("supplemental_query_reused")), 1)
        self.assertEqual(self.events("supplemental_query_skipped")[0]["reason"], "uncertain")

    def test_intent_write_failure_prevents_dispatch(self):
        append = self.store.append_event

        def unavailable(run_id, name, payload, stage):
            if name == "query_started":
                raise OSError("intent could not commit")
            return append(run_id, name, payload, stage)

        with patch.object(self.store, "append_event", side_effect=unavailable):
            with self.assertRaises(OSError):
                self.discover()
        self.assertFalse(self.provider.calls)
        self.assertEqual(len(self.discover().candidates), 1)
        self.assertEqual(len(self.provider.calls), 1)

    def test_racing_resume_only_first_committed_intent_dispatches(self):
        append = self.store.append_event

        def interleave(run_id, name, payload, stage):
            if name == "query_started":
                # A second worker wins after the first read an empty journal.
                self.discover(workflow_store=SQLiteWorkflowStore(self.root / "workflow.db"))
            return append(run_id, name, payload, stage)

        with patch.object(self.store, "append_event", side_effect=interleave):
            outcome = self.discover()
        self.assertFalse(outcome.candidates)
        self.assertEqual(len(self.provider.calls), 1)
        self.assertEqual(len(self.events("query_completed")), 1)
        self.assertEqual(len(self.events("supplemental_query_reused")), 1)

    def test_resume_after_partial_candidate_write_finishes_without_redispatch(self):
        self.provider.responses["memory"].append(paper("beta"))
        original = self.store.upsert_candidate

        def interrupt(run_id, candidate):
            original(run_id, candidate)
            raise KeyboardInterrupt

        with patch.object(self.store, "upsert_candidate", side_effect=interrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.discover()
        self.assertEqual([c.title for c in self.discover().candidates], ["beta"])
        self.assertFalse(self.discover().candidates)
        self.assertEqual(len(self.store.list_candidates(self.run_id)), 2)
        self.assertEqual(len(self.provider.calls), 1)

    def test_corrupt_response_cannot_inject_candidates_or_repeat_search(self):
        with patch.object(self.store, "upsert_candidate", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.discover()
        path = self.events("query_completed")[0]["response_path"]
        self.artifacts.write_json(self.run_id, path, [paper("forged").to_dict()])
        with self.assertRaises(AllProvidersFailedError):
            self.discover()
        self.assertFalse(self.store.list_candidates(self.run_id))
        self.assertEqual(len(self.provider.calls), 1)
        self.assertEqual(self.events("supplemental_query_skipped")[0]["reason"], "invalid_response")

    def test_failures_are_safe_and_not_retried_but_empty_results_succeed(self):
        self.provider.responses["memory"] = RuntimeError("secret")
        other = Fixture({"memory": [paper("wrong_provider")]})
        for _ in range(2):
            with self.assertRaisesRegex(AllProvidersFailedError, "all literature providers failed"):
                self.discover(providers={"fixture": self.provider, "other": other})
        self.assertEqual(len(self.provider.calls), 1)
        self.assertEqual(len(other.calls), 1)
        self.assertEqual(len(self.events("provider_failed")), 2)
        self.assertNotIn("secret", str(self.store.list_events(self.run_id)))
        self.provider.responses["memory"] = []
        outcome = self.discover(plan_id="d" * 64)
        self.assertEqual(outcome.attempt.status, "succeeded")
        self.assertFalse(outcome.candidates)

    def test_cancellation_prevents_next_dispatch(self):
        self.provider.responses["eval"] = [paper("beta")]
        outcome = self.discover(
            queries=["memory", "eval"], cancellation_check=lambda: bool(self.provider.calls)
        )
        self.assertTrue(outcome.cancelled)
        self.assertEqual(self.provider.calls, [("memory", 2)])
        self.assertEqual(len(self.events("query_started")), 1)
        self.discover(queries=["memory", "eval"])
        self.assertEqual(self.provider.calls, [("memory", 2), ("eval", 2)])


if __name__ == "__main__":
    unittest.main()
