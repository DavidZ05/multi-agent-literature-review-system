"""Stage checkpoint persistence."""

from __future__ import annotations

import json

from src.literature_review.models import StageCheckpoint, WorkflowStage


class SQLiteCheckpointRepositoryMixin:
    def put_checkpoint(self, checkpoint: StageCheckpoint) -> None:
        self._require_run(checkpoint.run_id)
        with self._connection() as connection, connection:
            connection.execute(
                """INSERT INTO checkpoints
                (run_id,stage,input_fingerprint,output_hashes_json,status,
                 created_at,next_stage)
                VALUES (?,?,?,?,?,?,?)
                ON CONFLICT(run_id,stage) DO UPDATE SET
                input_fingerprint=excluded.input_fingerprint,
                output_hashes_json=excluded.output_hashes_json,
                status=excluded.status,created_at=excluded.created_at,
                next_stage=excluded.next_stage""",
                (
                    checkpoint.run_id,
                    checkpoint.stage.value,
                    checkpoint.input_fingerprint,
                    json.dumps(
                        dict(checkpoint.output_artifact_hashes),
                        ensure_ascii=True,
                        sort_keys=True,
                    ),
                    checkpoint.status,
                    checkpoint.created_at,
                    (
                        None
                        if checkpoint.next_stage is None
                        else checkpoint.next_stage.value
                    ),
                ),
            )

    def get_checkpoint(
        self, run_id: str, stage: WorkflowStage
    ) -> StageCheckpoint | None:
        self._require_run(run_id)
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM checkpoints WHERE run_id=? AND stage=?",
                (run_id, stage.value),
            ).fetchone()
        if row is None:
            return None
        return StageCheckpoint.from_dict(
            {
                "run_id": row["run_id"],
                "stage": row["stage"],
                "input_fingerprint": row["input_fingerprint"],
                "output_artifact_hashes": json.loads(row["output_hashes_json"]),
                "status": row["status"],
                "created_at": row["created_at"],
                "next_stage": row["next_stage"],
            }
        )
