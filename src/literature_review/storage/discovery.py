"""Search queries, discovery attempts and candidate papers."""

from __future__ import annotations

from dataclasses import replace
import json

from src.literature_review.models import (
    CandidatePaper,
    CandidateStatus,
    DiscoveryAttempt,
    ScreeningRecommendation,
    SearchQuery,
    utc_now_iso,
)
from src.literature_review.storage.errors import CandidateNotFoundError


class SQLiteDiscoveryRepositoryMixin:
    def save_search_query(self, run_id: str, query: SearchQuery) -> None:
        self._require_run(run_id)
        with self._connection() as connection, connection:
            connection.execute(
                """INSERT INTO search_queries (run_id,query_id,payload_json)
                VALUES (?,?,?)
                ON CONFLICT(run_id,query_id) DO UPDATE SET
                payload_json=excluded.payload_json""",
                (
                    run_id,
                    query.query_id,
                    json.dumps(query.to_dict(), sort_keys=True),
                ),
            )

    def list_search_queries(self, run_id: str) -> list[SearchQuery]:
        self._require_run(run_id)
        with self._connection() as connection:
            rows = connection.execute(
                """SELECT payload_json FROM search_queries
                WHERE run_id=? ORDER BY query_id""",
                (run_id,),
            ).fetchall()
        return [SearchQuery.from_dict(json.loads(row[0])) for row in rows]

    def put_discovery_attempt(self, attempt: DiscoveryAttempt) -> None:
        self._require_run(attempt.run_id)
        with self._connection() as connection, connection:
            connection.execute(
                """INSERT INTO discovery_attempts
                (attempt_id,run_id,status,created_at,payload_json)
                VALUES (?,?,?,?,?)
                ON CONFLICT(attempt_id) DO UPDATE SET
                status=excluded.status,
                payload_json=excluded.payload_json""",
                (
                    attempt.attempt_id,
                    attempt.run_id,
                    attempt.status,
                    attempt.created_at,
                    json.dumps(attempt.to_dict(), sort_keys=True),
                ),
            )

    def get_discovery_attempt(self, attempt_id: str) -> DiscoveryAttempt:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT payload_json FROM discovery_attempts WHERE attempt_id=?",
                (attempt_id,),
            ).fetchone()
        if row is None:
            raise KeyError(attempt_id)
        return DiscoveryAttempt.from_dict(json.loads(row[0]))

    def list_discovery_attempts(self, run_id: str) -> list[DiscoveryAttempt]:
        self._require_run(run_id)
        with self._connection() as connection:
            rows = connection.execute(
                """SELECT payload_json FROM discovery_attempts
                WHERE run_id=? ORDER BY created_at,attempt_id""",
                (run_id,),
            ).fetchall()
        return [DiscoveryAttempt.from_dict(json.loads(row[0])) for row in rows]

    def interrupt_active_discovery_attempts(self) -> int:
        return self._finish_active_discovery_attempts("interrupted")

    def fail_active_discovery_attempts(self, run_id: str) -> int:
        self._require_run(run_id)
        return self._finish_active_discovery_attempts("failed", run_id=run_id)

    def _finish_active_discovery_attempts(
        self,
        status: str,
        *,
        run_id: str | None = None,
    ) -> int:
        query = "SELECT payload_json FROM discovery_attempts WHERE status='running'"
        parameters: tuple[str, ...] = ()
        if run_id is not None:
            query += " AND run_id=?"
            parameters = (run_id,)
        with self._connection() as connection:
            rows = connection.execute(query, parameters).fetchall()
        finished = 0
        for row in rows:
            attempt = DiscoveryAttempt.from_dict(json.loads(row[0]))
            self.put_discovery_attempt(
                replace(
                    attempt,
                    status=status,
                    completed_at=utc_now_iso(),
                )
            )
            finished += 1
        return finished

    def upsert_candidate(
        self,
        run_id: str,
        candidate: CandidatePaper,
    ) -> None:
        self._require_run(run_id)
        try:
            existing = self.get_candidate(run_id, candidate.candidate_id)
        except CandidateNotFoundError:
            merged = candidate
        else:
            merged = replace(
                candidate,
                year=(
                    candidate.year if candidate.year is not None else existing.year
                ),
                venue=candidate.venue or existing.venue,
                abstract=candidate.abstract or existing.abstract,
                doi=candidate.doi or existing.doi,
                arxiv_id=candidate.arxiv_id or existing.arxiv_id,
                semantic_scholar_id=(
                    candidate.semantic_scholar_id or existing.semantic_scholar_id
                ),
                source_urls=tuple(
                    sorted(set(existing.source_urls) | set(candidate.source_urls))
                ),
                open_access_pdf_url=(
                    candidate.open_access_pdf_url or existing.open_access_pdf_url
                ),
                provenance=tuple(
                    sorted(set(existing.provenance) | set(candidate.provenance))
                ),
                status=CandidateStatus.PENDING,
            )
            merged = replace(
                merged,
                status=(
                    existing.status
                    if existing.approval_fingerprint()
                    == merged.approval_fingerprint()
                    else CandidateStatus.PENDING
                ),
            )
        payload = merged.to_dict()
        with self._connection() as connection, connection:
            connection.execute(
                """INSERT INTO candidate_papers
                (run_id,candidate_id,status,recommendation,payload_json)
                VALUES (?,?,?,?,?)
                ON CONFLICT(run_id,candidate_id) DO UPDATE SET
                status=excluded.status,
                recommendation=excluded.recommendation,
                payload_json=excluded.payload_json""",
                (
                    run_id,
                    merged.candidate_id,
                    merged.status.value,
                    merged.recommendation.value,
                    json.dumps(payload, sort_keys=True),
                ),
            )

    def get_candidate(
        self,
        run_id: str,
        candidate_id: str,
    ) -> CandidatePaper:
        self._require_run(run_id)
        with self._connection() as connection:
            row = connection.execute(
                """SELECT payload_json,status FROM candidate_papers
                WHERE run_id=? AND candidate_id=?""",
                (run_id, candidate_id),
            ).fetchone()
        if row is None:
            raise CandidateNotFoundError(candidate_id)
        payload = json.loads(row["payload_json"])
        payload["status"] = row["status"]
        return CandidatePaper.from_dict(payload)

    def list_candidates(
        self,
        run_id: str,
        *,
        status: CandidateStatus | None = None,
        recommendation: ScreeningRecommendation | None = None,
    ) -> list[CandidatePaper]:
        self._require_run(run_id)
        clauses = ["run_id=?"]
        values: list[object] = [run_id]
        if status is not None:
            clauses.append("status=?")
            values.append(status.value)
        if recommendation is not None:
            clauses.append("recommendation=?")
            values.append(recommendation.value)
        with self._connection() as connection:
            rows = connection.execute(
                f"""SELECT candidate_id FROM candidate_papers
                WHERE {" AND ".join(clauses)} ORDER BY candidate_id""",
                values,
            ).fetchall()
        return [self.get_candidate(run_id, row["candidate_id"]) for row in rows]

    def list_candidate_counts_by_run(
        self,
    ) -> dict[str, dict[CandidateStatus, int]]:
        with self._connection() as connection:
            rows = connection.execute(
                """SELECT run_id,status,COUNT(*) AS candidate_count
                FROM candidate_papers GROUP BY run_id,status"""
            ).fetchall()
        counts: dict[str, dict[CandidateStatus, int]] = {}
        for row in rows:
            counts.setdefault(row["run_id"], {})[
                CandidateStatus(row["status"])
            ] = row["candidate_count"]
        return counts
