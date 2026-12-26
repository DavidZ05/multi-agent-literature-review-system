from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import re

from src.literature_review.documents.models import EvidenceChunk
from src.literature_review.documents.parser import ParsedDocument, ParsedPage


@dataclass(frozen=True)
class ChunkingConfig:
    target_words: int = 420
    overlap_words: int = 60

    def __post_init__(self) -> None:
        if self.target_words < 100:
            raise ValueError("target_words must be at least 100")
        if self.overlap_words < 0 or self.overlap_words >= self.target_words:
            raise ValueError("overlap_words must be nonnegative and below target_words")

    @property
    def fingerprint(self) -> str:
        payload = json.dumps(dict(self.__dict__), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class EvidenceIndexer:
    def __init__(self, config: ChunkingConfig | None = None) -> None:
        self.config = config or ChunkingConfig()

    def build(self, parsed: ParsedDocument) -> tuple[EvidenceChunk, ...]:
        document = parsed.document
        if document.sha256 is None:
            raise ValueError("parsed document has no checksum")
        # Never splice across pages: a rejected scan must not bridge two
        # sentences, and each passage must have a single locatable source.
        return tuple(
            chunk for page in parsed.pages
            if page.source in {"native", "ocr"} and page.quality != 0 and page.text.strip()
            for chunk in self._page_chunks(parsed, page)
        )

    def _page_chunks(self, parsed: ParsedDocument, page: ParsedPage) -> tuple[EvidenceChunk, ...]:
        document = parsed.document
        if page.source == "ocr" and (not page.ocr or page.ocr.get("accepted") is not True):
            return ()
        grade = "B" if page.source == "ocr" else "A"
        provenance = {
            "page_number": page.page_number, "source": page.source, "quality": page.quality,
            "ocr": {k: v for k, v in (page.ocr or {}).items()
                    if k in {"engine", "version", "language", "confidence", "accepted", "warning"}},
        }
        settings = hashlib.sha256(json.dumps(
            [self.config.fingerprint, provenance, hashlib.sha256(page.text.encode()).hexdigest()],
            sort_keys=True, allow_nan=False,
        ).encode()).hexdigest()
        chunks: list[EvidenceChunk] = []
        units = self._units((page,))
        # Windows may overlap within a paragraph, never across a section break.
        boundary = 0
        for i in range(1, len(units)):
            gap = page.text[units[i - 1][3] - page.char_start:units[i][2] - page.char_start]
            if gap.count("\n") >= 2:
                chunks.extend(self._windows(document, units[boundary:i], settings, grade, provenance))
                boundary = i
        chunks.extend(self._windows(document, units[boundary:], settings, grade, provenance))
        return tuple(chunks)

    def _windows(self, document, units, settings, grade, provenance):
        chunks = []
        start = 0
        while start < len(units):
            end = min(len(units), start + self.config.target_words)
            window = units[start:end]
            if not window:
                break
            text = " ".join(unit[0] for unit in window).strip()
            if text:
                chunks.append(
                    EvidenceChunk.create(
                        run_id=document.run_id,
                        document_id=document.document_id,
                        document_sha256=document.sha256,
                        citation_key=document.citation_key,
                        section=_section_for(window),
                        page_start=min(unit[1] for unit in window),
                        page_end=max(unit[1] for unit in window),
                        text=text,
                        char_start=window[0][2],
                        char_end=window[-1][3],
                        settings_fingerprint=settings,
                        evidence_grade=grade,
                        provenance=(provenance,),
                    )
                )
            if end == len(units):
                break
            start = end - self.config.overlap_words
        return tuple(chunks)

    @staticmethod
    def _units(pages: tuple[ParsedPage, ...]) -> list[tuple[str, int, int, int, str | None]]:
        units: list[tuple[str, int, int, int, str | None]] = []
        current_section: str | None = None
        for page in pages:
            local_cursor = 0
            for line in page.text.splitlines():
                stripped = line.strip()
                if _looks_like_heading(stripped):
                    current_section = stripped[:160]
                    # Don't discard arbitrary title-case lines: PDF line breaks
                    # can split a subject, a qualifier or even a negation.
                    if re.fullmatch(r"(?:\d+(?:\.\d+)*\.?\s+)?(?:Abstract|Introduction|Methods?|"
                                    r"Results|Discussion|Limitations|Evaluation|Conclusions?)",
                                    stripped, re.I):
                        local_cursor += len(line) + 1
                        continue
                for match in re.finditer(r"\S+", line):
                    start = page.char_start + local_cursor + match.start()
                    end = page.char_start + local_cursor + match.end()
                    units.append(
                        (match.group(0), page.page_number, start, end, current_section)
                    )
                local_cursor += len(line) + 1
        return units


def _looks_like_heading(line: str) -> bool:
    if not line or len(line) > 120 or len(line.split()) > 14:
        return False
    return bool(
        re.match(r"^(?:\d+(?:\.\d+)*\s+)?[A-Z][A-Za-z0-9 ,:()/-]+$", line)
        and not line.endswith((".", ";"))
    )


def _section_for(window: list[tuple[str, int, int, int, str | None]]) -> str | None:
    return next((unit[4] for unit in reversed(window) if unit[4]), None)


__all__ = ["ChunkingConfig", "EvidenceIndexer"]
