from __future__ import annotations

import re
import unicodedata
from urllib.parse import SplitResult, parse_qsl, unquote, urlencode, urlsplit


_STOPWORDS = frozenset(
    {"a", "an", "the", "in", "of", "for", "on", "to", "and", "with", "by"}
)


def normalize_space(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).split())


def _paper_url(value: str) -> SplitResult | None:
    try:
        url = urlsplit(value)
        if url.scheme in {"http", "https"} and url.hostname and url.port != 0:
            return url
    except ValueError:
        # Invalid brackets and ports in optional metadata are not identities.
        pass
    return None


def normalize_doi(value: str | None) -> str | None:
    if not value:
        return None
    normalized = normalize_space(value).lower()
    normalized = normalized.removeprefix("doi:").strip()
    if normalized.startswith(("https://", "http://")):
        url = _paper_url(normalized)
        if not url:
            return None
        path = unquote(url.path).lower()
        if url.hostname in {"doi.org", "dx.doi.org", "www.doi.org"}:
            normalized = path.lstrip("/")
        else:
            match = re.match(r"/doi/(?:abs/|full/|pdf/)?(10\.\d+/.+)", path)
            if not match:
                return None
            normalized = match.group(1)
    return normalized.rstrip("/.,;)") or None


def normalize_arxiv_id(value: str | None) -> str | None:
    if not value:
        return None
    normalized = normalize_space(value).lower().removeprefix("arxiv:").strip()
    if normalized.startswith(("https://", "http://")):
        url = _paper_url(normalized)
        if not url or url.hostname not in {"arxiv.org", "www.arxiv.org", "export.arxiv.org"}:
            return None
        match = re.match(r"/(?:abs|pdf|html)/(.+)", unquote(url.path))
        if not match:
            return None
        normalized = match.group(1)
    normalized = normalized.rstrip("/").removesuffix(".pdf")
    return re.sub(r"v\d+$", "", normalized) or None


def paper_identity_keys(
    doi: str | None,
    arxiv_id: str | None,
    urls: tuple[str | None, ...],
) -> set[str]:
    keys = set()
    if identifier := normalize_doi(doi):
        keys.add(f"doi:{identifier}")
    if identifier := normalize_arxiv_id(arxiv_id):
        keys.add(f"arxiv:{identifier}")
    for value in urls:
        if not isinstance(value, str):
            continue
        url = _paper_url(value.strip())
        if not url:
            continue
        if identifier := normalize_doi(value):
            keys.add(f"doi:{identifier}")
        if identifier := normalize_arxiv_id(value):
            keys.add(f"arxiv:{identifier}")
        # Keep case-sensitive paths and query parameters that identify papers.
        host = url.hostname
        if url.port and url.port != (443 if url.scheme == "https" else 80):
            host += f":{url.port}"
        query = urlencode(sorted(
            (name, val)
            for name, val in parse_qsl(url.query, keep_blank_values=True)
            if not name.lower().startswith("utm_")
        ))
        keys.add(f"url:{host}{url.path.rstrip('/')}?{query}")
    return keys


def normalize_title_key(value: str) -> str:
    text = unicodedata.normalize("NFKC", value).lower()
    tokens = re.findall(r"[a-z0-9]+", text)
    return " ".join(token for token in tokens if token not in _STOPWORDS)


def normalize_author(value: str) -> str:
    return normalize_space(value)


__all__ = [
    "normalize_arxiv_id",
    "normalize_author",
    "normalize_doi",
    "normalize_space",
    "normalize_title_key",
    "paper_identity_keys",
]
