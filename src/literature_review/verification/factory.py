"""Build the verifier for a pinned run, including per-assessment retry checkpoints."""
from __future__ import annotations

import os

from src.literature_review.models import RunStatus, WorkflowStage
from src.literature_review.observability import track_agent
from .semantic import SemanticVerifier
from .settings import VerificationSettings
from .verifier import ClaimVerifier, fingerprint


def pinned_settings(store, artifacts, run_id, created=None):
    if created is None:
        created = next((e.payload for e in store.list_events(run_id)
                        if e.event_type == "run_created"), {})
    path = "inputs/research_request.json"
    expected = created.get("verification")
    if not artifacts.exists(run_id, path):
        if expected is None:
            return None
        raise ValueError("missing original verification settings")
    saved = artifacts.read_json(run_id, path).get("runtime_config", {}).get("verification")
    if expected != saved or (expected is not None and
                             artifacts.hash_file(run_id, path) != created.get("request_sha256")):
        raise ValueError("verification settings do not match the original research request")
    return expected


def _legacy_digest(request):
    # v4 changed local scoring, not the semantic payload. Keep the current
    # role, prompt hashes, settings, claim and ordered evidence in the key.
    passages = request["passages"]
    if request["version"] != "deterministic-v4" or not passages or any(
        p["evidence_grade"] != "A" or p["provenance"] for p in passages
    ):
        return None
    return fingerprint({
        **request,
        "version": "deterministic-v3",
        "passages": [
            {k: v for k, v in p.items() if k not in ("evidence_grade", "provenance")}
            for p in passages
        ],
    })


class _CheckpointedSemantic:
    def __init__(self, model, store, artifacts, run_id, cancellation_check):
        self.model, self.store, self.artifacts = model, store, artifacts
        self.run_id, self.cancelled = run_id, cancellation_check
        self.saved = {
            event.payload["digest"]: event.payload["sha256"]
            for event in store.list_events(run_id)
            if event.event_type == "semantic_assessment_saved"
        }

    def assess(self, claim, key, chunks, *, adjudicate=False):
        if self.cancelled and self.cancelled():
            raise RuntimeError("evidence verification cancelled")
        role = "consistency_reviewer" if adjudicate else "semantic_verifier"
        request = {
            "version": ClaimVerifier.VERSION, "role": role, "claim": claim.to_dict(),
            "citation": key, "settings": self.model.settings.public_dict(),
            "passages": [chunk.to_dict() for chunk in chunks],
        }
        digest = fingerprint(request)
        # Never fall back past a damaged current checkpoint, or write a v3 key.
        candidate = digest if digest in self.saved else _legacy_digest(request)
        if candidate is not None and candidate in self.saved:
            path = f"evidence/checkpoints/{candidate}.json"
            if (self.artifacts.exists(self.run_id, path)
                    and self.artifacts.hash_file(self.run_id, path) == self.saved[candidate]):
                with track_agent(role, reused=True):
                    return self.artifacts.read_json(self.run_id, path)
        result = self.model.assess(claim, key, chunks, adjudicate=adjudicate)
        path = f"evidence/checkpoints/{digest}.json"
        record = self.artifacts.write_json(self.run_id, path, result)
        self.store.append_event(self.run_id, "semantic_assessment_saved",
                                {"digest": digest, "sha256": record.sha256},
                                WorkflowStage.CLAIM_VERIFICATION)
        self.saved[digest] = record.sha256
        return result


def build_verifier(settings, store, artifacts, run_id, *, api_client=None, cancellation_check=None):
    semantic = None
    if settings.mode != "deterministic":
        semantic = _CheckpointedSemantic(
            SemanticVerifier(settings, api_client), store, artifacts, run_id, cancellation_check,
        )
    return ClaimVerifier(settings=settings, semantic=semantic, cancellation_check=cancellation_check)


def load_verifier(store, artifact_store, run_id):
    saved = pinned_settings(store, artifact_store, run_id)
    if saved is None:
        return ClaimVerifier()
    settings = VerificationSettings.from_env(os.environ, saved["mode"])
    if settings.public_dict() != saved:
        raise ValueError("restore the original verification configuration before importing a PDF")
    return build_verifier(
        settings, store, artifact_store, run_id,
        cancellation_check=lambda: store.get_run(run_id).status == RunStatus.CANCELLED,
    )
