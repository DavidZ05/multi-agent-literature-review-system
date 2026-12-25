from __future__ import annotations

import hashlib
from itertools import islice
import json
import re
from typing import Callable

from src.literature_review.discovery.deduplication import author_surname
from src.literature_review.discovery.normalization import (
    normalize_arxiv_id,
    normalize_doi,
    normalize_space,
    paper_identity_keys,
)
from src.literature_review.discovery.planner import QueryPlanner
from src.literature_review.discovery.service import (
    AllProvidersFailedError,
    DiscoveryOutcome,
    DiscoveryService,
)
from src.literature_review.models import (
    CandidatePaper,
    ProviderPaper,
    ResearchRun,
    SearchQuery,
    WorkflowEvent,
)
from src.literature_review.profiles import ReviewProfile
from src.literature_review.providers.base import SearchProvider
from src.literature_review.storage import LocalArtifactStore, SQLiteWorkflowStore


def _query_texts(queries: list[str]) -> tuple[str, ...]:
    if not isinstance(queries, list) or not 1 <= len(queries) <= 8:
        raise ValueError("supplemental discovery requires 1 to 8 queries")
    texts: dict[str, str] = {}
    for query in queries:
        text = normalize_space(query) if isinstance(query, str) else ""
        if not text or len(text) > 300 or not text.isprintable():
            raise ValueError("invalid supplemental query")
        texts.setdefault(text.casefold(), text)
    return tuple(texts.values())


def _identities(item: CandidatePaper) -> set[str]:
    keys = paper_identity_keys(
        item.doi, item.arxiv_id, (*item.source_urls, item.open_access_pdf_url)
    )
    keys.add(f"candidate:{item.candidate_id}")
    keys.update(f"provider:{value}" for value in item.provenance)
    if item.semantic_scholar_id:
        keys.add(f"s2:{item.semantic_scholar_id.casefold()}")
    return keys


def _validate_paper(paper: ProviderPaper, provider: str) -> None:
    if not isinstance(paper, ProviderPaper) or paper.provider != provider:
        raise ValueError("invalid provider record")
    if not isinstance(paper.authors, (tuple, list)) or not paper.authors or any(
        not isinstance(author, str) or not author_surname(author) for author in paper.authors
    ):
        raise ValueError("invalid paper authors")
    for value in (
        paper.provider_id, paper.title, paper.source_url,
        paper.venue, paper.abstract, paper.doi, paper.arxiv_id,
        paper.semantic_scholar_id, paper.open_access_pdf_url,
    ):
        if value is not None and not isinstance(value, str):
            raise ValueError("invalid paper metadata")
    if paper.year is not None and type(paper.year) is not int:
        raise ValueError("invalid paper year")
    if not (
        normalize_doi(paper.doi)
        or normalize_arxiv_id(paper.arxiv_id)
        or (paper.semantic_scholar_id or "").strip()
    ):
        raise ValueError("missing stable paper identifier")


def _paper_payload(paper: ProviderPaper) -> dict[str, object]:
    # Plugin subclasses can carry private fields or override to_dict().
    return {
        "provider": paper.provider,
        "provider_id": paper.provider_id,
        "title": paper.title,
        "authors": list(paper.authors),
        "year": paper.year,
        "venue": paper.venue,
        "abstract": paper.abstract,
        "doi": paper.doi,
        "arxiv_id": paper.arxiv_id,
        "semantic_scholar_id": paper.semantic_scholar_id,
        "source_url": paper.source_url,
        "open_access_pdf_url": paper.open_access_pdf_url,
    }


class _Journal:
    def __init__(
        self,
        run: ResearchRun,
        artifacts: LocalArtifactStore,
        store: SQLiteWorkflowStore,
        providers: dict[str, SearchProvider],
        plan_id: str,
    ) -> None:
        self.run = run
        self.artifacts = artifacts
        self.store = store
        self.providers = providers
        self.plan_id = plan_id

    @staticmethod
    def new_candidates(
        candidates: list[CandidatePaper], existing: list[CandidatePaper]
    ) -> list[CandidatePaper]:
        # A stronger identifier in a later response can change the generated ID.
        known: set[str] = set()
        for item in existing:
            known.update(_identities(item))
        fresh = []
        for item in candidates:
            keys = _identities(item)
            if keys.isdisjoint(known):
                fresh.append(item)
            known.update(keys)
        return fresh

    def _history(self, key: str) -> list[WorkflowEvent]:
        return [
            event for event in self.store.list_events(self.run.run_id)
            if event.payload.get("plan_id") == self.plan_id
            and event.payload.get("dispatch_key") == key
        ]

    def _fetch(self, query: SearchQuery) -> tuple[ProviderPaper, ...]:
        result = self.providers[query.provider].search(query)
        if result.provider != query.provider or result.query_id != query.query_id:
            raise ValueError("mismatched provider response")
        papers = tuple(islice(result.papers, query.max_results))
        for paper in papers:
            _validate_paper(paper, query.provider)
        return papers

    def search(self, query: SearchQuery) -> tuple[ProviderPaper, ...] | None:
        # Query IDs are attempt-specific. Dispatch identity must survive retries.
        key = hashlib.sha256(
            f"{query.provider}\0{query.text.casefold()}".encode("utf-8")
        ).hexdigest()
        path = f"discovery/supplemental/{self.plan_id}/{key}.json"
        context = {
            "plan_id": self.plan_id,
            "dispatch_key": key,
            "provider": query.provider,
            "query_id": query.query_id,
            "attempt_id": query.attempt_id,
        }

        def emit(name: str, **details: object) -> WorkflowEvent:
            return self.store.append_event(
                self.run.run_id, name, {**context, **details}, self.run.current_stage
            )

        history = self._history(key)
        if not history:
            self.store.save_search_query(self.run.run_id, query)
            intent = emit("query_started")
            # Concurrent resumptions may both have seen an empty history.
            # Only the first committed intent may dispatch.
            history = self._history(key)
            if history and history[0].event_id == intent.event_id:
                try:
                    papers = self._fetch(query)
                    payload = [_paper_payload(paper) for paper in papers]
                except Exception:
                    emit(
                        "provider_failed",
                        error_type="ProviderError",
                        message="Supplemental provider search failed.",
                    )
                    return None
                # Never journal request URLs, headers, or unbounded raw plugin bodies.
                record = self.artifacts.write_json(self.run.run_id, path, payload)
                emit(
                    "query_completed",
                    result_count=len(papers),
                    response_sha256=record.sha256,
                    response_path=path,
                )
                return papers

        completed = next(
            (event for event in history if event.event_type == "query_completed"), None
        )
        if completed is None:
            failed = any(event.event_type == "provider_failed" for event in history)
            emit("supplemental_query_skipped", reason="failed" if failed else "uncertain")
            return None
        try:
            body = self.artifacts.read_bytes(self.run.run_id, path)
            if hashlib.sha256(body).hexdigest() != completed.payload["response_sha256"]:
                raise ValueError("response checksum mismatch")
            records = json.loads(body)
            if (
                not isinstance(records, list)
                or len(records) != completed.payload["result_count"]
            ):
                raise ValueError("invalid response")
            papers = tuple(
                ProviderPaper.from_dict(row) for row in records[:query.max_results]
            )
            for paper in papers:
                _validate_paper(paper, query.provider)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            emit("supplemental_query_skipped", reason="invalid_response")
            return None
        emit("supplemental_query_reused", result_count=len(papers))
        return papers


def run_supplemental(
    *,
    run: ResearchRun,
    artifact_store: LocalArtifactStore,
    workflow_store: SQLiteWorkflowStore,
    providers: dict[str, SearchProvider],
    profile: ReviewProfile | None,
    plan_id: str,
    queries: list[str],
    max_results: int,
    cancellation_check: Callable[[], bool],
) -> DiscoveryOutcome:
    if not isinstance(plan_id, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", plan_id):
        raise ValueError("plan_id must be 64 hex characters")
    if type(max_results) is not int or not 1 <= max_results <= 50:
        raise ValueError("max_results must be between 1 and 50")
    if not callable(cancellation_check):
        raise ValueError("cancellation_check must be callable")
    texts = _query_texts(queries)
    if not isinstance(providers, dict) or any(
        not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", name)
        for name in providers
    ):
        raise ValueError("invalid supplemental provider")
    if not providers:
        raise AllProvidersFailedError("all literature providers failed")
    service = DiscoveryService(
        QueryPlanner(max_results=max_results),
        providers,
        query_texts=texts,
        review_profile=profile,
    )
    return service.run(
        run,
        artifact_store,
        workflow_store,
        cancellation_check=cancellation_check,
        supplemental=_Journal(
            run, artifact_store, workflow_store, service.providers, plan_id.lower()
        ),
    )


__all__ = ["run_supplemental"]
