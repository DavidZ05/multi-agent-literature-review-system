import math
import unittest
from types import SimpleNamespace

from src.literature_review.documents import DocumentStatus, EvidenceChunk
from src.literature_review.verification import CitationScopedRetriever, ClaimExtractor, ClaimVerifier


_RUN = "run_" + "a" * 32


def _extract(text):
    return ClaimExtractor().extract(_RUN, text, draft_version=1)


def _chunk(page, text, key="paper"):
    return EvidenceChunk.create(
        run_id=_RUN,
        document_id="doc_" + "b" * 32,
        document_sha256="c" * 64,
        citation_key=key,
        section=None,
        page_start=page,
        page_end=page,
        text=text,
        char_start=0,
        char_end=len(text),
        settings_fingerprint="d" * 64,
    )


class AtomicExtractionTests(unittest.TestCase):
    def test_contrast_does_not_inherit_negation(self):
        first, second = _extract(
            "The model never improved precision [one] but reduced latency [two]."
        )
        self.assertEqual(first.text, "The model never improved precision")
        self.assertEqual(second.text, "The model reduced latency.")
        self.assertEqual(second.citation_keys, ("two",))

    def test_metric_first_conflicts_retain_dataset(self):
        for first, second, conflict in [
            ("Accuracy improved on ImageNet", "Accuracy decreased on ImageNet", True),
            ("Accuracy on ImageNet improved", "Accuracy decreased on ImageNet", True),
            ("Accuracy improved on ImageNet", "Accuracy decreased on COCO", False),
            ("Accuracy improved on CIFAR-10", "Accuracy decreased on CIFAR-100", False),
            ("Accuracy improved", "Accuracy decreased", True),
        ]:
            with self.subTest(first=first, second=second):
                claims = _extract(f"{first} [one]. {second} [two].")
                chunks = [_chunk(i, c.text, c.citation_keys[0]) for i, c in enumerate(claims, 1)]
                docs = [SimpleNamespace(
                    run_id=_RUN, citation_key=c.citation_key, document_id=c.document_id,
                    status=DocumentStatus.PARSED, sha256="c" * 64, parser_version="test",
                ) for c in chunks]
                verifier = ClaimVerifier()
                results = verifier.verify(claims, docs, chunks)
                self.assertEqual(len(results), 2)
                for result in results:
                    self.assertEqual(result.status.value, "supported")
                    self.assertEqual(bool(result.audit.get("conflicts")), conflict)
                self.assertEqual(verifier.report(claims, results)["accepted"], not conflict)

    def test_positions_subject_and_explicit_citations(self):
        sentence = (
            "MemGPT improves long-term reasoning [one], reduces memory costs "
            "and outperforms baseline agents [two] [three]."
        )
        claims = _extract(sentence + " It stores records.")
        self.assertEqual([c.text for c in claims], [
            "MemGPT improves long-term reasoning",
            "MemGPT reduces memory costs",
            "MemGPT outperforms baseline agents.",
            "It stores records.",
        ])
        self.assertEqual([c.citation_keys for c in claims], [("one",), (), ("two", "three"), ()])
        self.assertEqual([c.original_text for c in claims[:3]], [sentence] * 3)
        self.assertEqual([c.sentence_index for c in claims], [0, 0, 0, 1])
        self.assertEqual([c.clause_index for c in claims], [0, 1, 2, 0])
        self.assertTrue(all(c.requires_citation for c in claims))

    def test_inline_citation_is_neither_removed_nor_copied(self):
        claims = _extract("Smith et al. [one] report gains and show improvements [two].")
        self.assertEqual([c.text for c in claims], [
            "Smith et al. [one] report gains", "Smith et al. show improvements.",
        ])
        self.assertEqual([c.citation_keys for c in claims], [("one",), ("two",)])

    def test_subject_and_polarity_follow_the_local_predicate(self):
        for sentence, expected in [
            ("MemGPT may not improve recall or reduce costs.", "MemGPT may not reduce costs."),
            ("MemGPT may not improve recall but reduce costs.", "MemGPT may reduce costs."),
            ("MemGPT does not improve recall but reduces costs.", "MemGPT reduces costs."),
            ("MemGPT has not improved recall but reduces costs.", "MemGPT reduces costs."),
            ("MemGPT may improve recall and be used offline.", "MemGPT may be used offline."),
            ("MemGPT may not have improved recall or reduced costs.",
             "MemGPT may not have reduced costs."),
            ("MemGPT was shown to improve recall and reduce costs.",
             "MemGPT was shown to reduce costs."),
            ("MemGPT improves recall but does not reduce costs.", "MemGPT does not reduce costs."),
            ("MemGPT may improve recall and might reduce costs.", "MemGPT might reduce costs."),
            ("MemGPT improves recall and Method B reduces costs.", "Method B reduces costs."),
            ("MemGPT never improves recall and reduces costs.", "MemGPT never reduces costs."),
            ("When memory is scarce, MemGPT may improve recall and reduce costs.",
             "When memory is scarce, MemGPT may reduce costs."),
        ]:
            with self.subTest(sentence=sentence):
                first, second = _extract(sentence)
                self.assertEqual(second.text, expected)
                self.assertTrue(first.requires_citation)

    def test_citation_keys_are_not_predicates(self):
        first, second = _extract(
            "MemGPT improves latency and precision [support], whereas AlgoB wins [report]."
        )
        self.assertEqual(first.text, "MemGPT improves latency and precision")
        self.assertEqual(first.citation_keys, ("support",))
        self.assertEqual(second.text, "AlgoB wins.")
        self.assertEqual(second.citation_keys, ("report",))

    def test_preserve_lists_scoped_expressions_and_attribution(self):
        for text in [
            "MemGPT improves accuracy, recall and precision.",
            "MemGPT improves accuracy but not recall.",
            "MemGPT improves accuracy or reduces latency.",
            "MemGPT improves accuracy and reduces latency only when memory is scarce.",
            "MemGPT improves results (and reduces costs in simulations).",
            "MemGPT improves [recall](metrics) only on small inputs.",
            "[paper] Reports higher recall.",
            "The model shows that memory may not improve recall and reduce costs.",
        ]:
            with self.subTest(text=text):
                self.assertEqual([c.text for c in _extract(text)], [text])

    def test_bounded_expansion_keeps_the_tail(self):
        sentence = "MemGPT " + ", ".join(f"improves metric {i}" for i in range(80)) + " [last]."
        claims = _extract(sentence)
        self.assertLessEqual(len(claims), 12)
        self.assertIn("metric 79", claims[-1].text)
        self.assertEqual(claims[-1].citation_keys, ("last",))
        self.assertEqual(len({c.claim_id for c in claims}), len(claims))


class RetrievalTests(unittest.TestCase):
    def test_bm25_term_frequency_length_and_scoped_statistics(self):
        chunks = [
            _chunk(1, "memory memory recall"),
            _chunk(2, "unrelated"),
            _chunk(3, "memory " * 20, "other"),
        ]
        hit, = CitationScopedRetriever().retrieve("memory latency memory", "paper", chunks)
        norm = 1.2 * (0.25 + 0.75 * 3 / 2)
        self.assertAlmostEqual(hit.bm25_score, math.log(2) * (2 * 2.2) / (2 + norm))
        self.assertEqual(hit.matched_terms, ("memory",))
        self.assertEqual(hit.claim_coverage, 0.5)
        self.assertIsNone(hit.embedding_score)

    def test_default_reranking_prefers_ordered_phrase_over_bm25_tie(self):
        chunks = [_chunk(1, "recall improves memory"), _chunk(2, "memory improves recall")]
        hits = CitationScopedRetriever().retrieve("memory improves recall", "paper", chunks)
        self.assertEqual([hit.chunk.page_start for hit in hits], [2, 1])
        self.assertEqual(hits[0].bm25_score, hits[1].bm25_score)
        self.assertGreater(hits[0].score, hits[1].score)

    def test_scorer_only_receives_the_scoped_bm25_shortlist(self):
        calls = []

        def similarity(query, passage):
            calls.append((query, passage))
            return 1.0 if passage == "memory page10" else 0.0

        chunks = [_chunk(i, f"memory page{i}") for i in range(12, 0, -1)]
        chunks.extend([_chunk(13, "memory", "other"), _chunk(14, "unrelated")])
        retriever = CitationScopedRetriever(embedding_scorer=similarity)
        hits = retriever.retrieve("memory", "paper", chunks)
        self.assertEqual(calls, [("memory", f"memory page{i}") for i in range(1, 11)])
        self.assertEqual([hit.chunk.page_start for hit in hits], [10, 1, 2, 3, 4])
        self.assertEqual(hits[0].embedding_score, 1.0)
        self.assertEqual(retriever.retrieve("unmatched", "paper", chunks), ())
        self.assertEqual(retriever.retrieve("memory", "missing", chunks), ())
        self.assertEqual(len(calls), 10)

    def test_top_k_applies_after_reranking(self):
        retriever = CitationScopedRetriever(top_k=1, embedding_scorer=lambda q, t: float("new" in t))
        hit, = retriever.retrieve("memory", "paper", [
            _chunk(1, "old memory"), _chunk(2, "new memory"),
        ])
        self.assertEqual(hit.chunk.page_start, 2)
        with self.assertRaises(ValueError):
            CitationScopedRetriever(top_k=0)
