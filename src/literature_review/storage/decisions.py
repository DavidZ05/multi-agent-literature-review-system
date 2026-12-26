"""Research plan and candidate approval decisions."""

from __future__ import annotations

from dataclasses import replace
import json

from src.literature_review.models import (
    CandidatePaper,
    CandidateStatus,
    CorpusDecision,
    RunStatus,
    WorkflowEvent,
    WorkflowStage,
)
from src.literature_review.storage.errors import (
    CandidateDecisionNotAllowedError,
    CandidateNotFoundError,
    RunNotFoundError,
)


class SQLiteDecisionRepositoryMixin:
    def decide_research_plan(self, run_id: str, plan_id: str, action: str) -> WorkflowEvent:
        """Serialize competing CLI / Workbench decisions against the current proposal."""
        stage = WorkflowStage.AWAITING_RESEARCH_APPROVAL
        if action not in ("approve", "decline"):
            raise ValueError("expected approve or decline")
        with self._connection() as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            latest = connection.execute(
                """SELECT event_type, payload_json FROM workflow_events JOIN runs USING(run_id)
                   WHERE run_id=? AND status=? AND current_stage=?
                   AND event_type IN ('research_proposed','research_decided')
                   ORDER BY event_id DESC LIMIT 1""",
                (run_id, RunStatus.WAITING.value, stage.value),
            ).fetchone()
            if (not latest or latest["event_type"] != "research_proposed"
                    or json.loads(latest["payload_json"])["plan_id"] != plan_id):
                raise ValueError("research plan is stale or already decided")
            return self._insert_event(
                connection, run_id, "research_decided",
                {"action": action, "plan_id": plan_id}, stage,
            )

    def append_corpus_decision(
        self,
        decision: CorpusDecision,
        *,
        details: dict[str, object] | None = None,
    ) -> None:
        details = dict(details or {})
        with self._connection() as connection, connection:
            run_row = connection.execute(
                "SELECT status,current_stage FROM runs WHERE run_id=?",
                (decision.run_id,),
            ).fetchone()
            if run_row is None:
                raise RunNotFoundError(decision.run_id)
            if (
                run_row["status"] != RunStatus.WAITING.value
                or run_row["current_stage"]
                != WorkflowStage.AWAITING_CORPUS_APPROVAL.value
            ):
                raise CandidateDecisionNotAllowedError(
                    decision.run_id,
                    decision.candidate_id,
                    "candidate decisions require a run waiting for corpus approval",
                )

            candidate_row = connection.execute(
                """SELECT status,payload_json FROM candidate_papers
                WHERE run_id=? AND candidate_id=?""",
                (decision.run_id, decision.candidate_id),
            ).fetchone()
            if candidate_row is None:
                raise CandidateNotFoundError(decision.candidate_id)
            if candidate_row["status"] != CandidateStatus.PENDING.value:
                raise CandidateDecisionNotAllowedError(
                    decision.run_id,
                    decision.candidate_id,
                    "candidate decision is already final",
                )

            candidate_payload = json.loads(candidate_row["payload_json"])
            candidate_payload["status"] = candidate_row["status"]
            candidate = CandidatePaper.from_dict(candidate_payload)
            updated = replace(candidate, status=decision.status)
            payload = updated.to_dict()
            connection.execute(
                """INSERT INTO corpus_decisions VALUES (?,?,?,?,?,?,?,?)""",
                (
                    decision.decision_id,
                    decision.run_id,
                    decision.candidate_id,
                    decision.status.value,
                    decision.reason,
                    decision.actor,
                    decision.created_at,
                    json.dumps(details, sort_keys=True),
                ),
            )
            connection.execute(
                """UPDATE candidate_papers SET status=?,payload_json=?
                WHERE run_id=? AND candidate_id=?""",
                (
                    decision.status.value,
                    json.dumps(payload, sort_keys=True),
                    decision.run_id,
                    decision.candidate_id,
                ),
            )

    def list_corpus_decisions(
        self,
        run_id: str,
    ) -> list[tuple[CorpusDecision, dict[str, object]]]:
        self._require_run(run_id)
        with self._connection() as connection:
            rows = connection.execute(
                """SELECT * FROM corpus_decisions
                WHERE run_id=? ORDER BY created_at,decision_id""",
                (run_id,),
            ).fetchall()
        return [
            (
                CorpusDecision(
                    row["decision_id"],
                    row["run_id"],
                    row["candidate_id"],
                    CandidateStatus(row["status"]),
                    row["reason"],
                    row["actor"],
                    row["created_at"],
                ),
                json.loads(row["details_json"]),
            )
            for row in rows
        ]
