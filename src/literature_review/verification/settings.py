from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from typing import Any, Mapping

from src.literature_review.api import load_prompt
from src.literature_review.config import (
    AgentAPISettings,
    AgentConfigurationError,
    AgentRuntimeConfig,
)


def _bounded_int(
    environment: Mapping[str, str], name: str, default: int, low: int, high: int
) -> int:
    raw = environment.get(name, str(default))
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise AgentConfigurationError(f"{name} must be an integer") from None
    if not low <= value <= high:
        raise AgentConfigurationError(f"{name} must be between {low} and {high}")
    return value


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class _Role:
    api: AgentAPISettings = field(repr=False)
    prompt: str = field(repr=False)

    def public_dict(self) -> dict[str, Any]:
        return {
            "model": self.api.model,
            "endpoint_fingerprint": _digest(self.api.api_base_url.rstrip("/")),
            "temperature": self.api.temperature,
            "timeout_seconds": self.api.timeout_seconds,
            "prompt_sha256": _digest(self.prompt),
        }


@dataclass(frozen=True)
class VerificationSettings:
    mode: str = "deterministic"
    top_k: int = 3
    max_retries: int = 2
    semantic_verifier: _Role | None = None
    consistency_reviewer: _Role | None = None

    @classmethod
    def from_env(
        cls, environment: Mapping[str, str], mode: str | None = None
    ) -> VerificationSettings:
        if mode is None:
            mode = environment.get("CLAIM_VERIFICATION_MODE", "deterministic")
        mode = mode.strip().lower() if isinstance(mode, str) else ""
        if mode not in {"deterministic", "hybrid", "hybrid_adjudication"}:
            raise AgentConfigurationError(
                "CLAIM_VERIFICATION_MODE must be deterministic, hybrid or hybrid_adjudication"
            )
        top_k = _bounded_int(environment, "EVIDENCE_TOP_K", 3, 1, 5)
        retries = _bounded_int(environment, "SEMANTIC_VERIFICATION_MAX_RETRIES", 2, 0, 5)
        if mode == "deterministic":
            return cls(mode, top_k, retries)

        runtime = AgentRuntimeConfig.from_env(environment)
        semantic = runtime.optional_api_settings("semantic_verifier", environment)
        reviewer = None
        if mode == "hybrid_adjudication":
            # With a local writer there may be no shared provider to inherit.
            api = runtime.optional_api_settings(
                "consistency_reviewer", environment,
                fallback=None if runtime.api_enabled else semantic,
            )
            reviewer = _Role(api, load_prompt(api.agent_id))
        return cls(
            mode, top_k, retries,
            semantic_verifier=_Role(semantic, load_prompt(semantic.agent_id)),
            consistency_reviewer=reviewer,
        )

    def public_dict(self) -> dict[str, Any]:
        data = {"mode": self.mode, "top_k": self.top_k, "max_retries": self.max_retries}
        for role in (self.semantic_verifier, self.consistency_reviewer):
            if role is not None:
                data[role.api.agent_id] = role.public_dict()
        return data

    def public_pin(self) -> str:
        """Bind a queued start to the public settings without retaining credentials."""
        return _digest(json.dumps(self.public_dict(), sort_keys=True, separators=(",", ":")))


__all__ = ["VerificationSettings"]
