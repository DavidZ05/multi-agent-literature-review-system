"""Render a bounded page from a current, run-owned PDF. Never serve PDF paths."""
from __future__ import annotations

from base64 import b64encode
from math import isfinite
from pathlib import Path
import re
from threading import BoundedSemaphore

from src.literature_review.documents.acquisition import document_relative_path
from src.literature_review.documents.render import render_page
from src.literature_review.storage import LocalArtifactStore


_RENDER_SLOTS = BoundedSemaphore(2)


class ViewerBusy(RuntimeError):
    """Both page renderers are occupied; the request can be retried."""


def _native_words(path, number):
    import pdfplumber

    with pdfplumber.open(path, pages=[number]) as pdf:
        page = pdf.pages[0]
        # A crop or rotation can put PDFium and pdfplumber in different frames.
        if page.rotation or page.cropbox != page.mediabox or page.bbox[:2] != (0, 0):
            return []
        width, height = page.width, page.height
        return [(word["text"], [
            word["x0"] / width, word["top"] / height,
            (word["x1"] - word["x0"]) / width, (word["bottom"] - word["top"]) / height,
        ]) for word in page.extract_words()]


def _highlights(path, page, chunk):
    number = page["page_number"]
    if chunk is None or not chunk.page_start <= number <= chunk.page_end:
        return []
    text = page["text"]
    tokens = list(re.finditer(r"\S+", text))
    start, end = chunk.char_start - page["char_start"], chunk.char_end - page["char_start"]
    if chunk.page_start != chunk.page_end or not (0 <= start < end <= len(text)):
        return []
    if (start and not text[start - 1].isspace()) or (end < len(text) and not text[end].isspace()):
        return []
    if " ".join(text[start:end].split()) != chunk.text:
        return []
    if page.get("source") == "ocr":
        ocr = page["ocr"]
        if ocr.get("accepted") is not True or chunk.evidence_grade != "B":
            return []
        # Repeated words can have identical text but different page-local spans.
        records = ocr["boxes"]
        if len(records) != len(tokens):
            return []
        words = []
        for token, record in zip(tokens, records, strict=True):
            left, right = record.get("char_start"), record.get("char_end")
            if type(left) is not int or type(right) is not int or (left, right) != token.span():
                return []
            words.append((record["text"], record["bbox"]))
    elif page.get("source", "native") == "native" and chunk.evidence_grade == "A":
        words = _native_words(path, number)
    else:
        return []
    # Matching the entire ordered page disambiguates repeated words and
    # multi-column layouts. Never draw a best-guess overlay.
    if [token.group() for token in tokens] != [word for word, _ in words]:
        return []
    boxes = []
    for token, (_, box) in zip(tokens, words, strict=True):
        if token.start() < start or token.end() > end:
            continue
        x, y, w, h = box
        if (not all(isfinite(v) for v in box) or min(x, y) < 0 or min(w, h) <= 0
                or max(x + w, y + h) > 1.000001):
            return []
        boxes.append([round(v, 7) for v in box])
    return boxes


def _location(artifacts, doc, path, number, chunk):
    try:
        parsed = artifacts.read_json(doc.run_id, f"evidence/parsed/{doc.citation_key}.json")
        metadata = parsed["document"]
        page = parsed["pages"][number - 1]
        if (metadata["document_id"] != doc.document_id or metadata["sha256"] != doc.sha256
                or metadata["run_id"] != doc.run_id or page["page_number"] != number):
            raise ValueError("stale page index")
        source = page.get("source")
        if "source" not in page:
            text = page.get("text")
            source = "native" if isinstance(text, str) and text.strip() else "unavailable"
        quality = page.get("quality")
        if source not in ("native", "ocr", "unavailable") or (
            quality is not None and not 0 <= quality <= 1
        ):
            raise ValueError("invalid page metadata")
    except (OSError, KeyError, ValueError, IndexError, TypeError):
        return "unavailable", None, []
    try:
        boxes = _highlights(path, page, chunk)
    except Exception:
        # Layout extraction is optional; preserve the original raster on failure.
        boxes = []
    return source, quality, boxes


def document_page(store, artifact_root: Path, run_id, document_id, page_number, chunk_id=None):
    artifacts = LocalArtifactStore(artifact_root)
    doc = next((item for item in store.list_documents(run_id)
                if item.run_id == run_id and item.document_id == document_id), None)
    if (not doc or not doc.sha256 or doc.relative_path != document_relative_path(doc.citation_key)
            or type(page_number) is not int or not 1 <= page_number <= doc.page_count):
        raise FileNotFoundError("page unavailable")
    path = artifacts.path_for(run_id, doc.relative_path)
    root = artifacts.root.resolve() / "runs" / run_id
    if (path != root / doc.relative_path or not path.is_file()
            or (root / "documents/.staging/pending").exists()):
        raise FileNotFoundError("page unavailable")
    chunk = None
    if chunk_id is not None:
        chunk = next((c for c in store.list_evidence_chunks(run_id, citation_key=doc.citation_key)
                      if c.document_id == doc.document_id and c.chunk_id == chunk_id
                      and c.run_id == run_id and c.citation_key == doc.citation_key), None)
        if not chunk:
            raise FileNotFoundError("passage unavailable")
    if not _RENDER_SLOTS.acquire(blocking=False):
        raise ViewerBusy("PDF viewer busy; retry shortly")
    try:
        if artifacts.hash_file(run_id, doc.relative_path) != doc.sha256:
            raise ValueError("PDF has changed")
        try:
            png = render_page(path, page_number)
        except (RuntimeError, OSError) as exc:
            raise ValueError("cannot render PDF page") from exc
        source, quality, highlights = _location(artifacts, doc, path, page_number, chunk)
        if (store.get_document(run_id, doc.citation_key) != doc
                or artifacts.hash_file(run_id, doc.relative_path) != doc.sha256):
            raise ValueError("PDF changed while rendering")
        return {
            "document_id": doc.document_id, "page_number": page_number,
            "page_count": doc.page_count, "source": source, "quality": quality,
            "image": "data:image/png;base64," + b64encode(png).decode("ascii"),
            "highlights": highlights, "precise": bool(highlights),
        }
    finally:
        _RENDER_SLOTS.release()
