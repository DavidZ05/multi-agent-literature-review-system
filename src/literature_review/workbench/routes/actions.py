"""Validation and actions for JSON mutations."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING

from src.literature_review.planning import ResearchPlanner

from ..jobs import RetryDiscoveryRequest, StartRunRequest, approved_plan, request_budget
from ..request_validation import APIError

if TYPE_CHECKING:
    from ..server import WorkbenchRequestHandler


def preview_plan(handler: WorkbenchRequestHandler) -> tuple[int, object]:
    body = handler._read_json_body()
    handler._require_fields(body, {"topic", "profile"})
    topic = handler._string_field(body, "topic").strip()
    profile = handler._string_field(body, "profile")
    if len(topic) > 250 or profile not in {"memory", "general", "custom"}:
        raise ValueError("invalid topic or profile")
    return 200, ResearchPlanner().plan(topic, profile=profile).to_dict()


def start_run(handler: WorkbenchRequestHandler, body: Mapping[str, object]) -> dict[str, object]:
    required = {"topic", "corpus_path", "discover", "providers", "max_results"}
    optional = {
        "queries", "full_text", "verification_mode", "research_plan",
        "plan_approved", "research_budget", "ocr", "ocr_language",
    }
    if not required <= set(body) or set(body) - required - optional:
        raise APIError(400, "invalid_request", "Request validation failed.")
    ocr = body.get("ocr", False)
    if not isinstance(ocr, bool) or ("ocr_language" in body and not ocr):
        raise ValueError("ocr must be a boolean and is required for ocr_language")
    language = handler._string_field(body, "ocr_language") if "ocr_language" in body else "eng"
    plan = approved_plan(body)
    budget = request_budget(body)
    corpus = body["corpus_path"]
    queries = body.get("queries", [])
    if not isinstance(corpus, str) or not isinstance(queries, list):
        raise ValueError("invalid corpus_path or queries")
    if not isinstance(body["providers"], list):
        raise ValueError("providers must be a list")
    if (
        not corpus.strip()
        and (plan is None or plan.profile == "memory")
        and (budget is None or budget.mode == "off")
    ):
        corpus = handler.server.default_corpus_path
    request = StartRunRequest(
        topic=handler._string_field(body, "topic"),
        corpus_path=Path(corpus) if corpus and corpus.strip() else None,
        discovery_enabled=body["discover"],  # type: ignore[arg-type]
        full_text_enabled=body.get("full_text", False),  # type: ignore[arg-type]
        ocr_language=language if ocr else None,
        verification_mode=(
            handler._string_field(body, "verification_mode")
            if "verification_mode" in body else None
        ),
        providers=body["providers"],  # type: ignore[arg-type]
        max_results=body["max_results"],  # type: ignore[arg-type]
        query_texts=tuple(queries),
        research_plan=plan,
        research_budget=budget,
    )
    return handler.server.job_manager.submit_start(request)


def run_action(
    handler: WorkbenchRequestHandler,
    run_id: str,
    action: str,
    body: Mapping[str, object],
) -> tuple[int, object]:
    if action == "resume":
        handler._require_fields(body, set())
        return 202, handler.server.job_manager.submit_resume(run_id)
    if action == "retry-discovery":
        handler._require_fields(body, {"providers", "max_results", "queries"})
        return 202, handler.server.job_manager.submit_discovery_retry(
            RetryDiscoveryRequest(
                run_id=run_id,
                providers=body["providers"],  # type: ignore[arg-type]
                max_results=body["max_results"],  # type: ignore[arg-type]
                query_texts=body["queries"],  # type: ignore[arg-type]
            )
        )
    if action == "cancel":
        handler._require_fields(body, set())
        return 200, handler.server.workbench_service.cancel_run(run_id)
    if action == "close-discovery":
        handler._require_fields(body, set())
        return 200, handler.server.workbench_service.close_discovery(run_id)
    if action == "research-decision":
        handler._require_fields(body, {"plan_id", "action"})
        return 200, handler.server.workbench_service.decide_research(
            run_id,
            plan_id=handler._string_field(body, "plan_id"),
            action=handler._string_field(body, "action"),
        )
    if action == "evidence-decision":
        fields = {"claim_id", "action", "reason"}
        fingerprints = None
        if "verification_fingerprints" in body:
            fields.add("verification_fingerprints")
            fingerprints = body["verification_fingerprints"]
            if not isinstance(fingerprints, list) or not all(
                isinstance(item, str) for item in fingerprints
            ):
                raise ValueError("verification_fingerprints must be a list of strings")
        handler._require_fields(body, fields)
        return 200, handler.server.workbench_service.decide_evidence(
            run_id,
            handler._string_field(body, "claim_id"),
            handler._string_field(body, "action"),
            handler._string_field(body, "reason"),
            verification_fingerprints=fingerprints,
        )
    if action == "import-pdf":
        handler._require_fields(body, {"citation_key", "pdf_path"})
        return 200, handler.server.workbench_service.import_pdf(
            run_id,
            handler._string_field(body, "citation_key"),
            handler._string_field(body, "pdf_path"),
        )
    if action == "export":
        handler._require_fields(body, {"include_pdfs"})
        include_pdfs = body["include_pdfs"]
        if not isinstance(include_pdfs, bool):
            raise ValueError("include_pdfs must be a boolean")
        return 200, handler.server.workbench_service.export_run(
            run_id,
            include_pdfs=include_pdfs,
        )
    raise APIError(404, "not_found", "The requested resource was not found.")


def candidate_action(
    handler: WorkbenchRequestHandler,
    run_id: str,
    candidate_id: str,
    action: str,
    body: Mapping[str, object],
) -> tuple[int, object]:
    service = handler.server.workbench_service
    if action == "approve":
        handler._require_fields(
            body,
            {"reason", "category", "contribution", "tags"},
        )
        reason = handler._string_field(body, "reason")
        category = handler._string_field(body, "category")
        contribution = handler._string_field(body, "contribution")
        tags = body["tags"]
        if not isinstance(tags, list) or not all(
            isinstance(tag, str) for tag in tags
        ):
            raise ValueError("tags must be a list of strings")
        return 200, service.approve_candidate(
            run_id,
            candidate_id,
            reason,
            category,
            contribution,
            tags,
        )
    if action in {"reject", "defer"}:
        handler._require_fields(body, {"reason"})
        reason = handler._string_field(body, "reason")
        operation = (
            service.reject_candidate
            if action == "reject"
            else service.defer_candidate
        )
        return 200, operation(run_id, candidate_id, reason)
    raise APIError(404, "not_found", "The requested resource was not found.")
