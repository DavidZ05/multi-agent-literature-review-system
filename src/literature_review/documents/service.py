from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from src.literature_review.activity import ActivityCoordinator
from src.literature_review.api.errors import APIClientError
from src.literature_review.documents.acquisition import (
    DocumentAcquirer,
    document_relative_path,
)
from src.literature_review.documents.index import EvidenceIndexer
from src.literature_review.documents.models import DocumentRecord, EvidenceChunk
from src.literature_review.documents.parser import PDFParser
from src.literature_review.documents.options import parse_source, saved_language
from src.literature_review.documents.ocr import OCRUnavailable
from src.literature_review.documents.publication import publish_import, reconcile
from src.literature_review.models import RunStatus, WorkflowStage
from src.literature_review.observability import track_stage
from src.literature_review.storage import LocalArtifactStore, SQLiteWorkflowStore
from src.literature_review.verification.feedback import complete_results
from src.literature_review.verification.models import AtomicClaim, ClaimVerification
from src.literature_review.verification.verifier import ClaimVerifier


def recover_import(
    store: SQLiteWorkflowStore, artifacts: LocalArtifactStore, run_id: str
) -> None:
    """Reconcile any interrupted PDF switch under the exclusive run activity lock."""
    reconcile(store, artifacts, run_id)


class DocumentImportService:
    def __init__(
        self,
        store: SQLiteWorkflowStore,
        artifact_store: LocalArtifactStore,
        *,
        acquirer: DocumentAcquirer | None = None,
        parser: PDFParser | None = None,
        indexer: EvidenceIndexer | None = None,
        verifier: ClaimVerifier | None = None,
    ) -> None:
        self.store = store
        self.artifact_store = artifact_store
        self.acquirer = acquirer or DocumentAcquirer()
        self.parser = parser or PDFParser()
        self.indexer = indexer or EvidenceIndexer()
        self.verifier = verifier
        self.activity = ActivityCoordinator.for_artifact_root(artifact_store.root)

    def import_pdf(
        self,
        run_id: str,
        citation_key: str,
        source_path: Path,
    ) -> DocumentRecord:
        with self.activity.resume_execution(run_id):
            recover_import(self.store, self.artifact_store, run_id)
            return self._import_pdf(run_id, citation_key, source_path)

    def _import_pdf(
        self,
        run_id: str,
        citation_key: str,
        source_path: Path,
    ) -> DocumentRecord:
        run = self.store.get_run(run_id)
        if (
            run.status != RunStatus.WAITING
            or run.current_stage != WorkflowStage.AWAITING_EVIDENCE_REVIEW
        ):
            raise ValueError("PDF import is not available at this workflow stage")
        source_path = Path(source_path).expanduser().resolve()
        if not source_path.is_file():
            raise FileNotFoundError(source_path)
        existing = self.store.get_document(run_id, citation_key)
        if existing is None:
            raise ValueError("citation_key is not present in this run's document manifest")
        with source_path.open("rb") as source:
            content = source.read(self.acquirer.max_pdf_bytes + 1)
        final_path = document_relative_path(citation_key)
        staging_root = self.artifact_store.path_for(run_id, "documents/.staging")
        staging_root.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=staging_root) as directory:
            prefix = f"documents/.staging/{Path(directory).name}"
            staging_path = f"{prefix}/{final_path}"
            acquired = self.acquirer.import_pdf(
                run_id,
                citation_key,
                content,
                self.artifact_store,
                source_label=existing.source_url,
                relative_path=staging_path,
            )
            language = saved_language(self.artifact_store, run_id, store=self.store)
            try:
                staged = parse_source(
                    self.parser, acquired, self.artifact_store, language,
                    lambda: self.store.get_run(run_id).status == RunStatus.CANCELLED,
                )
            except OCRUnavailable as exc:
                raise ValueError(str(exc)) from exc
            except InterruptedError:
                raise ValueError("PDF import cancelled; previous evidence was kept") from None
            parsed = replace(
                staged,
                document=replace(staged.document, relative_path=final_path,
                                 has_abstract=existing.has_abstract),
            )
            chunks = self.indexer.build(parsed)
            documents = [
                parsed.document if doc.citation_key == citation_key else doc
                for doc in self.store.list_documents(run_id)
            ]
            old_chunks = self.store.list_evidence_chunks(run_id)
            # Mirror SQLite ordering, excluding every passage of the replaced PDF.
            candidate_chunks = sorted(
                [chunk for chunk in old_chunks if chunk.citation_key != citation_key]
                + list(chunks),
                key=lambda chunk: (chunk.citation_key, chunk.page_start, chunk.chunk_id),
            )
            claims = self._latest_claims(run_id)
            verifications: tuple[ClaimVerification, ...] = ()
            blocking_count = 0
            # A replacement must not overwrite other PDFs' extraction warnings.
            index_path = "evidence/index_manifest.json"
            warnings = {}
            if self.artifact_store.exists(run_id, index_path):
                previous = self.artifact_store.read_json(run_id, index_path)
                warnings = {
                    entry["document_id"]: entry["quality_warnings"]
                    for entry in previous["documents"] if "quality_warnings" in entry
                }
            warnings[parsed.document.document_id] = list(parsed.quality_warnings)
            updates = self._manifests(documents, candidate_chunks, warnings)
            updates[f"evidence/parsed/{citation_key}.json"] = parsed.to_dict()
            if claims:
                verifications, report, feedback = self._verify(
                    run_id, claims, documents, candidate_chunks
                )
                blocking_count = int(report["blocking_count"])
                updates["evidence/claim_verification.json"] = report
                updates["evidence/latest_feedback.json"] = feedback

            updates.update(self._history(existing, old_chunks))
            files = {final_path: self.artifact_store.path_for(run_id, staging_path)}
            for path, data in updates.items():
                staged_path = f"{prefix}/{path}"
                if isinstance(data, bytes):
                    artifact = self.artifact_store.write_bytes(run_id, staged_path, data)
                else:
                    artifact = self.artifact_store.write_json(run_id, staged_path, data)
                files[path] = artifact.absolute_path

            transaction = self.store.document_import_transaction(
                parsed.document, chunks, tuple(claim.claim_id for claim in claims),
                verifications, blocking_count, previous_document_id=existing.document_id,
            )
            publish_import(
                self.store, self.artifact_store, existing, parsed.document,
                prefix, files, transaction,
            )
        return parsed.document

    def _latest_claims(self, run_id: str) -> tuple[AtomicClaim, ...]:
        claims = self.store.list_claims(run_id)
        latest_version = max(
            (claim.draft_version for claim in claims),
            default=0,
        )
        return tuple(
            claim for claim in claims if claim.draft_version == latest_version
        )

    def _verify(
        self,
        run_id: str,
        claims: tuple[AtomicClaim, ...],
        documents: list[DocumentRecord],
        chunks: list[EvidenceChunk],
    ) -> tuple[tuple[ClaimVerification, ...], dict[str, object], dict[str, object]]:
        try:
            verifier = self.verifier
            if verifier is None:
                from src.literature_review.verification.factory import load_verifier

                verifier = load_verifier(self.store, self.artifact_store, run_id)
            # Semantic and adjudication calls open their own per-role agent spans.
            with track_stage(self.store, run_id, WorkflowStage.CLAIM_VERIFICATION):
                results = tuple(verifier.verify(claims, documents, chunks))
                if any(c.requires_citation for c in claims) and not complete_results(
                    claims, results
                ):
                    raise ValueError("PDF verification returned incomplete evidence results")
                report = verifier.report(claims, results)
                feedback = verifier.feedback(claims, results)
                return results, report, feedback
        except APIClientError:
            raise ValueError(
                "PDF verification failed. The previous evidence was kept. Retry the import."
            ) from None
        except RuntimeError:
            if self.store.get_run(run_id).status == RunStatus.CANCELLED:
                raise ValueError("PDF import cancelled; previous evidence was kept") from None
            raise

    def _history(
        self,
        document: DocumentRecord,
        old_chunks: list[EvidenceChunk],
    ) -> dict[str, object]:
        run_id = document.run_id
        chunks = tuple(
            chunk for chunk in old_chunks if chunk.document_id == document.document_id
        )
        history: dict[str, object] = {}
        archived_pdf_path: str | None = None
        if (
            document.relative_path
            and self.artifact_store.exists(run_id, document.relative_path)
        ):
            archived_pdf_path = (
                f"documents/history/{document.document_id}.pdf"
            )
            history[archived_pdf_path] = self.artifact_store.read_bytes(
                run_id, document.relative_path
            )
        if archived_pdf_path or chunks:
            history[f"evidence/history/documents/{document.document_id}.json"] = {
                "document": document.to_dict(),
                "archived_pdf_path": archived_pdf_path,
                "chunks": [chunk.to_dict() for chunk in chunks],
            }
        return history

    @staticmethod
    def _manifests(
        documents: list[DocumentRecord],
        chunks: list[EvidenceChunk],
        warnings: dict[str, list[str]],
    ) -> dict[str, object]:
        chunk_counts: dict[str, int] = {}
        for chunk in chunks:
            chunk_counts[chunk.document_id] = (
                chunk_counts.get(chunk.document_id, 0) + 1
            )
        summaries = []
        for document in documents:
            summary = {
                **document.to_dict(),
                "chunk_count": chunk_counts.get(document.document_id, 0),
            }
            if document.document_id in warnings:
                summary["quality_warnings"] = warnings[document.document_id]
            summaries.append(summary)
        return {
            "evidence/document_manifest.json": {
                "document_count": len(documents),
                "acquired_count": sum(
                    document.status.value in {"acquired", "parsed", "low_quality"}
                    for document in documents
                ),
                "documents": [document.to_dict() for document in documents],
            },
            "evidence/index_manifest.json": {
                "document_count": len(documents),
                "chunk_count": len(chunks),
                "documents": summaries,
                "chunks": [chunk.to_dict() for chunk in chunks],
            },
        }


__all__ = ["DocumentImportService", "recover_import"]
