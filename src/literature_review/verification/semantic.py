from __future__ import annotations

from copy import copy
from http.client import IncompleteRead
import re
from typing import Any

from src.literature_review.api import (
    APIClientError,
    APIRequestError,
    APIResponseError,
    OpenAIChatClient,
)
from src.literature_review.citations import CITATION_PATTERN
from src.literature_review.documents.models import EvidenceChunk
from src.literature_review.observability import track_agent, track_api
from src.literature_review.quantities import _NUMBER, numbers
from src.literature_review.verification.models import AtomicClaim
from src.literature_review.verification.settings import VerificationSettings


_NEEDS_QUOTES = {"supported", "partially_supported", "contradicted"}
_VERDICTS = _NEEDS_QUOTES | {"not_found", "uncertain"}
_UNSAFE_REASON = re.compile(
    r"[\d<>{}\[\]_\x60\u9875\u9801]|://|\bpages?\b|\bpp?\.", re.IGNORECASE
)


def _invalid_output() -> APIResponseError:
    return APIResponseError(
        "Semantic verification returned an invalid or ungrounded assessment.",
        code="invalid_semantic_output",
        retryable=False,
    )


def _grounded_quote(text: str, passage: str) -> bool:
    # Compare spans at each literal occurrence. A matching value elsewhere in
    # the passage cannot legitimize a clipped digit, sign, exponent or unit.
    start = passage.find(text)
    if start < 0:
        return False
    quoted = [match.span() for match in _NUMBER.finditer(text)]
    spans = [match.span() for match in _NUMBER.finditer(passage)]
    while start >= 0:
        end = start + len(text)
        overlapping = [(a - start, b - start) for a, b in spans if a < end and b > start]
        if overlapping == quoted:
            return True
        start = passage.find(text, start + 1)
    return False


def _validate_assessment(
    response: object, claim_text: str, passages: dict[str, str]
) -> dict[str, Any]:
    if not isinstance(response, dict) or set(response) != {"status", "quotes", "reason"}:
        raise _invalid_output()
    status, quotes, reason = response["status"], response["quotes"], response["reason"]
    if not isinstance(status, str) or status not in _VERDICTS:
        raise _invalid_output()
    if (
        not isinstance(reason, str)
        or not reason.strip()
        or len(reason) > 500
        or not reason.isprintable()
        or _UNSAFE_REASON.search(reason)
    ):
        raise _invalid_output()
    if (
        not isinstance(quotes, list)
        or len(quotes) > 5
        or (status in _NEEDS_QUOTES and not quotes)
        or (status == "not_found" and quotes)
    ):
        raise _invalid_output()

    verified: list[dict[str, str]] = []
    for quote in quotes:
        if not isinstance(quote, dict) or set(quote) != {"chunk_id", "text"}:
            raise _invalid_output()
        chunk_id, text = quote["chunk_id"], quote["text"]
        if (
            not isinstance(chunk_id, str)
            or chunk_id not in passages
            or not isinstance(text, str)
            or not any(char.isalnum() for char in text)
            or not _grounded_quote(text, passages[chunk_id])
            or quote in verified
        ):
            raise _invalid_output()
        verified.append({"chunk_id": chunk_id, "text": text})

    if status == "supported":
        required = set(numbers(CITATION_PATTERN.sub(" ", claim_text)))
        quoted = {value for quote in verified for value in numbers(quote["text"])}
        if not required <= quoted:
            raise _invalid_output()
    return {"status": status, "quotes": verified, "reason": reason.strip()}


class SemanticVerifier:
    def __init__(self, settings: VerificationSettings, api_client: Any | None = None) -> None:
        self.settings = settings
        # Keep transport retries in one place without changing the shared writer client.
        if isinstance(api_client, OpenAIChatClient):
            api_client = copy(api_client)
            api_client.max_attempts = settings.max_retries + 1
        self.api_client = api_client

    def assess(
        self,
        claim: AtomicClaim,
        citation_key: str,
        chunks: tuple[EvidenceChunk, ...],
        *,
        adjudicate: bool = False,
    ) -> dict[str, Any]:
        role = (
            self.settings.consistency_reviewer if adjudicate else self.settings.semantic_verifier
        )
        if (
            self.settings.mode not in {"hybrid", "hybrid_adjudication"}
            or (adjudicate and self.settings.mode != "hybrid_adjudication")
            or role is None
            or not role.api.api_enabled
        ):
            raise APIClientError(
                "The requested verification role is not enabled.",
                code="verification_disabled", retryable=False,
            )
        selected = chunks[: self.settings.top_k]
        passages = {chunk.chunk_id: chunk.text for chunk in selected}
        if (
            citation_key not in claim.citation_keys
            or not selected
            or len(passages) != len(selected)
            or any(
                chunk.run_id != claim.run_id or chunk.citation_key != citation_key
                for chunk in selected
            )
        ):
            raise APIClientError(
                "Verification requires distinct, run- and citation-scoped evidence.",
                code="invalid_semantic_input", retryable=False,
            )

        # Both roles start from the same minimal evidence, never another role's output.
        payload = {
            "claim": claim.text,
            "citation_key": citation_key,
            "chunks": [
                {"chunk_id": chunk_id, "text": text} for chunk_id, text in passages.items()
            ],
        }
        if self.api_client is None:
            self.api_client = OpenAIChatClient(max_attempts=self.settings.max_retries + 1)
        with track_agent(role.api.agent_id), track_api(role.api.agent_id, role.api.model):
            try:
                response = self.api_client.complete_json(
                    role.api, system_prompt=role.prompt, user_payload=payload
                )
            except (ConnectionError, TimeoutError, IncompleteRead) as exc:
                # A broken response stream can bypass urllib's URLError handling.
                raise APIRequestError(
                    "Semantic verification connection was interrupted.",
                    code="timeout" if isinstance(exc, TimeoutError) else "network_error",
                    retryable=True,
                ) from None
            except (RecursionError, ValueError):
                # The standard JSON decoder can fail outside JSONDecodeError for
                # excessive nesting or integer length.
                raise _invalid_output() from None
            return _validate_assessment(response, claim.text, passages)


__all__ = ["SemanticVerifier"]
