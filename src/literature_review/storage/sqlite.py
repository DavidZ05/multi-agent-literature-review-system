"""SQLite workflow store facade and provider response cache."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import sqlite3
import time
from typing import Callable, Iterator

from src.literature_review.storage.checkpoints import SQLiteCheckpointRepositoryMixin
from src.literature_review.storage.decisions import SQLiteDecisionRepositoryMixin
from src.literature_review.storage.discovery import SQLiteDiscoveryRepositoryMixin
from src.literature_review.storage.errors import (
    CandidateDecisionNotAllowedError,
    CandidateNotFoundError,
    RunAlreadyExistsError,
    RunNotFoundError,
    RunStatusMismatchError as RunStatusMismatchError,
    UnsupportedSchemaVersionError,
    WorkflowStoreError,
)
from src.literature_review.storage.evidence import SQLiteEvidenceRepositoryMixin
from src.literature_review.storage.jobs import SQLiteJobRepositoryMixin
from src.literature_review.storage.migrations import SQLiteMigrationMixin
from src.literature_review.storage.runs import SQLiteRunRepositoryMixin


class SQLiteWorkflowStore(
    SQLiteMigrationMixin,
    SQLiteRunRepositoryMixin,
    SQLiteCheckpointRepositoryMixin,
    SQLiteDiscoveryRepositoryMixin,
    SQLiteDecisionRepositoryMixin,
    SQLiteJobRepositoryMixin,
    SQLiteEvidenceRepositoryMixin,
):
    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=5.0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            yield connection
        finally:
            connection.close()


class SQLiteResponseCache:
    def __init__(
        self,
        path: Path,
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.path = Path(path)
        self.clock = clock
        SQLiteWorkflowStore(self.path).initialize()

    def get(self, key: str) -> bytes | None:
        with sqlite3.connect(self.path) as connection:
            row = connection.execute(
                """SELECT value,expires_at FROM provider_response_cache
                WHERE cache_key=?""",
                (key,),
            ).fetchone()
            if row is None:
                return None
            if row[1] <= self.clock():
                with connection:
                    connection.execute(
                        "DELETE FROM provider_response_cache WHERE cache_key=?",
                        (key,),
                    )
                return None
            return bytes(row[0])

    def put(self, key: str, value: bytes, ttl_seconds: int) -> None:
        with sqlite3.connect(self.path) as connection, connection:
            connection.execute(
                "DELETE FROM provider_response_cache WHERE expires_at<=?",
                (self.clock(),),
            )
            connection.execute(
                """INSERT INTO provider_response_cache
                (cache_key,value,expires_at) VALUES (?,?,?)
                ON CONFLICT(cache_key) DO UPDATE SET
                value=excluded.value,expires_at=excluded.expires_at""",
                (key, value, self.clock() + ttl_seconds),
            )

    def prune_expired(self) -> int:
        with sqlite3.connect(self.path) as connection, connection:
            cursor = connection.execute(
                "DELETE FROM provider_response_cache WHERE expires_at<=?",
                (self.clock(),),
            )
            return cursor.rowcount


__all__ = [
    "CandidateDecisionNotAllowedError",
    "CandidateNotFoundError",
    "RunAlreadyExistsError",
    "RunNotFoundError",
    "SQLiteWorkflowStore",
    "SQLiteResponseCache",
    "UnsupportedSchemaVersionError",
    "WorkflowStoreError",
]
