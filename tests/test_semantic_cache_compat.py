from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from src.literature_review.documents import EvidenceChunk
from src.literature_review.verification import AtomicClaim, ClaimType
from src.literature_review.verification.factory import build_verifier
from src.literature_review.verification.settings import VerificationSettings
from src.literature_review.verification.verifier import ClaimVerifier, fingerprint


class SemanticCacheCompatibilityTests(unittest.TestCase):
    def setUp(self):
        self.settings = VerificationSettings.from_env({
            "SEMANTIC_VERIFIER_AGENT_API_KEY": "test-only",
            "SEMANTIC_VERIFIER_AGENT_API_BASE_URL": "https://example.test/v1",
            "SEMANTIC_VERIFIER_AGENT_MODEL": "reader",
        }, "hybrid_adjudication")
        self.claim = AtomicClaim.create(
            run_id="run_" + "a" * 32, draft_version=1, text="Recall improved.",
            claim_type=ClaimType.FACTUAL, citation_keys=("study",), section="Results",
            paragraph_index=0, sentence_index=0, requires_citation=True,
        )
        # The persisted v3 record predates page provenance and evidence grades.
        self.legacy = [{
            "chunk_id": "chunk_" + digit * 32, "run_id": self.claim.run_id,
            "document_id": "doc_" + "b" * 32, "citation_key": "study",
            "section": "Results", "page_start": page, "page_end": page,
            "text": text, "token_count": 2, "char_start": start, "char_end": start + len(text),
        } for digit, page, text, start in [
            ("1", 1, "Recall improved.", 0), ("2", 2, "Accuracy increased.", 17),
        ]]
        self.chunks = tuple(EvidenceChunk.from_dict(item) for item in self.legacy)
        self.store, self.artifacts, self.client = Mock(), Mock(), Mock()
        self.store.list_events.return_value = []
        self.artifacts.hash_file.return_value = "saved-hash"
        self.artifacts.read_json.return_value = {
            "status": "uncertain", "quotes": [], "reason": "Saved assessment.",
        }
        self.client.complete_json.return_value = {
            "status": "not_found", "quotes": [], "reason": "New assessment.",
        }

    def save(self, *, role="semantic_verifier", current=False):
        digest = fingerprint({
            "version": ClaimVerifier.VERSION if current else "deterministic-v3",
            "role": role, "claim": self.claim.to_dict(), "citation": "study",
            "settings": self.settings.public_dict(),
            "passages": [c.to_dict() for c in self.chunks] if current else self.legacy,
        })
        self.store.list_events.return_value.append(SimpleNamespace(
            event_type="semantic_assessment_saved", payload={"digest": digest, "sha256": "saved-hash"},
        ))
        return f"evidence/checkpoints/{digest}.json"

    def assess(self, *, settings=None, claim=None, chunks=None, adjudicate=False):
        verifier = build_verifier(
            settings or self.settings, self.store, self.artifacts, self.claim.run_id,
            api_client=self.client,
        )
        return verifier.semantic.assess(
            claim or self.claim, "study", chunks or self.chunks, adjudicate=adjudicate,
        )

    def test_reuse_v3_independently_for_both_roles(self):
        for role in ("semantic_verifier", "consistency_reviewer"):
            path = self.save(role=role)
            result = self.assess(adjudicate=role == "consistency_reviewer")
            self.assertEqual(result, self.artifacts.read_json.return_value)
            self.artifacts.read_json.assert_called_with(self.claim.run_id, path)
        self.client.complete_json.assert_not_called()
        self.artifacts.write_json.assert_not_called()

    def test_current_wins_and_damaged_current_is_not_masked_by_v3(self):
        self.save()
        path = self.save(current=True)
        self.assess()
        self.artifacts.read_json.assert_called_once_with(self.claim.run_id, path)
        self.artifacts.hash_file.return_value = "changed"
        self.assess()
        self.client.complete_json.assert_called_once()
        self.artifacts.write_json.assert_called_once_with(
            self.claim.run_id, path, self.client.complete_json.return_value,
        )

    def test_reject_missing_or_damaged_legacy_artifact(self):
        path = self.save()
        for exists, checksum in [(False, "saved-hash"), (True, "changed")]:
            self.artifacts.exists.return_value = exists
            self.artifacts.hash_file.return_value = checksum
            self.assess()
            self.assertNotEqual(self.artifacts.write_json.call_args.args[1], path)
        self.assertEqual(self.client.complete_json.call_count, 2)
        self.artifacts.read_json.assert_not_called()

    def test_v3_requires_unchanged_role_settings_and_ordered_inputs(self):
        self.save()
        role = self.settings.semantic_verifier
        first, second = self.chunks
        changed_prompt = replace(role, prompt=role.prompt + " Updated.")
        changed_model = replace(role, api=replace(role.api, model="different"))
        for label, changes in [
            ("prompt", {"settings": replace(self.settings, semantic_verifier=changed_prompt)}),
            ("model", {"settings": replace(self.settings, semantic_verifier=changed_model)}),
            ("role", {"adjudicate": True}),
            ("claim", {"claim": replace(self.claim, text="Accuracy improved.")}),
            ("order", {"chunks": (second, first)}),
            ("selection", {"chunks": (first,)}),
            ("text", {"chunks": (replace(first, text="Recall declined."), second)}),
            ("id", {"chunks": (replace(first, chunk_id="chunk_" + "3" * 32), second)}),
            ("ocr", {"chunks": (replace(first, evidence_grade="B", provenance=(
                {"page_number": 1, "source": "ocr", "ocr": {"accepted": True, "confidence": 0.95}},
            )), second)}),
        ]:
            with self.subTest(change=label):
                self.client.reset_mock()
                self.assertEqual(self.assess(**changes), self.client.complete_json.return_value)
                self.client.complete_json.assert_called_once()
        self.artifacts.read_json.assert_not_called()
