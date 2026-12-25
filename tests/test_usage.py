from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from src.literature_review.api import APIClientError, OpenAIChatClient
from src.literature_review.config import AgentRuntimeConfig
from src.literature_review.models import ResearchRun, WorkflowEvent, WorkflowStage
from src.literature_review.observability import summarize_usage, track_agent, track_stage
from src.literature_review.storage import SQLiteWorkflowStore
from src.literature_review.workflow.agent_checkpoints import AgentCheckpoints
from src.literature_review.writing import WriterAgent
from tests.test_api_client import FakeOpener, FakeResponse, http_error, settings


PRICING = "LITERATURE_REVIEW_PRICING_JSON"
STAGE = WorkflowStage.DRAFTING


def response(usage, content='{"result":"private-response"}'):
    return FakeResponse({"choices": [{"message": {"content": content}}], "usage": usage})


def client(*outcomes):
    return OpenAIChatClient(opener=FakeOpener(list(outcomes)), sleeper=lambda _: None)


def complete(api):
    return api.complete_json(
        settings(), system_prompt="private-prompt", user_payload={"text": "private-text"}
    )


class UsageTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = SQLiteWorkflowStore(self.root / "test.db")
        self.store.initialize()
        run = ResearchRun.create("Usage")
        self.store.create_run(run)
        self.run_id = run.run_id
        self.enterContext(patch.dict("os.environ", {
            PRICING: '{"test-model":{"input":2.5,"output":10}}'
        }))

    def stage(self):
        return track_stage(self.store, self.run_id, STAGE)

    def events(self):
        return self.store.list_events(self.run_id)

    def usage(self):
        return summarize_usage(self.events())

    def test_panel_cost_is_visible_before_stage_exit_without_double_counting(self):
        api = client(http_error(429), response({"prompt_tokens": 100, "completion_tokens": 25}))
        writer = WriterAgent(AgentRuntimeConfig(
            backend="api", model="test-model", api_base_url="https://example.test",
            api_key="secret-key",
        ), api_client=api)
        with self.stage():
            with track_agent("writer"):
                writer.call_api("private-prompt", {"text": "private-text"})
            with track_agent("gap_analysis"):
                pass
            usage = self.usage()
            self.assertEqual(usage["calls"], 2)
            self.assertEqual(usage["retries"], 1)
            self.assertEqual(usage["failures"], 0)
            self.assertEqual(usage["input_tokens"], 100)
            self.assertEqual(usage["output_tokens"], 25)
            self.assertEqual(usage["cost_usd"], 0.0005)
            row, gap = usage["agents"]
            self.assertEqual(row["calls"], 1)
            self.assertEqual(row["cost_usd"], 0.0005)
            self.assertEqual(gap["cost_usd"], 0)
            self.assertEqual(gap["agent_id"], "gap_analysis")
        journal = json.dumps([e.to_dict() for e in self.events()])
        for secret in ("secret-key", "private-", "example.test", "test-model"):
            self.assertNotIn(secret, journal)
        self.assertEqual(sum(e.event_type == "api_usage" for e in self.events()), 1)

    def test_multiple_calls_and_invalid_model_output_preserve_billed_tokens(self):
        tokens = {"input_tokens": 40, "output_tokens": 10}
        with self.assertRaises(APIClientError), self.stage(), track_agent("evaluation_reflection"):
            complete(client(response(tokens)))
            complete(client(response(tokens, "private-invalid")))
        usage = self.usage()
        self.assertEqual(usage["calls"], 2)
        self.assertEqual(usage["failures"], 1)
        self.assertEqual(usage["input_tokens"], 80)
        self.assertEqual(usage["output_tokens"], 20)
        self.assertEqual(usage["cost_usd"], 0.0004)
        self.assertEqual(usage["agents"][0]["agent_id"], "evaluation_reflection")
        self.assertNotIn("private", json.dumps([e.to_dict() for e in self.events()]))

    def test_exhausted_retries_sanitized_and_unknown_cost(self):
        with self.assertRaises(APIClientError), self.stage():
            complete(client(http_error(503), http_error(429), http_error(503)))
        usage = self.usage()
        self.assertEqual(usage["calls"], 1)
        self.assertEqual(usage["failures"], 1)
        self.assertEqual(usage["retries"], 2)
        for key in ("cost_usd", "input_tokens", "output_tokens"):
            self.assertIsNone(usage[key])
        self.assertNotIn("secret-key", json.dumps([e.to_dict() for e in self.events()]))

    def test_retry_after_ambiguous_timeout_cannot_establish_total_cost(self):
        with self.stage():
            complete(client(TimeoutError(), response({"input_tokens": 4, "output_tokens": 2})))
        usage = self.usage()
        self.assertEqual(usage["retries"], 1)
        self.assertEqual(usage["failures"], 0)
        self.assertIsNone(usage["cost_usd"])
        self.assertIsNone(usage["input_tokens"])

    def test_malformed_api_journal_does_not_look_free(self):
        self.store.append_event(self.run_id, "api_usage", {"agent_id": "writer"}, STAGE)
        self.assertIsNone(self.usage()["cost_usd"])

    def test_legacy_agent_work_stays_unknown_after_measured_resume(self):
        for kind in ("agent_started", "agent_completed"):
            self.store.append_event(self.run_id, kind, {"agent_id": "writer"}, STAGE)
        legacy = self.usage()
        with self.stage(), track_agent("polish"):
            complete(client(response({"input_tokens": 40, "output_tokens": 10})))
        resumed = self.usage()
        for usage in (legacy, resumed):
            for key in ("input_tokens", "output_tokens", "cost_usd"):
                self.assertIsNone(usage[key])
        self.assertEqual(resumed["agents"][0]["cost_usd"], 0.0002)

    def test_legacy_stage_only_history_is_not_free(self):
        self.store.append_event(self.run_id, "agent_stage_completed", {"agent_stage": "writer"}, STAGE)
        self.assertIsNone(self.usage()["cost_usd"])

    def test_only_measured_agent_work_can_establish_zero_cost(self):
        writer = {"agent_id": "writer"}
        self.store.append_event(self.run_id, "agent_started", writer, STAGE)
        self.store.append_event(self.run_id, "run_interrupted", {}, STAGE)
        self.store.append_event(self.run_id, "agent_started", writer, STAGE)
        with self.stage(), track_agent("writer"):
            pass
        self.store.append_event(self.run_id, "agent_completed", writer, STAGE)
        events = self.events()
        self.assertIsNone(summarize_usage(events)["cost_usd"])
        self.assertEqual(summarize_usage(events[2:])["cost_usd"], 0)

    def test_crash_before_response_and_uninstrumented_client_are_not_free(self):
        with self.stage():
            complete(client(response({"prompt_tokens": 5, "completion_tokens": 5})))
            self.assertIsNone(summarize_usage(self.events()[:1])["cost_usd"])
            self.assertIsNotNone(self.usage()["cost_usd"])
            agent = WriterAgent(AgentRuntimeConfig(
                backend="api", model="test-model", api_base_url="https://example.test",
                api_key="secret-key",
            ), api_client=Mock())
            agent.call_api("private-prompt", {})
            self.assertIsNone(self.usage()["cost_usd"])
            self.assertIsNone(self.usage()["input_tokens"])
            self.assertEqual(self.usage()["calls"], 2)

    def test_pricing_errors_do_not_break_completion_or_claim_zero_cost(self):
        for table in ("", "{}", "[]", "null", "{", *(
            '{"test-model":{"input":' + value + ',"output":5}}'
            for value in ("true", "-1", "null", '"1"', "NaN", "Infinity", "1e999")
        )):
            with self.subTest(table=table), patch.dict("os.environ", {PRICING: table}), self.stage():
                complete(client(response({"prompt_tokens": 3, "completion_tokens": 5})))
                usage = summarize_usage(self.events()[-2:])
                self.assertIsNone(usage["cost_usd"])
                self.assertEqual(usage["input_tokens"], 3)

    def test_missing_and_malformed_usage_taint_only_unknown_measurements(self):
        for tokens in (None, [], {}, {"prompt_tokens": True}, {"prompt_tokens": 1.2},
                       {"prompt_tokens": -4}, {"prompt_tokens": "7"}, {"prompt_tokens": 2**100}):
            with self.subTest(tokens=tokens), self.stage():
                complete(client(response(tokens)))
                usage = summarize_usage(self.events()[-2:])
                self.assertIsNone(usage["input_tokens"])
                self.assertIsNone(usage["cost_usd"])
        with self.stage():
            complete(client(response({"prompt_tokens": 0})))
            partial = summarize_usage(self.events()[-2:])
            self.assertEqual(partial["input_tokens"], 0)
            self.assertIsNone(partial["output_tokens"])
            self.assertIsNone(partial["cost_usd"])

    def test_checkpoint_reuse_and_uncheckpointed_deterministic_calls(self):
        operation = Mock(return_value="draft")
        with self.stage():
            for directory in (self.root / "agents", self.root / "agents", None):
                AgentCheckpoints(directory, {}, Mock()).call("writer", 1, operation)
        self.assertEqual(operation.call_count, 2)
        usage = self.usage()
        self.assertEqual(usage["calls"], 2)
        self.assertEqual(usage["reused"], 1)
        self.assertEqual(usage["agents"][0]["reused"], 1)
        self.assertEqual(usage["input_tokens"], 0)
        self.assertEqual(usage["cost_usd"], 0)

    def test_interrupt_persists_durations_and_restores_context(self):
        with patch("src.literature_review.observability.time.monotonic_ns",
                   side_effect=[0, 1_000_000, 2_000_000, 7_000_000, 9_000_000, 12_000_000]):
            with self.assertRaises(KeyboardInterrupt), self.stage(), track_agent("writer"):
                complete(client(KeyboardInterrupt("private-message")))
        events = self.events()
        self.assertEqual([e.payload.get("duration_ms") for e in events], [None, 5, 8, 12])
        self.assertEqual(self.usage()["agents"][0]["duration_ms"], 8)
        self.assertEqual(self.usage()["active_ms"], 12)
        self.assertEqual(self.usage()["failures"], 1)
        with track_agent("outside"):
            complete(client(response(None)))
        self.assertEqual(events, self.events())
        self.assertNotIn("private", json.dumps([e.to_dict() for e in events]))

    def test_restart_counts_only_observed_work_before_interruption(self):
        start = datetime(2025, 1, 1, tzinfo=timezone.utc)

        def event(kind, seconds):
            stamp = start + timedelta(seconds=seconds)
            return WorkflowEvent(None, self.run_id, kind, STAGE, {}, stamp.isoformat())

        for begin, interrupted in (
            ("stage_started", "run_interrupted"),
            ("discovery_retry_started", "discovery_retry_interrupted"),
        ):
            with self.subTest(interrupted=interrupted):
                usage = summarize_usage([
                    event(begin, 0), event("query_started", 5), event(interrupted, 3605),
                    event("run_resumed", 3615), event("stage_started", 3615),
                    event("run_completed", 3617),
                ])
                self.assertEqual(usage["active_ms"], 7_000)
                self.assertEqual(usage["waiting_ms"], 10_000)

    def test_active_stage_includes_live_time_but_not_human_wait_or_duplicate_duration(self):
        start = datetime(2025, 1, 1, tzinfo=timezone.utc)

        def event(kind, seconds):
            stamp = start + timedelta(seconds=seconds)
            return WorkflowEvent(None, self.run_id, kind, STAGE, {}, stamp.isoformat())

        events = [
            event("stage_started", 0), event("stage_duration", 4),
            event("stage_completed", 4), event("run_waiting", 4),
            event("research_decided", 40), event("run_resumed", 104),
            event("stage_started", 104),
        ]
        with patch("src.literature_review.observability.summary.datetime", wraps=datetime) as clock:
            clock.now.return_value = start + timedelta(seconds=165)
            self.assertEqual(summarize_usage(events[:5])["waiting_ms"], 161_000)
            usage = summarize_usage(events)
            self.assertEqual(usage["active_ms"], 65_000)
            self.assertEqual(usage["waiting_ms"], 100_000)
        events.extend([event("stage_retry_wait", 108), event("run_resumed", 113),
                       event("stage_started", 113), event("run_cancelled", 114)])
        self.assertEqual(summarize_usage(events)["active_ms"], 9_000)
        self.assertEqual(summarize_usage(events)["waiting_ms"], 105_000)
