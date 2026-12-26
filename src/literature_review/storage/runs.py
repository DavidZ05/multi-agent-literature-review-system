"""Run lifecycle and transactional event publication."""

from __future__ import annotations

from dataclasses import replace
import json
import sqlite3
from typing import Callable

from src.literature_review.models import (
    ResearchRun,
    RunStatus,
    WorkflowEvent,
    WorkflowStage,
    utc_now_iso,
)
from src.literature_review.storage.errors import (
    RunAlreadyExistsError,
    RunNotFoundError,
    RunStatusMismatchError,
)


class SQLiteRunRepositoryMixin:
    def create_run(self, run: ResearchRun) -> None:
        with self._connection() as connection, connection:
            self._insert_run(connection, run)

    def create_run_with_event(
        self, run: ResearchRun, prepare_request: Callable[[], dict[str, object]]
    ) -> None:
        with self._connection() as connection, connection:
            # Reserve the ID before writing the file, but publish only with its pin.
            self._insert_run(connection, run)
            payload = prepare_request()
            self._insert_event(connection, run.run_id, "run_created", payload, WorkflowStage.CREATED)

    @staticmethod
    def _insert_run(connection: sqlite3.Connection, run: ResearchRun) -> None:
        try:
            connection.execute(
                """INSERT INTO runs VALUES
                (:run_id,:topic,:status,:current_stage,:created_at,:updated_at,
                 :corpus_version,:revision_count)""",
                run.to_dict(),
            )
        except sqlite3.IntegrityError as exc:
            raise RunAlreadyExistsError(run.run_id) from exc

    def get_run(self, run_id: str) -> ResearchRun:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM runs WHERE run_id = ?", (run_id,)
            ).fetchone()
        if row is None:
            raise RunNotFoundError(run_id)
        return ResearchRun.from_dict(dict(row))

    def list_runs(self) -> list[ResearchRun]:
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT * FROM runs ORDER BY created_at DESC, run_id DESC"
            ).fetchall()
        return [ResearchRun.from_dict(dict(row)) for row in rows]

    def update_run(self, run: ResearchRun) -> None:
        with self._connection() as connection, connection:
            self._update_run(connection, run)

    @staticmethod
    def _update_run(connection: sqlite3.Connection, run: ResearchRun) -> None:
        cursor = connection.execute(
            """UPDATE runs SET topic=:topic,status=:status,
            current_stage=:current_stage,created_at=:created_at,
            updated_at=:updated_at,corpus_version=:corpus_version,
            revision_count=:revision_count WHERE run_id=:run_id""",
            run.to_dict(),
        )
        if cursor.rowcount == 0:
            raise RunNotFoundError(run.run_id)

    def commit_evidence_transition(
        self,
        previous: ResearchRun,
        advanced: ResearchRun,
        payload: dict[str, object],
        waiting_reason: str | None,
    ) -> ResearchRun:
        """Publish the evidence gate exit and its decision receipt together."""
        run_id = previous.run_id
        if (previous.current_stage != WorkflowStage.AWAITING_EVIDENCE_REVIEW
                or advanced.run_id != run_id):
            raise ValueError("invalid evidence transition")
        with self._connection() as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
            if row is None:
                raise RunNotFoundError(run_id)
            current = ResearchRun.from_dict(dict(row))
            if current != previous:
                return current

            destination = advanced.current_stage
            if destination in (
                WorkflowStage.AWAITING_RESEARCH_APPROVAL, WorkflowStage.SUPPLEMENTAL_DISCOVERY,
            ):
                pending, missing_receipt = self._evidence_proposal_state(
                    connection, run_id, payload.get("consumed_evidence_decisions")
                )
                if not pending:
                    if missing_receipt:
                        # Backfill only the legacy receipt, never the old revision increment.
                        receipt = {**payload, "recovered": True, "plan_id": missing_receipt}
                        receipt.pop("revision_count", None)
                        self._insert_event(connection, run_id, "stage_transition", receipt, destination)
                    advanced = replace(previous, status=RunStatus.WAITING, updated_at=advanced.updated_at)
                    waiting_reason = "supplemental proposal is no longer pending; review evidence again"
                    connection.execute(
                        "DELETE FROM checkpoints WHERE run_id=? AND stage=?",
                        (run_id, previous.current_stage.value),
                    )

            self._update_run(connection, advanced)
            if advanced.current_stage == destination:
                self._insert_event(connection, run_id, "stage_transition", payload, destination)
            if waiting_reason is not None:
                self._insert_event(
                    connection, run_id, "run_waiting", {"reason": waiting_reason}, advanced.current_stage
                )
            return advanced

    @staticmethod
    def _evidence_proposal_state(
        connection: sqlite3.Connection,
        run_id: str,
        ids: object,
    ) -> tuple[bool, str | None]:
        """Return whether the proposal is open and any closed plan missing its receipt."""
        if not ids:
            return False, None
        # Only the latest unadvanced proposal can be a pre-transition interruption.
        history = connection.execute(
            """SELECT event_type,payload_json FROM workflow_events
            WHERE run_id=? AND event_type IN (
                'research_proposed','research_decided','research_search_started',
                'research_screened','research_corpus','research_stopped','stage_transition'
            ) ORDER BY event_id DESC""",
            (run_id,),
        )
        for index, event in enumerate(history):
            data = json.loads(event["payload_json"])
            if data.get("consumed_evidence_decisions") == ids:
                return False, None
            if event["event_type"] == "research_proposed" and data.get("decision_ids") == ids:
                return (True, None) if index == 0 else (False, data["plan_id"])
        return False, None

    def compare_and_update_run(
        self,
        run: ResearchRun,
        *,
        expected_status: RunStatus,
        expected_stage: WorkflowStage,
    ) -> bool:
        values = {
            **run.to_dict(),
            "expected_status": expected_status.value,
            "expected_stage": expected_stage.value,
        }
        with self._connection() as connection, connection:
            cursor = connection.execute(
                """UPDATE runs SET topic=:topic,status=:status,
                current_stage=:current_stage,created_at=:created_at,
                updated_at=:updated_at,corpus_version=:corpus_version,
                revision_count=:revision_count
                WHERE run_id=:run_id AND status=:expected_status
                AND current_stage=:expected_stage""",
                values,
            )
            if cursor.rowcount:
                return True
            row = connection.execute(
                "SELECT 1 FROM runs WHERE run_id = ?",
                (run.run_id,),
            ).fetchone()
            if row is None:
                raise RunNotFoundError(run.run_id)
            return False

    def delete_run(
        self,
        run_id: str,
        *,
        expected_status: RunStatus | None = None,
    ) -> None:
        with self._connection() as connection, connection:
            if expected_status is None:
                cursor = connection.execute(
                    "DELETE FROM runs WHERE run_id = ?",
                    (run_id,),
                )
            else:
                cursor = connection.execute(
                    "DELETE FROM runs WHERE run_id = ? AND status = ?",
                    (run_id, expected_status.value),
                )
            if cursor.rowcount == 0:
                row = connection.execute(
                    "SELECT status FROM runs WHERE run_id = ?",
                    (run_id,),
                ).fetchone()
                if row is None:
                    raise RunNotFoundError(run_id)
                assert expected_status is not None
                raise RunStatusMismatchError(
                    run_id,
                    expected_status,
                    RunStatus(row["status"]),
                )

    def _require_run(self, run_id: str) -> None:
        self.get_run(run_id)

    def append_event(
        self,
        run_id: str,
        event_type: str,
        payload: dict[str, object],
        stage: WorkflowStage | None = None,
    ) -> WorkflowEvent:
        self._require_run(run_id)
        with self._connection() as connection, connection:
            return self._insert_event(connection, run_id, event_type, payload, stage)

    @staticmethod
    def _insert_event(
        connection: sqlite3.Connection,
        run_id: str,
        event_type: str,
        payload: dict[str, object],
        stage: WorkflowStage | None,
    ) -> WorkflowEvent:
        created_at = utc_now_iso()
        cursor = connection.execute(
            """INSERT INTO workflow_events
            (run_id,event_type,stage,payload_json,created_at)
            VALUES (?,?,?,?,?)""",
            (
                run_id,
                event_type,
                None if stage is None else stage.value,
                json.dumps(payload, ensure_ascii=True, sort_keys=True),
                created_at,
            ),
        )
        event_id = cursor.lastrowid
        connection.execute(
            """INSERT INTO workbench_events
            (event_type,resource_id,payload_json,created_at)
            VALUES ('run.event',?,?,?)""",
            (
                run_id,
                json.dumps(
                    {
                        "run_id": run_id,
                        "workflow_event_id": event_id,
                        "workflow_event_type": event_type,
                        "stage": None if stage is None else stage.value,
                    },
                    ensure_ascii=True,
                    sort_keys=True,
                ),
                created_at,
            ),
        )
        return WorkflowEvent(event_id, run_id, event_type, stage, payload, created_at)

    def list_events(self, run_id: str) -> list[WorkflowEvent]:
        self._require_run(run_id)
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT * FROM workflow_events WHERE run_id=? ORDER BY event_id ASC",
                (run_id,),
            ).fetchall()
        return [
            WorkflowEvent.from_dict(
                {
                    "event_id": row["event_id"],
                    "run_id": row["run_id"],
                    "event_type": row["event_type"],
                    "stage": row["stage"],
                    "payload": json.loads(row["payload_json"]),
                    "created_at": row["created_at"],
                }
            )
            for row in rows
        ]
