from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from hashlib import sha256
import inspect
import json
from pathlib import Path
import re
from typing import Any, Protocol

from src.literature_review.api import APIClientError
from src.literature_review.config import AgentRuntimeConfig
from src.literature_review.discovery.approval import ApprovalService
from src.literature_review.discovery.service import (
    AllProvidersFailedError,
    DiscoveryService,
)
from src.literature_review.corpus import load_papers
from src.literature_review.documents.ocr import OCRUnavailable
from src.literature_review.documents.options import parse_source
from src.literature_review.documents import (
    DocumentAcquirer,
    DocumentRecord,
    DocumentStatus,
    EvidenceChunk,
    EvidenceIndexer,
    PDFParser,
)
from src.literature_review.models import CandidateStatus
from src.literature_review.models import WorkflowStage
from src.literature_review.orchestrator import Orchestrator
from src.literature_review.observability import track_agent
from src.literature_review.workflow.research_loop import assess_panel, record_corpus, research_progress
from src.literature_review.workflow.research_stages import proposal_result
from src.literature_review.plugins import AgentFactory, build_agent_factory
from src.literature_review.workflow.engine import (
    RetryableStageError,
    StageWaitingError,
    StageContext,
    StageResult,
)
from src.literature_review.verification import (
    ClaimExtractor,
    ClaimVerifier,
)
from src.literature_review.verification.factory import build_verifier
from src.literature_review.verification.feedback import (
    complete_results, current_decisions, validate_decision, writer_feedback,
)
from src.literature_review.verification.settings import VerificationSettings


class OrchestratorRunner(Protocol):
    def run(self) -> dict[str, Any]: ...


OrchestratorFactory = Callable[..., OrchestratorRunner]


class QualityGateRejectedError(RuntimeError):
    """Raised when review iterations end without an accepted draft."""


class PlanningHandler:
    def __init__(
        self,
        *,
        discovery_enabled: bool = False,
        full_text_enabled: bool = False,
    ) -> None:
        self.discovery_enabled = discovery_enabled
        self.full_text_enabled = full_text_enabled

    def __call__(self, context: StageContext) -> StageResult:
        request = {
            "topic": context.run.topic,
            "corpus_path": str(context.corpus_path.resolve()),
            "runtime_config": dict(context.runtime_config),
        }
        outputs = {"inputs/research_request.json": request}
        profile = context.review_profile
        if profile is not None:
            outputs["inputs/research_plan.json"] = profile.to_dict()
            context.workflow_store.append_event(
                context.run.run_id, "plan_approved",
                {"profile": profile.profile, "version": profile.version,
                 "plan_sha256": profile.fingerprint}, WorkflowStage.PLANNING,
            )
        return StageResult(
            next_stage=(
                WorkflowStage.DISCOVERING
                if self.discovery_enabled
                else (
                    WorkflowStage.ACQUIRING_DOCUMENTS
                    if self.full_text_enabled
                    else WorkflowStage.DRAFTING
                )
            ),
            output_artifacts=outputs,
        )


class DiscoveryHandler:
    def __init__(self, service: DiscoveryService) -> None:
        self.service = service

    def __call__(self, context: StageContext) -> StageResult:
        try:
            outcome = self.service.run(
                context.run,
                context.artifact_store,
                context.workflow_store,
                cancellation_check=context.is_cancelled,
            )
        except AllProvidersFailedError as exc:
            raise RetryableStageError(str(exc)) from exc
        except Exception:
            context.workflow_store.fail_active_discovery_attempts(context.run.run_id)
            raise
        return StageResult(
            next_stage=WorkflowStage.SCREENING,
            output_artifacts=outcome.output_artifacts,
        )


class ScreeningHandler:
    def __call__(self, context: StageContext) -> StageResult:
        candidates = context.workflow_store.list_candidates(
            context.run.run_id,
            status=CandidateStatus.PENDING,
        )
        if not candidates:
            return StageResult(
                next_stage=WorkflowStage.AWAITING_CORPUS_APPROVAL,
                output_artifacts={
                    "discovery/screening_summary.json": {
                        "pending_candidate_count": 0,
                        "candidate_ids": [],
                        "review_required": True,
                        "reason": "zero_candidate_discovery",
                    }
                },
                waiting_reason="discovery produced no candidate papers",
            )
        return StageResult(
            next_stage=WorkflowStage.AWAITING_CORPUS_APPROVAL,
            output_artifacts={
                "discovery/screening_summary.json": {
                    "pending_candidate_count": len(candidates),
                    "candidate_ids": [
                        candidate.candidate_id for candidate in candidates
                    ],
                    "review_required": True,
                    "reason": "candidate_corpus_approval",
                }
            },
            waiting_reason="candidate corpus approval required",
        )


class ApprovalGateHandler:
    def __init__(
        self,
        approval_service: ApprovalService,
        *,
        full_text_enabled: bool = False,
    ) -> None:
        self.approval_service = approval_service
        self.full_text_enabled = full_text_enabled

    def __call__(self, context: StageContext) -> StageResult:
        pending = context.workflow_store.list_candidates(
            context.run.run_id,
            status=CandidateStatus.PENDING,
        )
        if pending:
            raise ValueError(f"{len(pending)} candidate decisions are still pending")
        records = self.approval_service.build_approved_corpus(
            context.run.run_id,
            context.corpus_path,
        )
        if not records:
            raise StageWaitingError("Approve at least one paper or retry discovery before drafting.")
        record_corpus(context, records)
        return StageResult(
            next_stage=(
                WorkflowStage.ACQUIRING_DOCUMENTS
                if self.full_text_enabled
                else WorkflowStage.DRAFTING
            ),
            output_artifacts={
                "discovery/approved_corpus.json": records,
            },
        )


class DocumentAcquisitionHandler:
    def __init__(self, acquirer: DocumentAcquirer | None = None) -> None:
        self.acquirer = acquirer or DocumentAcquirer()

    def __call__(self, context: StageContext) -> StageResult:
        corpus_path = _materialize_corpus(context)
        papers = load_papers(corpus_path)
        outputs: dict[str, Any] = {}
        manifest = []
        run_id = context.run.run_id
        existing = {}
        # Even a round with no approved additions revisits acquisition.
        if context.runtime_config.get("research_budget") and context.workflow_store.get_checkpoint(
            run_id, WorkflowStage.INDEXING_EVIDENCE
        ):
            existing = {
                doc.citation_key: doc
                for doc in context.workflow_store.list_documents(run_id)
                if doc.status in {
                    DocumentStatus.ACQUIRED, DocumentStatus.PARSED, DocumentStatus.LOW_QUALITY,
                }
            }
        for paper in papers:
            if context.is_cancelled():
                break
            previous = existing.get(paper["citation_key"])
            if previous is not None:
                from src.literature_review.documents import resolve_pdf_url

                if (previous.access_method == "downloaded"
                        and previous.source_url != resolve_pdf_url(paper)):
                    raise ValueError(f"PDF source changed for {previous.citation_key}")
                pdf = context.artifact_store.read_bytes(run_id, previous.relative_path)
                if sha256(pdf).hexdigest() != previous.sha256:
                    raise ValueError(f"PDF SHA-256 mismatch for {previous.citation_key}")
                outputs[previous.relative_path] = pdf
                manifest.append(previous.to_dict())
                continue
            result = self.acquirer.acquire(
                context.run.run_id,
                paper,
                context.artifact_store,
            )
            abstract = paper.get("abstract")
            has_abstract = paper.get("has_abstract") is True or (
                isinstance(abstract, str) and bool(abstract.strip())
            )
            document = replace(result.document, has_abstract=has_abstract)
            context.workflow_store.put_document(document)
            manifest.append(document.to_dict())
            if result.downloaded and result.document.relative_path:
                outputs[result.document.relative_path] = context.artifact_store.read_bytes(
                    context.run.run_id,
                    result.document.relative_path,
                )
        outputs["evidence/document_manifest.json"] = {
            "document_count": len(manifest),
            "acquired_count": sum(
                item["status"] in {"acquired", "parsed", "low_quality"} for item in manifest
            ),
            "documents": manifest,
        }
        return StageResult(
            next_stage=WorkflowStage.INDEXING_EVIDENCE,
            output_artifacts=outputs,
        )


def _archive_changed_chunks(
    context: StageContext, document: DocumentRecord, replacement: tuple[EvidenceChunk, ...],
) -> None:
    previous = context.workflow_store.list_evidence_chunks(
        document.run_id, citation_key=document.citation_key,
    )
    # SQLite and the indexer can return the same passages in different orders.
    if not previous or {c.chunk_id: c for c in previous} == {c.chunk_id: c for c in replacement}:
        return
    snapshot = {"document": document.to_dict(), "chunks": [c.to_dict() for c in previous]}
    content = (json.dumps(snapshot, sort_keys=True, indent=2) + "\n").encode("utf-8")
    digest = sha256(content).hexdigest()
    path = f"evidence/history/documents/{document.document_id}/{digest}.json"
    artifacts = context.artifact_store
    target = artifacts.path_for(document.run_id, path)
    if target != artifacts.root.resolve() / "runs" / document.run_id / path:
        raise ValueError("Invalid evidence history location")
    # Publish atomically under the run lock before SQLite drops the old passages.
    # A retry after an interrupted commit must reuse, never replace, this file.
    if target.exists():
        if artifacts.hash_file(document.run_id, path) != digest:
            raise ValueError(f"Archived evidence checksum mismatch: {path}")
        return
    artifacts.write_bytes(document.run_id, path, content)


class EvidenceIndexingHandler:
    def __init__(
        self,
        parser: PDFParser | None = None,
        indexer: EvidenceIndexer | None = None,
    ) -> None:
        self.parser = parser or PDFParser()
        self.indexer = indexer or EvidenceIndexer()

    def __call__(self, context: StageContext) -> StageResult:
        outputs: dict[str, Any] = {}
        summaries = []
        run_id = context.run.run_id
        parsed_hashes = {}
        if context.runtime_config.get("research_budget"):
            previous = context.workflow_store.get_checkpoint(run_id, WorkflowStage.INDEXING_EVIDENCE)
            if previous and previous.status == "completed":
                parsed_hashes = previous.output_artifact_hashes
        for document in context.workflow_store.list_documents(context.run.run_id):
            if context.is_cancelled():
                break
            # A previous attempt may have committed the index before writing parsed JSON.
            replay = document.status in {DocumentStatus.PARSED, DocumentStatus.LOW_QUALITY}
            if not document.relative_path or (
                not replay and document.status != DocumentStatus.ACQUIRED
            ):
                summaries.append(document.to_dict())
                continue
            source = document
            # Fail the stage before replacing any evidence under a stale source hash.
            digest = context.artifact_store.hash_file(
                context.run.run_id, document.relative_path
            )
            if digest != document.sha256:
                raise ValueError(f"PDF SHA-256 mismatch for {document.citation_key}")
            parsed_path = f"evidence/parsed/{document.citation_key}.json"
            # Reuse only committed parses. Interrupted writes still need replay below.
            if (
                replay and parsed_path in parsed_hashes
                and context.artifact_store.exists(run_id, parsed_path)
                and context.artifact_store.hash_file(run_id, parsed_path) == parsed_hashes[parsed_path]
            ):
                cached = context.artifact_store.read_json(run_id, parsed_path)
                chunks = context.workflow_store.list_evidence_chunks(
                    run_id, citation_key=document.citation_key
                )
                missing_chunks = not chunks and any(page["text"].strip() for page in cached["pages"])
                if cached["document"] == document.to_dict() and not missing_chunks:
                    outputs[parsed_path] = cached
                    summaries.append({
                        **document.to_dict(),
                        "chunk_count": len(chunks),
                        "quality_warnings": cached["quality_warnings"],
                    })
                    continue
            if replay:
                source = replace(
                    document,
                    status=DocumentStatus.ACQUIRED,
                    parser=None,
                    parser_version=None,
                    parse_quality=None,
                    page_count=0,
                    parsed_at=None,
                    error_code=None,
                )
            try:
                parsed = parse_source(
                    self.parser, source, context.artifact_store,
                    context.runtime_config.get("ocr_language"), context.is_cancelled,
                )
                chunks = self.indexer.build(parsed)
            except OCRUnavailable as exc:
                raise RetryableStageError(str(exc)) from exc
            except InterruptedError:
                if context.is_cancelled():
                    break
                raise
            except Exception as exc:
                if replay:
                    # Keep the committed index intact and the stage resumable.
                    raise
                failed = replace(
                    document,
                    status=DocumentStatus.FAILED,
                    error_code=f"parse_failed:{type(exc).__name__}",
                )
                context.workflow_store.put_document(failed)
                summaries.append(failed.to_dict())
                continue
            if context.is_cancelled():
                break
            if replay:
                _archive_changed_chunks(context, document, chunks)
            context.workflow_store.replace_document_with_chunks(parsed.document, chunks)
            outputs[parsed_path] = parsed.to_dict()
            summaries.append(
                {
                    **parsed.document.to_dict(),
                    "chunk_count": len(chunks),
                    "quality_warnings": list(parsed.quality_warnings),
                }
            )
        all_chunks = context.workflow_store.list_evidence_chunks(context.run.run_id)
        outputs["evidence/index_manifest.json"] = {
            "document_count": len(summaries),
            "chunk_count": len(all_chunks),
            "documents": summaries,
            "chunks": [chunk.to_dict() for chunk in all_chunks],
        }
        return StageResult(
            next_stage=WorkflowStage.DRAFTING,
            output_artifacts=outputs,
        )


class DraftingHandler:
    _JSON_ARTIFACTS = (
        "search_report.json",
        "review_report.json",
        "final_verification.json",
        "evaluation_report.json",
        "revision_log.json",
    )
    _TEXT_ARTIFACTS = ("survey.md", "reflection_log.md")

    def __init__(
        self,
        runtime_config: AgentRuntimeConfig | None = None,
        *,
        api_client: Any | None = None,
        orchestrator_factory: OrchestratorFactory = Orchestrator,
        agent_factory: AgentFactory | None = None,
    ) -> None:
        self.runtime_config = runtime_config or AgentRuntimeConfig.from_env()
        self.api_client = api_client
        self.orchestrator_factory = orchestrator_factory
        self.agent_factory = agent_factory
        self.claim_verification_enabled = False

    def enable_claim_verification(self) -> DraftingHandler:
        self.claim_verification_enabled = True
        return self

    def __call__(self, context: StageContext) -> StageResult:
        budget = context.runtime_config.get("research_budget")
        if budget:
            progress = research_progress(context.workflow_store, context.run.run_id)
            rounds = progress["rounds"]
            if rounds and rounds[-1]["status"] in ("pending", "approved"):
                # A committed proposal is authoritative even if the process died
                # before writing its stage checkpoint. Do not repeat paid roles.
                event = next(e for e in reversed(context.workflow_store.list_events(context.run.run_id))
                             if e.event_type == "research_proposed")
                return proposal_result(dict(event.payload), budget["mode"])
        attempt_id = _next_agent_attempt(context)
        attempt_path = f"agent_runs/{attempt_id}"
        output_dir = context.artifact_store.path_for(context.run.run_id, attempt_path)
        output_dir.mkdir(parents=True, exist_ok=False)
        context.artifact_store.write_json(
            context.run.run_id,
            f"{attempt_path}/manifest.json",
            {
                "attempt_id": attempt_id,
                "status": "running",
                "workflow_stage": WorkflowStage.DRAFTING.value,
            },
        )

        def record_agent_event(stage: str, payload: dict[str, Any]) -> None:
            context.workflow_store.append_event(
                context.run.run_id,
                stage if stage.startswith("agent_") else "agent_stage_completed",
                {**payload, "attempt_id": attempt_id, "agent_stage": stage},
                WorkflowStage.DRAFTING,
            )

        try:
            corpus_path = context.corpus_path
            approved_path = "discovery/approved_corpus.json"
            if context.artifact_store.exists(context.run.run_id, approved_path):
                corpus_path = output_dir / "inputs" / "approved_corpus.json"
                corpus_path.parent.mkdir(parents=True, exist_ok=True)
                corpus_path.write_text(
                    context.artifact_store.read_text(context.run.run_id, approved_path),
                    encoding="utf-8",
                )
            kwargs: dict[str, Any] = {
                "corpus_path": corpus_path,
                "output_dir": output_dir,
                "runtime_config": self.runtime_config,
                "run_id": context.run.run_id,
            }
            if context.review_profile is not None:
                kwargs["review_profile"] = context.review_profile
            if _accepts_keyword(self.orchestrator_factory, "checkpoint_dir"):
                kwargs["checkpoint_dir"] = context.artifact_store.path_for(
                    context.run.run_id, "agent_checkpoints"
                )
                kwargs["checkpoint_context"] = {
                    "runtime_config": dict(context.runtime_config),
                    "revision_count": context.run.revision_count,
                    "corpus_version": context.run.corpus_version,
                }
            feedback_path = "evidence/revision_feedback.json"
            if context.artifact_store.exists(context.run.run_id, feedback_path):
                kwargs["initial_review_feedback"] = context.artifact_store.read_json(
                    context.run.run_id,
                    feedback_path,
                )
            if self.api_client is not None:
                kwargs["api_client"] = self.api_client
            if self.agent_factory is not None:
                kwargs["agent_factory"] = self.agent_factory
            if _accepts_keyword(self.orchestrator_factory, "event_callback"):
                kwargs["event_callback"] = record_agent_event
            if self.claim_verification_enabled and _accepts_keyword(
                self.orchestrator_factory,
                "defer_evaluation",
            ):
                kwargs["defer_evaluation"] = True
            if budget:
                def analyze(papers, draft, review):
                    return assess_panel(context, papers, draft, review)

                kwargs["assess_research"] = analyze
                if progress["rounds"]:
                    kwargs["initial_review_feedback"] = {
                        **kwargs.get("initial_review_feedback", {}),
                        "research_gaps": progress["gaps"],
                        "research_stop_reason": progress["stop_reason"],
                    }
            orchestrator = self.orchestrator_factory(**kwargs)
            orchestrator_result = (
                orchestrator.run(max_revision_loops=budget["max_revisions"])
                if budget else orchestrator.run()
            )
            if orchestrator_result.get("status") == "research_proposed" and budget:
                context.artifact_store.write_json(
                    context.run.run_id, f"{attempt_path}/manifest.json",
                    {"attempt_id": attempt_id, "status": "research_proposed",
                     "workflow_stage": WorkflowStage.DRAFTING.value},
                )
                return proposal_result(orchestrator_result["proposal"], budget["mode"])
        except BaseException as exc:
            context.artifact_store.write_json(
                context.run.run_id,
                f"{attempt_path}/manifest.json",
                {
                    "attempt_id": attempt_id,
                    "status": "interrupted" if isinstance(exc, KeyboardInterrupt) else "failed",
                    "workflow_stage": WorkflowStage.DRAFTING.value,
                    "error_type": type(exc).__name__,
                },
            )
            if isinstance(exc, APIClientError):
                if exc.retryable:
                    raise RetryableStageError(
                        _api_error_message(exc, retryable=True)
                    ) from exc
                raise RuntimeError(_api_error_message(exc, retryable=False)) from exc
            raise

        try:
            artifacts: dict[str, Any] = {}
            json_artifacts = self._JSON_ARTIFACTS
            text_artifacts = self._TEXT_ARTIFACTS
            if self.claim_verification_enabled:
                json_artifacts = tuple(
                    filename
                    for filename in json_artifacts
                    if filename != "evaluation_report.json"
                )
                text_artifacts = tuple(
                    filename
                    for filename in text_artifacts
                    if filename != "reflection_log.md"
                )
            for filename in json_artifacts:
                artifacts[f"final/{filename}"] = json.loads(
                    (output_dir / filename).read_text(encoding="utf-8")
                )
            for filename in text_artifacts:
                artifacts[f"final/{filename}"] = (output_dir / filename).read_text(
                    encoding="utf-8"
                )
        except BaseException as exc:
            context.artifact_store.write_json(
                context.run.run_id,
                f"{attempt_path}/manifest.json",
                {
                    "attempt_id": attempt_id,
                    "status": "interrupted" if isinstance(exc, KeyboardInterrupt) else "failed",
                    "workflow_stage": WorkflowStage.DRAFTING.value,
                    "error_type": type(exc).__name__,
                },
            )
            raise

        if orchestrator_result.get("status") != "accepted":
            context.artifact_store.write_json(
                context.run.run_id,
                f"{attempt_path}/manifest.json",
                {
                    "attempt_id": attempt_id,
                    "status": "quality_rejected",
                    "workflow_stage": WorkflowStage.DRAFTING.value,
                },
            )
            for relative_path, content in artifacts.items():
                diagnostic_path = relative_path.replace(
                    "final/",
                    "quality_gate/",
                    1,
                )
                if isinstance(content, str):
                    context.artifact_store.write_text(
                        context.run.run_id,
                        diagnostic_path,
                        content,
                    )
                else:
                    context.artifact_store.write_json(
                        context.run.run_id,
                        diagnostic_path,
                        content,
                    )
            raise QualityGateRejectedError(
                "orchestrator review quality gate was not accepted"
            )

        context.artifact_store.write_json(
            context.run.run_id,
            f"{attempt_path}/manifest.json",
            {
                "attempt_id": attempt_id,
                "status": "completed",
                "workflow_stage": WorkflowStage.DRAFTING.value,
            },
        )

        if budget:
            progress = research_progress(context.workflow_store, context.run.run_id)
            artifacts["research/summary.json"] = {
                key: progress[key] for key in ("budget", "rounds", "gaps", "stop_reason")
            }
        return StageResult(
            next_stage=(
                WorkflowStage.CLAIM_VERIFICATION
                if self.claim_verification_enabled
                else WorkflowStage.COMPLETED
            ),
            output_artifacts=artifacts,
        )


def _next_agent_attempt(context: StageContext) -> str:
    run_root = context.artifact_store.path_for(context.run.run_id, "agent_runs")
    existing = []
    if run_root.is_dir():
        for child in run_root.iterdir():
            match = re.fullmatch(r"attempt_(\d{3,})", child.name)
            if child.is_dir() and match:
                existing.append(int(match.group(1)))
    return f"attempt_{max(existing, default=0) + 1:03d}"


def _accepts_keyword(factory: OrchestratorFactory, name: str) -> bool:
    try:
        signature = inspect.signature(factory)
    except (TypeError, ValueError):
        return False
    return name in signature.parameters or any(
        parameter.kind == inspect.Parameter.VAR_KEYWORD
        for parameter in signature.parameters.values()
    )


class ClaimVerificationHandler:
    def __init__(
        self,
        extractor: ClaimExtractor | None = None,
        verifier: ClaimVerifier | None = None,
        *, settings: VerificationSettings | None = None, api_client=None,
    ) -> None:
        self.extractor = extractor or ClaimExtractor()
        self.verifier = verifier
        self.settings = settings or VerificationSettings()
        self.api_client = api_client

    def __call__(self, context: StageContext) -> StageResult:
        survey = context.artifact_store.read_text(
            context.run.run_id,
            "final/survey.md",
        )
        prior_claims = context.workflow_store.list_claims(context.run.run_id)
        latest_version = max(
            (claim.draft_version for claim in prior_claims),
            default=0,
        )
        candidate_version = max(1, latest_version)
        candidate_claims = self.extractor.extract(
            context.run.run_id,
            survey,
            draft_version=candidate_version,
            review_profile=context.review_profile,
        )
        if not any(claim.requires_citation for claim in candidate_claims):
            raise ValueError("no verifiable claims in the survey body; check the draft format")
        latest_claims = tuple(
            claim
            for claim in prior_claims
            if claim.draft_version == latest_version
        )
        if latest_claims and _claim_content_signature(
            latest_claims
        ) == _claim_content_signature(candidate_claims):
            draft_version = latest_version
            claims = latest_claims
            claims_are_reused = True
        else:
            draft_version = latest_version + 1
            claims_are_reused = False
            claims = (
                candidate_claims
                if draft_version == candidate_version
                else self.extractor.extract(
                    context.run.run_id,
                    survey,
                    draft_version=draft_version,
                    review_profile=context.review_profile,
                )
            )
        documents = tuple(
            context.workflow_store.list_documents(context.run.run_id)
        )
        chunks = tuple(
            context.workflow_store.list_evidence_chunks(context.run.run_id)
        )
        verifier = self.verifier or build_verifier(
            self.settings, context.workflow_store, context.artifact_store, context.run.run_id,
            api_client=self.api_client, cancellation_check=context.is_cancelled,
        )
        try:
            verifications = verifier.verify(claims, documents, chunks)
        except APIClientError as exc:
            error = RetryableStageError if exc.retryable else RuntimeError
            raise error(_api_error_message(exc, retryable=exc.retryable)) from exc
        if not verifications:
            raise ValueError("no verifiable claims returned by the evidence verifier")
        if not complete_results(claims, verifications):
            raise ValueError("incomplete claim verification results")
        if not claims_are_reused:
            context.workflow_store.replace_claims(
                context.run.run_id,
                draft_version,
                claims,
            )
        context.workflow_store.replace_claim_verifications(
            context.run.run_id, [c.claim_id for c in claims], verifications,
        )
        report = verifier.report(claims, verifications)
        feedback = verifier.feedback(claims, verifications)
        return StageResult(
            next_stage=(
                WorkflowStage.EVALUATING
                if report["accepted"]
                else WorkflowStage.AWAITING_EVIDENCE_REVIEW
            ),
            output_artifacts={
                "evidence/claim_verification.json": report,
                "evidence/latest_feedback.json": feedback,
            },
            waiting_reason=(
                None
                if report["accepted"]
                else "claim-level evidence review required"
            ),
        )


class EvidenceReviewGateHandler:
    def __call__(self, context: StageContext) -> StageResult:
        claims = context.workflow_store.list_claims(context.run.run_id)
        latest_version = max(
            (claim.draft_version for claim in claims),
            default=0,
        )
        latest_claim_ids = {
            claim.claim_id for claim in claims if claim.draft_version == latest_version
        }
        verifications = [
            item
            for item in context.workflow_store.list_claim_verifications(
                context.run.run_id
            )
            if item.claim_id in latest_claim_ids
        ]
        latest = [claim for claim in claims if claim.claim_id in latest_claim_ids]
        if not complete_results(latest, verifications):
            raise StageWaitingError("incomplete evidence results; refresh the source documents")
        blocking = [item for item in verifications if item.blocking]
        decisions = context.workflow_store.list_evidence_review_decisions(
            context.run.run_id
        )
        decisions_by_claim = current_decisions(
            context.workflow_store, context.run.run_id, verifications, decisions,
        )
        unresolved = [
            item for item in blocking if item.claim_id not in decisions_by_claim
        ]
        if unresolved:
            raise StageWaitingError(
                f"{len({item.claim_id for item in unresolved})} claim decisions remain"
            )
        progress = research_progress(context.workflow_store, context.run.run_id)
        actions = {key: d.action for key, d in decisions_by_claim.items()}
        changes = {key for key, action in actions.items() if action in ("require_revision", "request_search")}
        ids = sorted(decisions_by_claim[key].decision_id for key in changes)
        # A proposal may have been journalled just before a process exit.
        plan = next((e.payload for e in context.workflow_store.list_events(context.run.run_id)
                     if e.event_type == "research_proposed" and e.payload.get("decision_ids") == ids), None)
        for key, action in actions.items():
            if plan and action == "request_search":
                continue
            try:
                validate_decision(action, [v for v in blocking if v.claim_id == key], progress)
            except ValueError as exc:
                if action == "request_search":
                    raise StageWaitingError(f"{exc}; replace the search request") from exc
                raise
        if changes:
            if "require_revision" in actions.values() and context.run.revision_count >= 2:
                raise StageWaitingError("evidence revision limit reached; refresh sources or start a new run")
            feedback = writer_feedback(latest, verifications)
            feedback = {
                **feedback,
                "issues": [issue for issue in feedback["issues"] if issue["claim_id"] in changes],
                "revision_request_ids": ids,
                "requires_revision": "require_revision" in actions.values(),
                "source_draft_version": latest_version,
            }
            artifacts = {"evidence/revision_feedback.json": feedback}
            if "request_search" in actions.values():
                from src.literature_review.workflow.research_loop import evidence_proposal
                plan = plan or evidence_proposal(context, progress, ids, len(load_papers(_materialize_corpus(context))))
                result = proposal_result(plan, progress["budget"]["mode"])
                return StageResult(result.next_stage, {**artifacts, **result.output_artifacts})
            return StageResult(WorkflowStage.DRAFTING, artifacts)
        return StageResult(
            next_stage=WorkflowStage.EVALUATING,
            output_artifacts={
                "evidence/final_review.json": {
                    "status": (
                        "accepted_with_documented_risk"
                        if "accept_risk" in actions.values()
                        else "accepted_with_acknowledged_conflict" if blocking
                        else "accepted_after_document_refresh"
                    ),
                    "decisions": [
                        decision.to_dict() for decision in decisions_by_claim.values()
                    ],
                    "decision_history": [
                        decision.to_dict() for decision in decisions
                    ],
                }
            },
        )


class EvaluationHandler:
    def __init__(
        self,
        runtime_config: AgentRuntimeConfig | None = None,
        *,
        api_client: Any | None = None,
        agent_factory: AgentFactory | None = None,
    ) -> None:
        self.runtime_config = runtime_config or AgentRuntimeConfig.from_env()
        self.api_client = api_client
        self.agent_factory = agent_factory or build_agent_factory()

    def __call__(self, context: StageContext) -> StageResult:
        evaluator = self.agent_factory.create(
            "evaluation_reflection",
            self.runtime_config,
            self.api_client,
        )
        if context.review_profile is not None:
            evaluator.review_profile = context.review_profile
        search_report = context.artifact_store.read_json(
            context.run.run_id,
            "final/search_report.json",
        )
        review_report = context.artifact_store.read_json(
            context.run.run_id,
            "final/review_report.json",
        )
        final_verification = context.artifact_store.read_json(
            context.run.run_id,
            "final/final_verification.json",
        )
        revision_artifact = context.artifact_store.read_json(
            context.run.run_id,
            "final/revision_log.json",
        )
        revision_log = revision_artifact.get("iterations", [])
        if not isinstance(revision_log, list):
            raise TypeError("revision log iterations must be a list")
        evidence_context = _evaluation_evidence_context(context)
        evaluate = evaluator.evaluate

        def record(event: str) -> None:
            context.workflow_store.append_event(
                context.run.run_id, event, {"agent_id": "evaluation_reflection"},
                WorkflowStage.EVALUATING,
            )

        record("agent_started")
        try:
            options = {"evidence_context": evidence_context} if _accepts_keyword(
                evaluate, "evidence_context"
            ) else {}
            with track_agent("evaluation_reflection"):
                report = evaluate(
                    search_report,
                    review_report,
                    final_verification,
                    revision_log,
                    **options,
                )
            if not isinstance(report, dict):
                raise TypeError("evaluation agent must return an object")
            report = {
                **report,
                "evaluation_scope": "post_evidence",
                "evidence_status": evidence_context["status"],
                "claim_verification": evidence_context,
            }
            reflection = evaluator.to_markdown(report)
        except APIClientError as exc:
            record("agent_failed")
            if exc.retryable:
                raise RetryableStageError(
                    _api_error_message(exc, retryable=True)
                ) from exc
            raise RuntimeError(_api_error_message(exc, retryable=False)) from exc
        except Exception:
            record("agent_failed")
            raise
        record("agent_completed")
        return StageResult(
            next_stage=WorkflowStage.COMPLETED,
            output_artifacts={
                "final/evaluation_report.json": report,
                "final/reflection_log.md": reflection,
            },
        )


def _evaluation_evidence_context(context: StageContext) -> dict[str, Any]:
    claim_report = context.artifact_store.read_json(
        context.run.run_id,
        "evidence/claim_verification.json",
    )
    final_review = None
    if context.artifact_store.exists(context.run.run_id, "evidence/final_review.json"):
        final_review = context.artifact_store.read_json(
            context.run.run_id,
            "evidence/final_review.json",
        )
    status = "accepted" if claim_report.get("accepted") else "unresolved"
    if isinstance(final_review, dict) and isinstance(final_review.get("status"), str):
        status = final_review["status"]
    return {
        "status": status,
        "claim_verification": claim_report,
        "human_review": final_review,
    }


def _claim_content_signature(claims: tuple[Any, ...]) -> tuple[tuple[Any, ...], ...]:
    return tuple(
        (
            claim.text,
            claim.claim_type.value,
            claim.citation_keys,
            claim.section,
            claim.paragraph_index,
            claim.sentence_index,
            claim.original_text,
            claim.clause_index,
            claim.requires_citation,
        )
        for claim in sorted(claims, key=lambda c: c.claim_id)
    )


def _materialize_corpus(context: StageContext) -> Path:
    approved_path = "discovery/approved_corpus.json"
    if not context.artifact_store.exists(context.run.run_id, approved_path):
        return context.corpus_path
    return context.artifact_store.path_for(context.run.run_id, approved_path)


def _api_error_message(exc: APIClientError, *, retryable: bool) -> str:
    label = "retryable" if retryable else "permanent"
    status = f", status={exc.status}" if exc.status is not None else ""
    return f"API provider {label} failure ({exc.code}{status})"


__all__ = [
    "ApprovalGateHandler",
    "ClaimVerificationHandler",
    "DocumentAcquisitionHandler",
    "DiscoveryHandler",
    "DraftingHandler",
    "EvidenceIndexingHandler",
    "EvidenceReviewGateHandler",
    "EvaluationHandler",
    "OrchestratorFactory",
    "OrchestratorRunner",
    "PlanningHandler",
    "QualityGateRejectedError",
    "ScreeningHandler",
]
