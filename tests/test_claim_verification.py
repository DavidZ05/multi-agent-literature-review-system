from dataclasses import replace
import unittest

from src.literature_review.documents import DocumentRecord, DocumentStatus, EvidenceChunk
from src.literature_review.models import ResearchRun, utc_now_iso
from src.literature_review.verification import (
    CitationScopedRetriever,
    ClaimExtractor,
    ClaimType,
    ClaimVerifier,
    VerificationStatus,
)


class ClaimVerificationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.run = ResearchRun.create("Agent memory")
        acquired = DocumentRecord.acquired(
            self.run.run_id,
            "memorypaper",
            "https://example.test/memory.pdf",
            relative_path="documents/memorypaper.pdf",
            sha256="a" * 64,
            byte_size=100,
            access_method="downloaded",
        )
        self.document = replace(
            acquired,
            status=DocumentStatus.PARSED,
            parser="pdfplumber",
            parser_version="0.11.9",
            parse_quality=0.95,
            page_count=3,
            parsed_at=utc_now_iso(),
        )
        self.chunk = EvidenceChunk.create(
            run_id=self.run.run_id,
            document_id=self.document.document_id,
            document_sha256=self.document.sha256 or "",
            citation_key="memorypaper",
            section="Results",
            page_start=2,
            page_end=2,
            text=(
                "The reflective memory method improved evaluation accuracy and reduced "
                "repeated errors across later agent trials."
            ),
            char_start=100,
            char_end=220,
            settings_fingerprint="c" * 64,
        )

    def test_extractor_records_positions_citations_and_missing_citation(self) -> None:
        markdown = """# Review
## Results
Reflective memory improved evaluation accuracy [memorypaper]. It reduced repeated errors.

## References
- [memorypaper] Example reference.
"""
        claims = ClaimExtractor().extract(self.run.run_id, markdown, draft_version=1)

        self.assertEqual(len(claims), 2)
        self.assertEqual(claims[0].citation_keys, ("memorypaper",))
        self.assertEqual(claims[0].section, "Results")
        self.assertEqual(claims[0].claim_type, ClaimType.FACTUAL)
        self.assertTrue(claims[1].requires_citation)
        self.assertEqual(claims[1].citation_keys, ())

    def test_retrieval_is_strictly_citation_scoped(self) -> None:
        wrong_source = replace(
            self.chunk,
            chunk_id="chunk_" + "b" * 32,
            citation_key="otherpaper",
        )
        hits = CitationScopedRetriever().retrieve(
            "Reflective memory improved evaluation accuracy.",
            "memorypaper",
            (wrong_source, self.chunk),
        )

        self.assertEqual([hit.chunk.chunk_id for hit in hits], [self.chunk.chunk_id])

    def test_compound_sentence_keeps_trailing_citation_on_its_own_clause(self) -> None:
        claims = ClaimExtractor().extract(
            self.run.run_id,
            "## Results\nMemory improved accuracy; however, it increased latency [memorypaper].",
            draft_version=1,
        )

        self.assertEqual(len(claims), 2)
        self.assertEqual(claims[0].citation_keys, ())
        self.assertEqual(claims[1].citation_keys, ("memorypaper",))

    def test_each_atomic_clause_keeps_only_its_explicit_citation(self) -> None:
        claims = ClaimExtractor().extract(
            self.run.run_id,
            (
                "## Results\nMemory improved accuracy [memorypaper]; "
                "latency increased [latencypaper]."
            ),
            draft_version=1,
        )

        self.assertEqual(
            [claim.citation_keys for claim in claims],
            [("memorypaper",), ("latencypaper",)],
        )

    def test_table_rows_do_not_inherit_citations_from_other_rows(self) -> None:
        claims = ClaimExtractor().extract(
            self.run.run_id,
            """## Results
| Finding | Source |
|---|---|
| Memory improved accuracy | [memorypaper] |
| Latency increased | [otherpaper] |
""",
            draft_version=1,
        )

        evidence_claims = [claim for claim in claims if claim.citation_keys]
        self.assertEqual(
            [claim.citation_keys for claim in evidence_claims],
            [("memorypaper",), ("otherpaper",)],
        )

    def test_verifier_supports_grounded_claim_and_blocks_missing_citation(self) -> None:
        claims = ClaimExtractor().extract(
            self.run.run_id,
            "## Results\nReflective memory improved evaluation accuracy [memorypaper]. "
            "It reduced repeated errors.",
            draft_version=1,
        )
        verifier = ClaimVerifier()
        results = verifier.verify(claims, (self.document,), (self.chunk,))

        self.assertEqual(results[0].status, VerificationStatus.SUPPORTED)
        self.assertFalse(results[0].blocking)
        self.assertEqual(results[0].evidence_pages, (2,))
        self.assertEqual(results[1].status, VerificationStatus.MISSING_CITATION)
        self.assertTrue(results[1].blocking)
        report = verifier.report(claims, results)
        self.assertFalse(report["accepted"])
        self.assertEqual(report["blocking_count"], 1)

    def test_quantitative_claims_require_local_ordered_support(self) -> None:
        cases = [
            ("accuracy reached 92%", "accuracy reached 12%"),
            ("accuracy reached 92%", "accuracy reached 192%"),
            ("accuracy reached 92%", "accuracy reached 92"),
            ("accuracy reached 92%", "accuracy improved"),
            ("accuracy reached 92%", "accuracy reached 12%. Recall reached 92%"),
            ("accuracy reached 92%", "accuracy reached 12%. Reflective memory evaluation accuracy reached 92%"),
            ("accuracy reached 92%", "accuracy reached 12% and recall reached 92%"),
            ("accuracy rose from 20% to 80%", "accuracy rose from 80% to 20%"),
            ("accuracy rose by 5%", "accuracy fell by 5%"),
            ("accuracy rose by 5%", "accuracy rose to 5%"),
            ("accuracy rose by 5%", "accuracy rose by 5 percentage points"),
            ("latency was 2.5 ms", "latency was 2.5 s"),
            ("latency was 2.5 ms", "latency was 2.5"),
            ("accuracy changed by -0.5%", "accuracy changed by +0.5%"),
            ("accuracy was 92% and recall 12%", "recall was 92% and accuracy 12%"),
            ("accuracy rose 5% and recall fell 5%", "accuracy fell 5% and recall rose 5%"),
            ("accuracy was 92% and recall 92%", "accuracy and recall were 92%"),
            ("accuracy was at least 92%", "accuracy was at most 92%"),
            ("accuracy improved", "accuracy decreased"),
            ("accuracy improved", "accuracy remained unchanged and recall improved"),
            ("Smith et al. reported 92%", "Jones et al. reported 92%"),
            ("accuracy improved", "recall improved. Reflective memory evaluation accuracy decreased"),
            ("accuracy reached ninety percent", "accuracy reached twelve percent"),
            ("accuracy reached 92%", "overall accuracy reached 92%"),
        ]
        verifier = ClaimVerifier()
        for claim, evidence in cases:
            with self.subTest(claim=claim, evidence=evidence):
                claims = ClaimExtractor().extract(
                    self.run.run_id,
                    f"Reflective memory evaluation {claim} [memorypaper].",
                    draft_version=1,
                )
                chunk = replace(self.chunk, text=f"Reflective memory evaluation {evidence}.")
                results = verifier.verify(claims, [self.document], [chunk])
                self.assertTrue(results[0].blocking)
                self.assertNotEqual(results[0].status, VerificationStatus.SUPPORTED)
                self.assertFalse(verifier.report(claims, results)["accepted"])
                self.assertEqual(results[0].evidence_pages, (2,))

    def test_quantitative_support_accepts_matching_evidence_in_context(self) -> None:
        for claim, evidence in [
            ("accuracy reached 92%", "accuracy reached 92 percent"),
            ("latency was 2.5 ms", "latency was 2.5ms"),
            ("accuracy rose from 20% to 80%", "accuracy rose from 20% to 80%"),
            ("accuracy was 92% and recall 12%", "accuracy was 92% and recall 12%"),
        ]:
            with self.subTest(claim=claim):
                claims = ClaimExtractor().extract(
                    self.run.run_id,
                    f"Reflective memory evaluation {claim} [memorypaper].",
                    draft_version=1,
                )
                chunk = replace(
                    self.chunk,
                    text=f"We ran 10 trials. Reflective memory evaluation {evidence}.",
                )
                result = ClaimVerifier().verify(claims, [self.document], [chunk])[0]
                self.assertEqual(result.status, VerificationStatus.SUPPORTED)
                self.assertFalse(result.blocking)

    def test_unavailable_full_text_is_explicitly_blocking(self) -> None:
        unavailable = DocumentRecord.unavailable(
            self.run.run_id,
            "memorypaper",
            "https://example.test/memory.pdf",
            "http_404",
        )
        claims = ClaimExtractor().extract(
            self.run.run_id,
            "## Results\nReflective memory improved evaluation accuracy [memorypaper].",
            draft_version=1,
        )

        result = ClaimVerifier().verify(claims, (unavailable,), ())[0]

        self.assertEqual(result.status, VerificationStatus.FULL_TEXT_UNAVAILABLE)
        self.assertTrue(result.blocking)

    def test_claim_with_wrong_source_content_is_not_supported(self) -> None:
        claims = ClaimExtractor().extract(
            self.run.run_id,
            "## Results\nThe system achieved ninety percent legal accuracy [memorypaper].",
            draft_version=1,
        )

        result = ClaimVerifier().verify(claims, (self.document,), (self.chunk,))[0]

        self.assertIn(
            result.status,
            {VerificationStatus.NOT_FOUND, VerificationStatus.PARTIALLY_SUPPORTED},
        )
        self.assertTrue(result.blocking)


if __name__ == "__main__":
    unittest.main()
