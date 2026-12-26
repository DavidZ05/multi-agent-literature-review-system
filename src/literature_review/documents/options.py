"""Shared opt-in rules for document indexing, recovery and manual replacement."""

from .ocr import LANGUAGES
from .parser import PDFParser


def validate_ocr(language, full_text):
    if full_text is not True or not isinstance(language, str) or language not in LANGUAGES:
        raise ValueError("OCR requires full text and language eng, chi_sim or eng+chi_sim")
    return language


def saved_language(artifacts, run_id, *, store=None):
    path = "inputs/research_request.json"
    language = None
    if artifacts.exists(run_id, path):
        request = artifacts.read_json(run_id, path)
        if not isinstance(request, dict) or not isinstance(request.get("runtime_config", {}), dict):
            raise ValueError("invalid saved document settings")
        config = request.get("runtime_config", {})
        if "ocr_language" in config:
            language = validate_ocr(config["ocr_language"], config.get("full_text_enabled"))
    if store is not None:
        created = next((e.payload for e in store.list_events(run_id) if e.event_type == "run_created"), {})
        if language != created.get("ocr_language") or (
            language and artifacts.hash_file(run_id, path) != created.get("request_sha256")
        ):
            raise ValueError("OCR settings differ from the approved run")
    return language


def parse_source(parser, document, artifacts, language, cancelled):
    path = artifacts.path_for(document.run_id, document.relative_path)
    if language is None:
        if getattr(type(parser), "parse", None) is PDFParser.parse:
            return parser.parse(document, path, cancellation_check=cancelled)
        # Preserve the two-argument contract for legacy injected parsers.
        return parser.parse(document, path)
    validate_ocr(language, True)
    cache = artifacts.path_for(document.run_id, "documents/.ocr-cache")
    if cache != artifacts.root.resolve() / "runs" / document.run_id / "documents/.ocr-cache":
        raise ValueError("invalid OCR cache location")
    return PDFParser(ocr_language=language).parse(
        document, path, cancellation_check=cancelled, cache_dir=cache,
    )
