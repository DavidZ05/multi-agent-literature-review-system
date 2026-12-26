"""Optional, local Tesseract OCR and resumable page results."""

from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import struct
from uuid import uuid4

from src.literature_review.documents.render import (
    CancelCheck, DPI, MAX_EDGE, MAX_PIXELS, check_cancelled, render_page, run_local,
)
from .models import MIN_OCR_CONFIDENCE


LANGUAGES = ("eng", "chi_sim", "eng+chi_sim")
_CACHE_VERSION = 2
_MAX_BYTES = 4 * 1024 * 1024
_Recognition = tuple[str, list[dict], float, float]


class OCRUnavailable(RuntimeError):
    """An actionable setup problem, not a failed document."""


def looks_corrupt(text: str) -> bool:
    if not text or "\ufffd" in text or "(cid:" in text:
        return True
    if any(ord(c) < 32 and not c.isspace() for c in text):
        return True
    counts = Counter(c for c in text if c.isalnum())
    total = counts.total()
    return total < len(text) * 0.35 or (total >= 40 and max(counts.values()) > total * 0.65)


def _invoke(binary: str, args: list[str], check: CancelCheck, png: bytes | None = None):
    try:
        return run_local([binary, *args], 60 if png else 8, check, png)
    except (FileNotFoundError, PermissionError) as exc:
        raise OCRUnavailable("Install Tesseract OCR and put tesseract on PATH") from exc


def _engine(language: str, check: CancelCheck) -> tuple[str, str]:
    binary = shutil.which("tesseract")
    if not binary:
        raise OCRUnavailable("Install Tesseract OCR and put tesseract on PATH")
    try:
        code, out, err = _invoke(binary, ["--version"], check)
        match = re.search(rb"tesseract\s+([0-9][\w.+-]*)", out + err, re.I)
        if code or not match:
            raise OCRUnavailable("Check the local Tesseract installation (tesseract --version)")
        code, out, err = _invoke(binary, ["--list-langs"], check)
    except TimeoutError as exc:
        raise OCRUnavailable("Tesseract setup check timed out; check the installation") from exc
    available = set((out + b"\n" + err).decode(errors="replace").splitlines())
    missing = set(language.split("+")) - available
    if code or missing:
        names = ", ".join(sorted(missing)) or language
        raise OCRUnavailable(
            f"Install Tesseract language data for {names} and verify tesseract --list-langs"
        )
    return binary, match[1].decode()


@contextmanager
def _directory(path: Path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        yield fd
    finally:
        os.close(fd)


def _checksum(item: dict) -> str:
    return hashlib.sha256(json.dumps(item, sort_keys=True).encode()).hexdigest()


def _load(directory: Path, key: str) -> dict | None:
    # Cache entries contain only raw observations. Never trust cached grades,
    # offsets, acceptance decisions or precomputed highlights.
    try:
        with _directory(directory) as root:
            fd = os.open(
                key + ".json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=root,
            )
            with os.fdopen(fd, "rb") as stream:
                info = os.fstat(fd)
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > _MAX_BYTES:
                    return None
                item = json.loads(stream.read(_MAX_BYTES + 1))
        if not isinstance(item, dict):
            return None
        checksum = item.pop("checksum", None)
        if (
            isinstance(item.get("tsv"), str)
            and type(item.get("width")) is int and type(item.get("height")) is int
            and checksum == _checksum(item)
        ):
            return item
    except (OSError, ValueError, RecursionError):
        pass
    return None


def _save(directory: Path, key: str, item: dict) -> None:
    payload = json.dumps({**item, "checksum": _checksum(item)}, ensure_ascii=False).encode()
    if len(payload) > _MAX_BYTES:
        return
    with _directory(directory) as root:
        name = f".{uuid4().hex}.tmp"
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=root)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(fd)
            os.replace(name, key + ".json", src_dir_fd=root, dst_dir_fd=root)
        finally:
            try:
                os.unlink(name, dir_fd=root)
            except FileNotFoundError:
                pass


def _words(tsv: str, width: int, height: int) -> _Recognition:
    if not (0 < width <= MAX_EDGE and 0 < height <= MAX_EDGE and width * height <= MAX_PIXELS):
        raise ValueError("Invalid raster dimensions")
    pieces, boxes = [], []
    previous = None
    offset = count = unclear = 0
    score = 0.0
    for row in tsv.splitlines():
        if not row.startswith("5\t"):
            continue
        fields = row.split("\t", 11)
        if len(fields) != 12 or fields[1] != "1":
            raise ValueError("Invalid Tesseract word row")
        word = fields[11].strip()
        if not word:
            continue
        if any(c.isspace() for c in word):
            raise ValueError("Tesseract returned an ambiguous word boundary")
        line = fields[2:5]
        left, top, w, h = map(int, fields[6:10])
        confidence = float(fields[10]) / 100
        if not (
            0 <= confidence <= 1 and 0 <= left < left + w <= width
            and 0 <= top < top + h <= height
        ):
            raise ValueError("Invalid Tesseract word data")
        if previous is not None:
            pieces.append(" " if line == previous else "\n")
            offset += 1
        previous = line
        pieces.append(word)
        boxes.append({
            "text": word, "char_start": offset, "char_end": offset + len(word),
            "bbox": [left / width, top / height, w / width, h / height],
            "confidence": confidence,
        })
        offset += len(word)
        count += len(word)
        score += confidence * len(word)
        if confidence < 0.5:
            unclear += len(word)
    return "".join(pieces), boxes, score / max(1, count), unclear / max(1, count)


class PageOCR:
    """One lazy engine probe per PDF; one atomic cache entry per completed page."""

    def __init__(
        self, language: str, path: Path, sha256: str, minimum_chars: int,
        cache_dir: Path | None, check: CancelCheck,
    ) -> None:
        self.binary, self.version = _engine(language, check)
        self.language = language
        self.path = path
        self.minimum_chars = minimum_chars
        self.cache_dir = cache_dir
        self.check = check
        self.sha256 = sha256
        if cache_dir is not None:
            digest = hashlib.sha256()
            with path.open("rb") as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    check_cancelled(check)
                    digest.update(block)
            if digest.hexdigest() != sha256:
                raise ValueError("PDF SHA-256 mismatch before OCR")

    def _recognize(self, number: int) -> _Recognition:
        settings = {
            "schema": _CACHE_VERSION, "sha256": self.sha256, "page_number": number,
            "engine": "tesseract", "version": self.version, "language": self.language,
            "dpi": DPI, "max_edge": MAX_EDGE, "max_pixels": MAX_PIXELS,
            "minimum_chars": self.minimum_chars, "minimum_confidence": MIN_OCR_CONFIDENCE,
        }
        key = _checksum(settings)
        if self.cache_dir is not None:
            cached = _load(self.cache_dir, key)
            if cached and cached.get("settings") == settings:
                return _words(cached["tsv"], cached["width"], cached["height"])
        png = render_page(self.path, number, cancellation_check=self.check)
        width, height = struct.unpack(">II", png[16:24])
        code, out, err = _invoke(
            self.binary, ["stdin", "stdout", "-l", self.language, "tsv"], self.check, png,
        )
        if b"Failed loading language" in err or b"Error opening data file" in err:
            raise OCRUnavailable(f"Check Tesseract traineddata for {self.language}")
        if code or len(out) > _MAX_BYTES or not out.startswith(b"level\tpage_num\t"):
            raise ValueError("Tesseract did not return a valid TSV")
        tsv = out.decode()
        result = _words(tsv, width, height)
        if self.cache_dir is not None:
            item = {"settings": settings, "width": width, "height": height, "tsv": tsv}
            _save(self.cache_dir, key, item)
        return result

    def read(self, number: int) -> tuple[str, dict]:
        metadata = {
            "engine": "tesseract", "version": self.version, "language": self.language,
            "confidence": None, "accepted": False, "warning": None, "boxes": [],
        }
        try:
            text, boxes, confidence, unclear = self._recognize(number)
            metadata["confidence"] = round(confidence, 4)
            if len(text) < self.minimum_chars or looks_corrupt(text):
                metadata["warning"] = "ocr_rejected_low_text_quality"
            # A strong page average must not mask an unreliable measurement.
            elif confidence < MIN_OCR_CONFIDENCE or unclear > 0.1 or any(
                box["confidence"] < MIN_OCR_CONFIDENCE and any(map(str.isdigit, box["text"]))
                for box in boxes
            ):
                metadata["warning"] = "ocr_rejected_low_confidence"
            else:
                metadata.update(accepted=True, boxes=boxes)
                return text, metadata
        except OCRUnavailable:
            raise
        except TimeoutError:
            metadata["warning"] = "ocr_timeout"
        except (RuntimeError, ValueError, struct.error):
            metadata["warning"] = "ocr_failed"
        return "", metadata
