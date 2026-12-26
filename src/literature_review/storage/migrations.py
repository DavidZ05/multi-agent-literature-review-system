"""Workflow schema creation and upgrades for existing SQLite stores."""

from __future__ import annotations

from src.literature_review.storage.errors import UnsupportedSchemaVersionError


class SQLiteMigrationMixin:
    SCHEMA_VERSION = 7

    def initialize(self) -> None:
        with self._connection() as connection:
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if version > self.SCHEMA_VERSION:
                raise UnsupportedSchemaVersionError(
                    f"database schema {version} is newer than supported {self.SCHEMA_VERSION}"
                )
            if version == 0:
                with connection:
                    connection.executescript(
                        """
                    CREATE TABLE runs (
                        run_id TEXT PRIMARY KEY,
                        topic TEXT NOT NULL,
                        status TEXT NOT NULL,
                        current_stage TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL,
                        corpus_version INTEGER NOT NULL,
                        revision_count INTEGER NOT NULL
                    );
                    CREATE TABLE workflow_events (
                        event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                        run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
                        event_type TEXT NOT NULL,
                        stage TEXT,
                        payload_json TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    );
                    CREATE TABLE checkpoints (
                        run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
                        stage TEXT NOT NULL,
                        input_fingerprint TEXT NOT NULL,
                        output_hashes_json TEXT NOT NULL,
                        status TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        next_stage TEXT,
                        PRIMARY KEY (run_id, stage)
                    );
                    CREATE TABLE search_queries (
                        run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
                        query_id TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        PRIMARY KEY (run_id, query_id)
                    );
                    CREATE TABLE candidate_papers (
                        run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
                        candidate_id TEXT NOT NULL,
                        status TEXT NOT NULL,
                        recommendation TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        PRIMARY KEY (run_id, candidate_id)
                    );
                    CREATE TABLE corpus_decisions (
                        decision_id TEXT PRIMARY KEY,
                        run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
                        candidate_id TEXT NOT NULL,
                        status TEXT NOT NULL,
                        reason TEXT NOT NULL,
                        actor TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        details_json TEXT NOT NULL,
                        FOREIGN KEY (run_id, candidate_id)
                            REFERENCES candidate_papers(run_id, candidate_id)
                    );
                    CREATE TABLE provider_response_cache (
                        cache_key TEXT PRIMARY KEY,
                        value BLOB NOT NULL,
                        expires_at REAL NOT NULL
                    );
                    CREATE TABLE workflow_jobs (
                        job_id TEXT PRIMARY KEY,
                        kind TEXT NOT NULL,
                        status TEXT NOT NULL,
                        equivalent_command TEXT NOT NULL,
                        run_id TEXT REFERENCES runs(run_id) ON DELETE SET NULL,
                        result_json TEXT,
                        error_json TEXT,
                        request_json TEXT,
                        recovery_count INTEGER NOT NULL DEFAULT 0,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    );
                    CREATE INDEX workflow_jobs_status_created_idx
                        ON workflow_jobs(status, created_at);
                    CREATE TABLE workbench_events (
                        event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                        event_type TEXT NOT NULL,
                        resource_id TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    );
                    CREATE INDEX workbench_events_created_idx
                        ON workbench_events(created_at, event_id);
                    CREATE TABLE discovery_attempts (
                        attempt_id TEXT PRIMARY KEY,
                        run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
                        status TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        payload_json TEXT NOT NULL
                    );
                    CREATE INDEX discovery_attempts_run_created_idx
                        ON discovery_attempts(run_id, created_at);
                    CREATE TABLE documents (
                        document_id TEXT PRIMARY KEY,
                        run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
                        citation_key TEXT NOT NULL,
                        status TEXT NOT NULL,
                        sha256 TEXT,
                        payload_json TEXT NOT NULL,
                        UNIQUE(run_id, citation_key)
                    );
                    CREATE INDEX documents_run_status_idx
                        ON documents(run_id, status);
                    CREATE TABLE evidence_chunks (
                        chunk_id TEXT PRIMARY KEY,
                        run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
                        document_id TEXT NOT NULL REFERENCES documents(document_id)
                            ON DELETE CASCADE,
                        citation_key TEXT NOT NULL,
                        page_start INTEGER NOT NULL,
                        payload_json TEXT NOT NULL
                    );
                    CREATE INDEX evidence_chunks_run_citation_idx
                        ON evidence_chunks(run_id, citation_key, page_start);
                    CREATE TABLE atomic_claims (
                        claim_id TEXT PRIMARY KEY,
                        run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
                        draft_version INTEGER NOT NULL,
                        claim_type TEXT NOT NULL,
                        payload_json TEXT NOT NULL
                    );
                    CREATE INDEX atomic_claims_run_version_idx
                        ON atomic_claims(run_id, draft_version);
                    CREATE TABLE claim_verifications (
                        verification_id TEXT PRIMARY KEY,
                        run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
                        claim_id TEXT NOT NULL REFERENCES atomic_claims(claim_id)
                            ON DELETE CASCADE,
                        citation_key TEXT,
                        status TEXT NOT NULL,
                        blocking INTEGER NOT NULL,
                        payload_json TEXT NOT NULL
                    );
                    CREATE INDEX claim_verifications_run_claim_idx
                        ON claim_verifications(run_id, claim_id);
                    CREATE TABLE evidence_review_decisions (
                        decision_id TEXT PRIMARY KEY,
                        run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
                        claim_id TEXT NOT NULL REFERENCES atomic_claims(claim_id)
                            ON DELETE CASCADE,
                        action TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        payload_json TEXT NOT NULL
                    );
                    CREATE INDEX evidence_decisions_run_claim_idx
                        ON evidence_review_decisions(run_id, claim_id, created_at);
                    PRAGMA user_version = 7;
                    """
                    )
                return
            if version == 1:
                with connection:
                    connection.execute(
                        "ALTER TABLE checkpoints ADD COLUMN next_stage TEXT"
                    )
                    connection.execute("PRAGMA user_version = 2")
                version = 2
            if version == 2:
                with connection:
                    connection.executescript(
                        """
                        CREATE TABLE search_queries (
                            run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
                            query_id TEXT NOT NULL,
                            payload_json TEXT NOT NULL,
                            PRIMARY KEY (run_id, query_id)
                        );
                        CREATE TABLE candidate_papers (
                            run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
                            candidate_id TEXT NOT NULL,
                            status TEXT NOT NULL,
                            recommendation TEXT NOT NULL,
                            payload_json TEXT NOT NULL,
                            PRIMARY KEY (run_id, candidate_id)
                        );
                        CREATE TABLE corpus_decisions (
                            decision_id TEXT PRIMARY KEY,
                            run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
                            candidate_id TEXT NOT NULL,
                            status TEXT NOT NULL,
                            reason TEXT NOT NULL,
                            actor TEXT NOT NULL,
                            created_at TEXT NOT NULL,
                            details_json TEXT NOT NULL,
                            FOREIGN KEY (run_id, candidate_id)
                                REFERENCES candidate_papers(run_id, candidate_id)
                        );
                        CREATE TABLE provider_response_cache (
                            cache_key TEXT PRIMARY KEY,
                            value BLOB NOT NULL,
                            expires_at REAL NOT NULL
                        );
                        PRAGMA user_version = 3;
                        """
                    )
                version = 3
            if version == 3:
                with connection:
                    connection.executescript(
                        """
                        CREATE TABLE workflow_jobs (
                            job_id TEXT PRIMARY KEY,
                            kind TEXT NOT NULL,
                            status TEXT NOT NULL,
                            equivalent_command TEXT NOT NULL,
                            run_id TEXT REFERENCES runs(run_id) ON DELETE SET NULL,
                            result_json TEXT,
                            error_json TEXT,
                            created_at TEXT NOT NULL,
                            updated_at TEXT NOT NULL
                        );
                        CREATE INDEX workflow_jobs_status_created_idx
                            ON workflow_jobs(status, created_at);
                        PRAGMA user_version = 4;
                        """
                    )
                version = 4
            if version == 4:
                with connection:
                    connection.executescript(
                        """
                        CREATE TABLE discovery_attempts (
                            attempt_id TEXT PRIMARY KEY,
                            run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
                            status TEXT NOT NULL,
                            created_at TEXT NOT NULL,
                            payload_json TEXT NOT NULL
                        );
                        CREATE INDEX discovery_attempts_run_created_idx
                            ON discovery_attempts(run_id, created_at);
                        PRAGMA user_version = 5;
                        """
                    )
                version = 5
            if version == 5:
                with connection:
                    connection.executescript(
                        """
                        CREATE TABLE documents (
                            document_id TEXT PRIMARY KEY,
                            run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
                            citation_key TEXT NOT NULL,
                            status TEXT NOT NULL,
                            sha256 TEXT,
                            payload_json TEXT NOT NULL,
                            UNIQUE(run_id, citation_key)
                        );
                        CREATE INDEX documents_run_status_idx
                            ON documents(run_id, status);
                        CREATE TABLE evidence_chunks (
                            chunk_id TEXT PRIMARY KEY,
                            run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
                            document_id TEXT NOT NULL REFERENCES documents(document_id)
                                ON DELETE CASCADE,
                            citation_key TEXT NOT NULL,
                            page_start INTEGER NOT NULL,
                            payload_json TEXT NOT NULL
                        );
                        CREATE INDEX evidence_chunks_run_citation_idx
                            ON evidence_chunks(run_id, citation_key, page_start);
                        CREATE TABLE atomic_claims (
                            claim_id TEXT PRIMARY KEY,
                            run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
                            draft_version INTEGER NOT NULL,
                            claim_type TEXT NOT NULL,
                            payload_json TEXT NOT NULL
                        );
                        CREATE INDEX atomic_claims_run_version_idx
                            ON atomic_claims(run_id, draft_version);
                        CREATE TABLE claim_verifications (
                            verification_id TEXT PRIMARY KEY,
                            run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
                            claim_id TEXT NOT NULL REFERENCES atomic_claims(claim_id)
                                ON DELETE CASCADE,
                            citation_key TEXT,
                            status TEXT NOT NULL,
                            blocking INTEGER NOT NULL,
                            payload_json TEXT NOT NULL
                        );
                        CREATE INDEX claim_verifications_run_claim_idx
                            ON claim_verifications(run_id, claim_id);
                        CREATE TABLE evidence_review_decisions (
                            decision_id TEXT PRIMARY KEY,
                            run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
                            claim_id TEXT NOT NULL REFERENCES atomic_claims(claim_id)
                                ON DELETE CASCADE,
                            action TEXT NOT NULL,
                            created_at TEXT NOT NULL,
                            payload_json TEXT NOT NULL
                        );
                        CREATE INDEX evidence_decisions_run_claim_idx
                            ON evidence_review_decisions(run_id, claim_id, created_at);
                        PRAGMA user_version = 6;
                        """
                    )
                version = 6
            if version == 6:
                with connection:
                    job_columns = {
                        row[1]
                        for row in connection.execute(
                            "PRAGMA table_info(workflow_jobs)"
                        ).fetchall()
                    }
                    if not job_columns:
                        connection.executescript(
                            """
                            CREATE TABLE workflow_jobs (
                                job_id TEXT PRIMARY KEY,
                                kind TEXT NOT NULL,
                                status TEXT NOT NULL,
                                equivalent_command TEXT NOT NULL,
                                run_id TEXT REFERENCES runs(run_id)
                                    ON DELETE SET NULL,
                                result_json TEXT,
                                error_json TEXT,
                                request_json TEXT,
                                recovery_count INTEGER NOT NULL DEFAULT 0,
                                created_at TEXT NOT NULL,
                                updated_at TEXT NOT NULL
                            );
                            CREATE INDEX workflow_jobs_status_created_idx
                                ON workflow_jobs(status, created_at);
                            """
                        )
                    else:
                        connection.execute(
                            "ALTER TABLE workflow_jobs ADD COLUMN request_json TEXT"
                        )
                        connection.execute(
                            """ALTER TABLE workflow_jobs
                            ADD COLUMN recovery_count INTEGER NOT NULL DEFAULT 0"""
                        )
                    connection.executescript(
                        """
                        CREATE TABLE IF NOT EXISTS workbench_events (
                            event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                            event_type TEXT NOT NULL,
                            resource_id TEXT NOT NULL,
                            payload_json TEXT NOT NULL,
                            created_at TEXT NOT NULL
                        );
                        CREATE INDEX IF NOT EXISTS workbench_events_created_idx
                            ON workbench_events(created_at, event_id);
                        PRAGMA user_version = 7;
                        """
                    )
