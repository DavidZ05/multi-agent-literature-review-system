from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path
from typing import Any, Mapping

from src.literature_review.api import OpenAIChatClient
from src.literature_review.config import AgentRuntimeConfig
from src.literature_review.discovery.budget import ResearchBudget
from src.literature_review.discovery import (
    AllProvidersFailedError,
    ApprovalService,
    DiscoveryService,
    QueryPlanner,
)
from src.literature_review.models import ResearchRun, RunStatus, WorkflowStage, utc_now_iso
from src.literature_review.profiles import ReviewProfile
from src.literature_review.plugins import (
    AgentFactory,
    ProviderContext,
    ProviderPluginError,
    ProviderRegistry,
    build_agent_factory,
    build_provider_registry,
)
from src.literature_review.providers import (
    UrllibHttpTransport,
)
from src.literature_review.storage import (
    LocalArtifactStore,
    SQLiteResponseCache,
    SQLiteWorkflowStore,
)
from src.literature_review.workflow.engine import verify_approved_plan
from src.literature_review.workflow.research_stages import SupplementalDiscovery, review_queries
from src.literature_review.workflow import (
    ApprovalGateHandler,
    ClaimVerificationHandler,
    DocumentAcquisitionHandler,
    DiscoveryHandler,
    DraftingHandler,
    EvidenceIndexingHandler,
    EvidenceReviewGateHandler,
    EvaluationHandler,
    PersistentWorkflowEngine,
    PlanningHandler,
    ScreeningHandler,
)

def build_engine(
    store: SQLiteWorkflowStore,
    artifact_root: Path,
    *,
    discovery_enabled: bool = False,
    full_text_enabled: bool = False,
    verification_mode: str | None = None,
    ocr_language: str | None = None,
    providers: tuple[str, ...] = ("arxiv", "semantic_scholar"),
    max_results: int = 10,
    query_texts: tuple[str, ...] = (),
    review_profile: ReviewProfile | None = None,
    research_budget: ResearchBudget | None = None,
    api_client: Any | None = None,
    provider_registry: ProviderRegistry | None = None,
    agent_factory: AgentFactory | None = None,
    environment: Mapping[str, str] | None = None,
) -> PersistentWorkflowEngine:
    providers = tuple(dict.fromkeys(providers))
    if research_budget and research_budget.mode != "off" and not discovery_enabled:
        raise ValueError("supplemental research requires discovery")
    if review_profile and discovery_enabled:
        if query_texts and query_texts != review_profile.queries:
            raise ValueError("discovery queries must match the approved research plan")
        query_texts = review_profile.queries
    environment = os.environ if environment is None else environment
    if not full_text_enabled and verification_mode not in (None, "deterministic"):
        raise ValueError("hybrid verification requires --full-text")
    if ocr_language is not None:
        from src.literature_review.documents.options import validate_ocr
        validate_ocr(ocr_language, full_text_enabled)
    verification_client = api_client
    provider_registry = provider_registry or build_provider_registry()
    agent_factory = agent_factory or build_agent_factory()
    runtime_config = AgentRuntimeConfig.from_env(environment)
    if runtime_config.active_backend == "api" and api_client is None:
        api_client = OpenAIChatClient()
    drafting_handler = DraftingHandler(
        runtime_config,
        api_client=api_client,
        agent_factory=agent_factory,
    )
    if full_text_enabled:
        drafting_handler.enable_claim_verification()
    handlers = {
        WorkflowStage.PLANNING: PlanningHandler(
            discovery_enabled=discovery_enabled,
            full_text_enabled=full_text_enabled,
        ),
        WorkflowStage.DRAFTING: drafting_handler,
    }
    workflow_config = runtime_config.public_dict()
    if ocr_language is not None:
        workflow_config["ocr_language"] = ocr_language
    if review_profile is not None:
        workflow_config["research_plan"] = review_profile.to_dict()
        workflow_config["plan_sha256"] = review_profile.fingerprint
    selected_provider_plugins = [
        option
        for option in provider_registry.options()
        if discovery_enabled and option["id"] in providers
    ]
    workflow_config.update(
        {
            "discovery_enabled": discovery_enabled,
            "full_text_enabled": full_text_enabled,
            "discovery_providers": list(providers),
            "discovery_max_results": max_results,
            "discovery_query_texts": list(query_texts),
            "provider_plugins": selected_provider_plugins,
            "agent_plugins": agent_factory.manifest(),
        }
    )
    if discovery_enabled:
        transport = UrllibHttpTransport()
        cache = SQLiteResponseCache(store.path)
        context = ProviderContext(transport, cache, environment)
        provider_instances = {
            provider_id: provider_registry.create(provider_id, context)
            for provider_id in providers
        }
        approval = ApprovalService(store)
        if research_budget and research_budget.mode != "off":
            workflow_config["research_budget"] = research_budget.to_dict()
            handlers[WorkflowStage.AWAITING_RESEARCH_APPROVAL] = review_queries
            handlers[WorkflowStage.SUPPLEMENTAL_DISCOVERY] = SupplementalDiscovery(provider_instances)
        handlers.update(
            {
                WorkflowStage.DISCOVERING: DiscoveryHandler(
                    DiscoveryService(
                        QueryPlanner(max_results=max_results),
                        provider_instances,
                        query_texts=query_texts,
                        review_profile=review_profile,
                    )
                ),
                WorkflowStage.SCREENING: ScreeningHandler(),
                WorkflowStage.AWAITING_CORPUS_APPROVAL: ApprovalGateHandler(
                    approval,
                    full_text_enabled=full_text_enabled,
                ),
            }
        )
    if full_text_enabled:
        from src.literature_review.verification.settings import VerificationSettings
        verification = VerificationSettings.from_env(environment, verification_mode)
        workflow_config["verification"] = verification.public_dict()
        handlers.update(
            {
                WorkflowStage.ACQUIRING_DOCUMENTS: DocumentAcquisitionHandler(),
                WorkflowStage.INDEXING_EVIDENCE: EvidenceIndexingHandler(),
                WorkflowStage.CLAIM_VERIFICATION: ClaimVerificationHandler(
                    settings=verification, api_client=verification_client,
                ),
                WorkflowStage.AWAITING_EVIDENCE_REVIEW: EvidenceReviewGateHandler(),
                WorkflowStage.EVALUATING: EvaluationHandler(
                    runtime_config,
                    api_client=api_client,
                    agent_factory=agent_factory,
                ),
            }
        )
    return PersistentWorkflowEngine(
        store,
        LocalArtifactStore(artifact_root),
        handlers,
        runtime_config=workflow_config,
    )


def load_resume_budget(artifact_store: LocalArtifactStore, run_id: str) -> ResearchBudget | None:
    if not artifact_store.exists(run_id, "inputs/research_request.json"):
        return None
    request = artifact_store.read_json(run_id, "inputs/research_request.json")
    if not isinstance(request, dict) or not isinstance(request.get("runtime_config", {}), dict):
        raise ValueError("invalid saved research request")
    config = request.get("runtime_config", {})
    if "research_budget" not in config:
        return None
    return ResearchBudget.from_dict(config["research_budget"])


def load_resume_profile(
    artifact_store: LocalArtifactStore, run_id: str,
) -> ReviewProfile | None:
    if not artifact_store.exists(run_id, "inputs/research_request.json"):
        return None
    request = artifact_store.read_json(run_id, "inputs/research_request.json")
    if not isinstance(request, dict) or not isinstance(request.get("runtime_config", {}), dict):
        raise ValueError("invalid saved research request")
    config = request.get("runtime_config", {})
    if "research_plan" not in config and "plan_sha256" not in config:
        return None
    profile = ReviewProfile.from_dict(config.get("research_plan"))
    if profile.topic != request.get("topic") or profile.fingerprint != config.get("plan_sha256"):
        raise ValueError("saved research plan does not match the approved request")
    return profile


def load_resume_settings(
    artifact_store: LocalArtifactStore,
    run_id: str,
    *,
    provider_registry: ProviderRegistry | None = None,
) -> tuple[bool, tuple[str, ...], int]:
    request = artifact_store.read_json(run_id, "inputs/research_request.json")
    if not isinstance(request, dict):
        raise TypeError("stored research request must be an object")
    config = request.get("runtime_config", {})
    if not isinstance(config, dict):
        raise TypeError("stored runtime_config must be an object")

    enabled = config.get("discovery_enabled", False)
    if not isinstance(enabled, bool):
        raise TypeError("stored discovery_enabled must be a boolean")

    provider_values = config.get(
        "discovery_providers",
        ("arxiv", "semantic_scholar"),
    )
    if (
        not isinstance(provider_values, (list, tuple))
        or any(not isinstance(provider, str) for provider in provider_values)
    ):
        raise TypeError("stored discovery_providers must be a list of strings")
    providers = tuple(provider_values)
    provider_registry = provider_registry or build_provider_registry()
    unknown_providers = set(providers) - set(provider_registry.names())
    if unknown_providers:
        unknown = sorted(unknown_providers)[0]
        raise ProviderPluginError(
            f"stored discovery_providers contains unavailable provider: {unknown}"
        )
    if enabled and not providers:
        raise ValueError("stored discovery_providers must be nonempty")

    max_results = config.get("discovery_max_results", 10)
    if isinstance(max_results, bool) or not isinstance(max_results, int):
        raise TypeError("stored discovery_max_results must be an integer")
    if not 1 <= max_results <= 50:
        raise ValueError("stored discovery_max_results must be between 1 and 50")
    return enabled, providers, max_results


def load_resume_query_texts(
    artifact_store: LocalArtifactStore,
    run_id: str,
) -> tuple[str, ...]:
    try:
        request = artifact_store.read_json(run_id, "inputs/research_request.json")
    except FileNotFoundError:
        return ()
    if not isinstance(request, dict):
        raise TypeError("stored research request must be an object")
    config = request.get("runtime_config", {})
    if not isinstance(config, dict):
        raise TypeError("stored runtime_config must be an object")
    values = config.get("discovery_query_texts", ())
    if (
        not isinstance(values, (list, tuple))
        or any(not isinstance(value, str) or not value.strip() for value in values)
    ):
        raise TypeError("stored discovery_query_texts must be a list of strings")
    return tuple(dict.fromkeys(value.strip() for value in values))


def load_resume_full_text(
    artifact_store: LocalArtifactStore,
    run_id: str,
) -> bool:
    try:
        request = artifact_store.read_json(run_id, "inputs/research_request.json")
    except FileNotFoundError:
        return False
    if not isinstance(request, dict):
        raise TypeError("stored research request must be an object")
    config = request.get("runtime_config", {})
    if not isinstance(config, dict):
        raise TypeError("stored runtime_config must be an object")
    enabled = config.get("full_text_enabled", False)
    if not isinstance(enabled, bool):
        raise TypeError("stored full_text_enabled must be a boolean")
    return enabled


def load_resume_ocr_language(artifact_store: LocalArtifactStore, run_id: str) -> str | None:
    from src.literature_review.documents.options import saved_language
    return saved_language(artifact_store, run_id)


def load_resume_verification_mode(artifact_store: LocalArtifactStore, run_id: str) -> str | None:
    if not load_resume_full_text(artifact_store, run_id):
        return None
    config = artifact_store.read_json(run_id, "inputs/research_request.json")["runtime_config"]
    if "verification" not in config:
        return "deterministic"
    settings = config["verification"]
    if not isinstance(settings, dict) or settings.get("mode") not in (
        "deterministic", "hybrid", "hybrid_adjudication"
    ):
        raise ValueError("invalid saved verification mode")
    return settings["mode"]


def retry_discovery(
    store: SQLiteWorkflowStore,
    artifact_root: Path,
    run_id: str,
    *,
    providers: tuple[str, ...],
    max_results: int,
    query_texts: tuple[str, ...] = (),
    provider_registry: ProviderRegistry | None = None,
    environment: Mapping[str, str] | None = None,
) -> ResearchRun:
    environment = os.environ if environment is None else environment
    provider_registry = provider_registry or build_provider_registry()
    unknown = set(providers) - set(provider_registry.names())
    if unknown:
        raise ProviderPluginError(f"unknown provider: {sorted(unknown)[0]}")
    if not providers:
        raise ValueError("providers must be nonempty")
    if not 1 <= max_results <= 50:
        raise ValueError("max_results must be between 1 and 50")
    normalized_queries = tuple(
        dict.fromkeys(query.strip() for query in query_texts if query.strip())
    )

    previous = store.get_run(run_id)
    if any(event.event_type == "research_proposed" for event in store.list_events(run_id)):
        raise ValueError("manual retries are unavailable during supplemental research")
    allowed = (
        previous.status == RunStatus.WAITING
        and previous.current_stage == WorkflowStage.AWAITING_CORPUS_APPROVAL
    ) or (
        previous.status == RunStatus.RETRY_WAIT
        and previous.current_stage == WorkflowStage.DISCOVERING
    )
    if not allowed:
        raise ValueError("discovery can only be retried from its review or retry gate")

    artifact_store = LocalArtifactStore(artifact_root)
    profile = load_resume_profile(artifact_store, run_id)
    verify_approved_plan(store, artifact_store, previous, profile)
    if profile and not normalized_queries:
        normalized_queries = profile.queries

    active = replace(
        previous,
        status=RunStatus.ACTIVE,
        current_stage=WorkflowStage.DISCOVERING,
        updated_at=utc_now_iso(),
    )
    if not store.compare_and_update_run(
        active,
        expected_status=previous.status,
        expected_stage=previous.current_stage,
    ):
        raise ValueError("run changed while discovery retry was starting")
    store.append_event(
        run_id,
        "discovery_retry_started",
        {
            "providers": list(providers),
            "query_texts": list(normalized_queries),
            "max_results": max_results,
            "return_status": previous.status.value,
            "return_stage": previous.current_stage.value,
        },
        WorkflowStage.DISCOVERING,
    )

    transport = UrllibHttpTransport()
    cache = SQLiteResponseCache(store.path)
    context = ProviderContext(transport, cache, environment)
    instances = {
        provider_id: provider_registry.create(provider_id, context)
        for provider_id in providers
    }
    service = DiscoveryService(
        QueryPlanner(max_results=max_results),
        instances,
        query_texts=normalized_queries,
        review_profile=profile,
    )
    try:
        outcome = service.run(
            active,
            artifact_store,
            store,
            cancellation_check=lambda: (
                store.get_run(run_id).status == RunStatus.CANCELLED
            ),
        )
    except AllProvidersFailedError:
        target = replace(
            previous,
            status=(
                RunStatus.WAITING
                if previous.current_stage == WorkflowStage.AWAITING_CORPUS_APPROVAL
                else RunStatus.RETRY_WAIT
            ),
            updated_at=utc_now_iso(),
        )
        store.compare_and_update_run(
            target,
            expected_status=RunStatus.ACTIVE,
            expected_stage=WorkflowStage.DISCOVERING,
        )
        store.append_event(
            run_id,
            "discovery_retry_wait",
            {"reason": "all literature providers failed"},
            target.current_stage,
        )
        return store.get_run(run_id)
    except Exception:
        store.fail_active_discovery_attempts(run_id)
        store.compare_and_update_run(
            replace(previous, updated_at=utc_now_iso()),
            expected_status=RunStatus.ACTIVE,
            expected_stage=WorkflowStage.DISCOVERING,
        )
        raise

    for relative_path, content in outcome.output_artifacts.items():
        if isinstance(content, str):
            artifact_store.write_text(run_id, relative_path, content)
        else:
            artifact_store.write_json(run_id, relative_path, content)
    current = store.get_run(run_id)
    if current.status == RunStatus.CANCELLED or outcome.cancelled:
        return current
    waiting = replace(
        current,
        status=RunStatus.WAITING,
        current_stage=WorkflowStage.AWAITING_CORPUS_APPROVAL,
        updated_at=utc_now_iso(),
    )
    if not store.compare_and_update_run(
        waiting,
        expected_status=RunStatus.ACTIVE,
        expected_stage=WorkflowStage.DISCOVERING,
    ):
        return store.get_run(run_id)
    store.append_event(
        run_id,
        "discovery_retry_completed",
        {"attempt_id": outcome.attempt.attempt_id},
        WorkflowStage.AWAITING_CORPUS_APPROVAL,
    )
    return waiting


__all__ = [
    "build_engine",
    "load_resume_query_texts",
    "load_resume_profile",
    "load_resume_budget",
    "load_resume_full_text",
    "load_resume_verification_mode",
    "load_resume_ocr_language",
    "load_resume_settings",
    "retry_discovery",
]
