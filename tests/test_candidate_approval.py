from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from src.literature_review.discovery.approval import ApprovalService
from src.literature_review.models import (
    CandidatePaper,
    CandidateStatus,
    CorpusDecision,
    ResearchRun,
    RunStatus,
    ScreeningRecommendation,
    SearchQuery,
    WorkflowStage,
    utc_now_iso,
)
from src.literature_review.storage import (
    CandidateNotFoundError,
    SQLiteResponseCache,
    SQLiteWorkflowStore,
)


def candidate(
    candidate_id: str = "cand_one",
    provenance=("arxiv:2304.03442",),
) -> CandidatePaper:
    return CandidatePaper(
        candidate_id=candidate_id,
        title="Novel Reflective Memory Agents",
        authors=("Joon Sung Park",),
        year=2023,
        venue="UIST",
        abstract="Agent memory.",
        doi="10.1145/3586183.3606763",
        arxiv_id="2304.03442",
        semantic_scholar_id=None,
        source_urls=("https://arxiv.org/abs/2304.03442",),
        open_access_pdf_url=None,
        provenance=provenance,
        recommendation=ScreeningRecommendation.INCLUDE,
        relevance_score=0.9,
        status=CandidateStatus.PENDING,
    )


class CandidateRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = TemporaryDirectory()
        self.path = Path(self.tmp.name) / "workflow.db"
        self.store = SQLiteWorkflowStore(self.path)
        self.store.initialize()
        self.run = ResearchRun.create("Memory agents")
        self.store.create_run(self.run)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_queries_and_candidates_survive_reopen(self) -> None:
        query = SearchQuery("q1", "memory", "arxiv", 10, None, None)
        self.store.save_search_query(self.run.run_id, query)
        self.store.upsert_candidate(self.run.run_id, candidate())
        reopened = SQLiteWorkflowStore(self.path)
        reopened.initialize()
        self.assertEqual(reopened.list_search_queries(self.run.run_id), [query])
        self.assertEqual(reopened.list_candidates(self.run.run_id), [candidate()])

    def test_candidate_upsert_preserves_cross_provider_provenance(self) -> None:
        self.store.upsert_candidate(self.run.run_id, candidate())
        self.store.upsert_candidate(
            self.run.run_id,
            candidate(provenance=("semantic_scholar:s2-paper",)),
        )
        stored = self.store.get_candidate(self.run.run_id, "cand_one")
        self.assertEqual(
            stored.provenance,
            ("arxiv:2304.03442", "semantic_scholar:s2-paper"),
        )

    def test_decisions_are_append_only_and_update_candidate_status(self) -> None:
        self.run = replace(
            self.run,
            status=RunStatus.WAITING,
            current_stage=WorkflowStage.AWAITING_CORPUS_APPROVAL,
            updated_at=utc_now_iso(),
        )
        self.store.update_run(self.run)
        self.store.upsert_candidate(self.run.run_id, candidate())
        decision = CorpusDecision.create(
            self.run.run_id,
            "cand_one",
            CandidateStatus.APPROVED,
            "Core evidence",
            "human",
        )
        details = {
            "category": "memory mechanism",
            "contribution": "Introduces reflective memory.",
            "tags": ["memory", "reflection"],
        }
        self.store.append_corpus_decision(decision, details=details)
        self.assertEqual(
            self.store.get_candidate(self.run.run_id, "cand_one").status,
            CandidateStatus.APPROVED,
        )
        self.assertEqual(
            self.store.list_corpus_decisions(self.run.run_id),
            [(decision, details)],
        )

    def test_unknown_candidate_decision_is_rejected(self) -> None:
        self.run = replace(
            self.run,
            status=RunStatus.WAITING,
            current_stage=WorkflowStage.AWAITING_CORPUS_APPROVAL,
            updated_at=utc_now_iso(),
        )
        self.store.update_run(self.run)
        decision = CorpusDecision.create(
            self.run.run_id,
            "cand_missing",
            CandidateStatus.REJECTED,
            "Not relevant",
            "human",
        )
        with self.assertRaises(CandidateNotFoundError):
            self.store.append_corpus_decision(decision)

    def test_sqlite_response_cache_expires_values(self) -> None:
        now = [100.0]
        cache = SQLiteResponseCache(self.path, clock=lambda: now[0])
        cache.put("arxiv:key", b"body", ttl_seconds=10)
        self.assertEqual(cache.get("arxiv:key"), b"body")
        now[0] = 111.0
        self.assertIsNone(cache.get("arxiv:key"))

    def test_sqlite_response_cache_prunes_unrelated_expired_values(self) -> None:
        now = [100.0]
        cache = SQLiteResponseCache(self.path, clock=lambda: now[0])
        cache.put("old:key", b"old", ttl_seconds=10)
        now[0] = 111.0
        cache.put("new:key", b"new", ttl_seconds=10)

        self.assertEqual(cache.prune_expired(), 0)
        self.assertIsNone(cache.get("old:key"))
        self.assertEqual(cache.get("new:key"), b"new")


class ApprovalServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = SQLiteWorkflowStore(self.root / "workflow.db")
        self.store.initialize()
        self.run = ResearchRun.create("Memory agents")
        self.run = replace(
            self.run,
            status=RunStatus.WAITING,
            current_stage=WorkflowStage.AWAITING_CORPUS_APPROVAL,
            updated_at=utc_now_iso(),
        )
        self.store.create_run(self.run)
        self.store.upsert_candidate(self.run.run_id, candidate())
        self.service = ApprovalService(self.store)
        self.seed = self.root / "seed.json"
        self.seed.write_text("[]", encoding="utf-8")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_approval_requires_writer_visible_metadata(self) -> None:
        with self.assertRaisesRegex(ValueError, "category"):
            self.service.approve(
                self.run.run_id,
                "cand_one",
                reason="Useful",
                category="",
                contribution="Contribution",
                tags=("memory",),
            )

    def test_decision_is_rejected_outside_approval_gate(self) -> None:
        active = replace(
            self.run,
            status=RunStatus.ACTIVE,
            current_stage=WorkflowStage.DISCOVERING,
            updated_at=utc_now_iso(),
        )
        self.store.update_run(active)

        with self.assertRaisesRegex(
            RuntimeError,
            "waiting for corpus approval",
        ):
            self.service.reject(
                self.run.run_id,
                "cand_one",
                reason="Outside scope",
            )

    def _approve(self, candidate_id="cand_one") -> None:
        self.service.approve(
            self.run.run_id,
            candidate_id,
            reason="Core evidence",
            category="memory mechanism",
            contribution="Introduces reflective agent memory.",
            tags=("memory", "reflection"),
        )

    def test_seed_duplicate_keeps_original_record_and_approval_trail(self) -> None:
        self._approve()
        seed_path = Path(__file__).resolve().parents[1] / "data" / "papers.json"
        seed = json.loads(seed_path.read_text(encoding="utf-8"))
        decisions = self.store.list_corpus_decisions(self.run.run_id)

        records = self.service.build_approved_corpus(self.run.run_id, seed_path)

        self.assertEqual(records, seed)
        self.assertIn("park2023generative", [row["citation_key"] for row in records])
        self.assertEqual(self.store.list_corpus_decisions(self.run.run_id), decisions)
        self.assertEqual(decisions[0][1]["candidate_snapshot"], candidate().to_dict())

    def test_seed_matches_identifiers_and_secondary_source_urls(self) -> None:
        item = replace(
            candidate(),
            source_urls=("https://example.org/primary", "https://example.org/Paper"),
        )
        self.store.upsert_candidate(self.run.run_id, item)
        self._approve()
        seed_path = Path(__file__).resolve().parents[1] / "data" / "papers.json"
        original = json.loads(seed_path.read_text(encoding="utf-8"))[0]
        for fields in (
            {"doi": "DOI: 10.1145/3586183.3606763"},
            {"url": "https://dx.doi.org/10.1145/3586183.3606763?ref=pub"},
            {"arxiv_id": "arXiv:2304.03442v3"},
            {"url": "https://arxiv.org/pdf/2304.03442v2.pdf#page=3"},
            {"url": "https://EXAMPLE.org:443/Paper/?utm_source=test#abstract"},
        ):
            with self.subTest(fields=fields):
                seed = [{**original, **fields}]
                self.seed.write_text(json.dumps(seed), encoding="utf-8")
                self.assertEqual(
                    self.service.build_approved_corpus(self.run.run_id, self.seed),
                    seed,
                )

    def test_late_bridge_links_earlier_approval_to_seed(self) -> None:
        self._approve()
        bridge = replace(
            candidate("z_bridge"),
            arxiv_id=None,
            source_urls=("https://example.org/seed",),
        )
        self.store.upsert_candidate(self.run.run_id, bridge)
        self._approve(bridge.candidate_id)
        records = self.service.build_approved_corpus(self.run.run_id, self.seed)
        self.assertEqual(len(records), 1)
        seed = [{**records[0], "citation_key": "original", "url": bridge.source_urls[0]}]
        self.seed.write_text(json.dumps(seed), encoding="utf-8")
        self.assertEqual(self.service.build_approved_corpus(self.run.run_id, self.seed), seed)

    def test_malformed_optional_pdf_does_not_block_approval(self) -> None:
        item = replace(candidate(), open_access_pdf_url="https://example.org:bad/paper.pdf")
        self.store.upsert_candidate(self.run.run_id, item)
        self._approve()
        records = self.service.build_approved_corpus(self.run.run_id, self.seed)
        self.assertEqual([row["url"] for row in records], list(item.source_urls))

    def test_appended_papers_are_indexed_by_all_identifiers_and_urls(self) -> None:
        self._approve()
        for name, doi, url in (
            ("two", candidate().doi, "https://example.org/second"),
            ("three", "10.1000/other", "https://arxiv.org/pdf/2304.03442v3.pdf"),
            ("unique", "10.1000/new", "https://example.org/unique"),
        ):
            item = replace(candidate(name), doi=doi, arxiv_id=None, source_urls=(url,))
            self.store.upsert_candidate(self.run.run_id, item)
            self._approve(name)

        records = self.service.build_approved_corpus(self.run.run_id, self.seed)

        self.assertEqual(
            [row["citation_key"] for row in records],
            ["park2023novel", "park2023novela"],
        )
        self.assertEqual(records[1]["url"], "https://example.org/unique")
        self.assertEqual(len(self.store.list_corpus_decisions(self.run.run_id)), 4)

    def test_appended_url_match_preserves_distinct_paper_queries(self) -> None:
        for name, url in (
            ("a", "https://example.org/read?id=1"),
            ("b", "https://EXAMPLE.org/read/?id=1#abstract"),
            ("c", "https://example.org/read?id=2"),
        ):
            item = replace(
                candidate(name),
                doi=None,
                arxiv_id=None,
                semantic_scholar_id=name,
                source_urls=(url,),
            )
            self.store.upsert_candidate(self.run.run_id, item)
            self._approve(name)

        records = self.service.build_approved_corpus(self.run.run_id, self.seed)
        self.assertEqual(
            [row["url"] for row in records],
            ["https://example.org/read?id=1", "https://example.org/read?id=2"],
        )

    def test_only_approved_candidate_enters_validated_corpus(self) -> None:
        self._approve()
        records = self.service.build_approved_corpus(self.run.run_id, self.seed)

        added = next(
            record
            for record in records
            if record["title"] == "Novel Reflective Memory Agents"
        )
        self.assertTrue(added["citation_key"].startswith("park2023"))
        self.assertEqual(
            added["evidence"],
            "metadata verified; full-text verification pending",
        )
        decision, details = self.store.list_corpus_decisions(self.run.run_id)[0]
        self.assertEqual(decision.status, CandidateStatus.APPROVED)
        self.assertEqual(
            details["candidate_fingerprint"],
            candidate().approval_fingerprint(),
        )
        self.assertEqual(
            details["candidate_snapshot"]["title"],
            "Novel Reflective Memory Agents",
        )

    def test_material_change_after_approval_requires_reapproval(self) -> None:
        self.service.approve(
            self.run.run_id,
            "cand_one",
            reason="Core evidence",
            category="memory mechanism",
            contribution="Introduces reflective agent memory.",
            tags=("memory", "reflection"),
        )

        changed = replace(candidate(), title="Corrected Reflective Memory Agents")
        self.store.upsert_candidate(self.run.run_id, changed)

        current = self.store.get_candidate(self.run.run_id, "cand_one")
        self.assertEqual(current.status, CandidateStatus.PENDING)
        records = self.service.build_approved_corpus(self.run.run_id, self.seed)
        self.assertNotIn(changed.title, [item["title"] for item in records])

        self.service.approve(
            self.run.run_id,
            "cand_one",
            reason="Reviewed corrected metadata",
            category="memory mechanism",
            contribution="Introduces reflective agent memory.",
            tags=("memory", "reflection"),
        )
        records = self.service.build_approved_corpus(self.run.run_id, self.seed)
        self.assertIn(changed.title, [item["title"] for item in records])

    def test_nonmaterial_screening_change_preserves_approval(self) -> None:
        self.service.approve(
            self.run.run_id,
            "cand_one",
            reason="Core evidence",
            category="memory mechanism",
            contribution="Introduces reflective agent memory.",
            tags=("memory",),
        )

        rescored = replace(
            candidate(provenance=("semantic_scholar:s2-paper",)),
            relevance_score=0.8,
            recommendation=ScreeningRecommendation.REVIEW,
        )
        self.store.upsert_candidate(self.run.run_id, rescored)

        current = self.store.get_candidate(self.run.run_id, "cand_one")
        self.assertEqual(current.status, CandidateStatus.APPROVED)
        self.assertEqual(current.relevance_score, 0.8)

    def test_partial_provider_record_does_not_invalidate_approval(self) -> None:
        richer = replace(candidate(), semantic_scholar_id="s2-paper")
        self.store.upsert_candidate(self.run.run_id, richer)
        self.service.approve(
            self.run.run_id,
            "cand_one",
            reason="Core evidence",
            category="memory mechanism",
            contribution="Introduces reflective agent memory.",
            tags=("memory",),
        )

        partial = replace(candidate(), semantic_scholar_id=None)
        self.store.upsert_candidate(self.run.run_id, partial)

        current = self.store.get_candidate(self.run.run_id, "cand_one")
        self.assertEqual(current.status, CandidateStatus.APPROVED)
        self.assertEqual(current.semantic_scholar_id, "s2-paper")

    def test_rejected_candidate_never_enters_corpus(self) -> None:
        self.service.reject(
            self.run.run_id,
            "cand_one",
            reason="Outside scope",
        )
        records = self.service.build_approved_corpus(self.run.run_id, self.seed)
        self.assertNotIn(
            "Novel Reflective Memory Agents",
            [item["title"] for item in records],
        )


if __name__ == "__main__":
    unittest.main()
