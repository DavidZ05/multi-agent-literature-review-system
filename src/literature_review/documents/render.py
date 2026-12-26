"""Bounded local rasterization. Each worker owns its PDFium state."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import closing
import math
from pathlib import Path
import subprocess
import sys
from time import monotonic


CancelCheck = Callable[[], bool] | None
DPI = 216
MAX_EDGE = 3200
MAX_PIXELS = 8_000_000
_RENDER_SECONDS = 20


def check_cancelled(check: CancelCheck) -> None:
    if check is not None and check():
        raise InterruptedError("PDF processing cancelled")


def run_local(
    command: list[str], timeout: int, check: CancelCheck, data: bytes | None = None,
) -> tuple[int, bytes, bytes]:
    check_cancelled(check)
    deadline = monotonic() + timeout
    # Retrying communicate() after a timeout can strand a partially written
    # stdin pipe. Let it finish in one call while the caller polls cancellation.
    with subprocess.Popen(
        command, stdin=subprocess.PIPE if data is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    ) as child, ThreadPoolExecutor(max_workers=1) as pool:
        try:
            transfer = pool.submit(child.communicate, data)
            while True:
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise TimeoutError("Local PDF processing timed out")
                if wait([transfer], timeout=min(0.25, remaining) if check else remaining).done:
                    stdout, stderr = transfer.result()
                    return child.returncode, stdout, stderr
                check_cancelled(check)
        finally:
            if child.poll() is None:
                child.kill()


def render_page(
    path: Path, page_number: int, *, cancellation_check: CancelCheck = None,
) -> bytes:
    if type(page_number) is not int or page_number < 1:
        raise ValueError("Page number must be a positive integer")
    # A subprocess also lets us abort a stuck native render without killing a
    # Workbench thread or passing PDF bytes through a public URL.
    code, png, _ = run_local(
        [sys.executable, "-B", "-P", str(Path(__file__).resolve()), str(path), str(page_number)],
        _RENDER_SECONDS, cancellation_check,
    )
    if code == 2:
        raise ValueError("Page number is out of range")
    if code == 3:
        raise RuntimeError("Page rendering requires pypdfium2 and Pillow")
    if code or not png.startswith(b"\x89PNG\r\n\x1a\n"):
        raise RuntimeError("Cannot render PDF page")
    return png


def _worker(path: Path, page_number: int) -> int:
    try:
        import pypdfium2 as pdfium
        from PIL import Image  # noqa: F401
    except ImportError:
        return 3

    with closing(pdfium.PdfDocument(path)) as document:
        if page_number > len(document):
            return 2
        page = document[page_number - 1]
        width, height = page.get_size()
        if not all(math.isfinite(d) and 0 < d <= 14400 for d in (width, height)):
            raise ValueError("Invalid PDF dimensions")
        scale = min(
            DPI / 72, MAX_EDGE / max(width, height), math.sqrt(MAX_PIXELS / (width * height)),
        )
        # PDFium rounds each edge up, including tiny floating-point overshoots.
        while True:
            w, h = math.ceil(width * scale), math.ceil(height * scale)
            if max(w, h) <= MAX_EDGE and w * h <= MAX_PIXELS:
                break
            scale *= 0.999
        bitmap = page.render(scale=scale)
        try:
            with bitmap.to_pil() as image:
                image.save(sys.stdout.buffer, format="PNG", compress_level=2)
        finally:
            bitmap.close()
    return 0


if __name__ == "__main__":
    sys.exit(_worker(Path(sys.argv[1]), int(sys.argv[2])))
