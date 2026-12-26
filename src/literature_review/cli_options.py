"""Argument parsers for the review CLI and the workbench entry point."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Sequence

from src.literature_review.models import CandidateStatus
from src.literature_review.version import VERSION


class _ExtendTupleAction(argparse.Action):
    def __call__(
        self,
        parser: argparse.ArgumentParser,
        namespace: argparse.Namespace,
        values: Sequence[str],
        option_string: str | None = None,
    ) -> None:
        current = getattr(namespace, self.dest, self.default)
        if isinstance(current, tuple):
            current = []
        setattr(namespace, self.dest, [*current, *values])


def _port_number(value: str) -> int:
    port = int(value)
    if not 0 <= port <= 65535:
        raise argparse.ArgumentTypeError("port must be between 0 and 65535")
    return port


def _query_text(value: str) -> str:
    normalized = " ".join(value.split())
    if not normalized or len(normalized) > 300:
        raise argparse.ArgumentTypeError(
            "query must contain 1 to 300 non-whitespace characters"
        )
    return normalized


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="literature-review")
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    parser.add_argument(
        "--db",
        type=Path,
        default=Path(".review-workflow/workflow.db"),
        help="SQLite workflow database path",
    )
    parser.add_argument(
        "--artifacts",
        type=Path,
        default=Path(".review-workflow/artifacts"),
        help="persistent artifact root",
    )
    commands = parser.add_subparsers(dest="command")

    plan = commands.add_parser("plan", help="preview an editable research plan as JSON")
    plan.add_argument("--topic", required=True)
    plan.add_argument(
        "--profile", choices=("general", "memory", "custom"), default="general"
    )
    plan.add_argument("--output", type=Path, help="also write JSON to a new file")

    # Do not accept an abbreviated option as consent to run a plan.
    start = commands.add_parser(
        "start", help="start a persistent review run", allow_abbrev=False
    )
    start.add_argument("--topic", required=True)
    start.add_argument("--corpus", type=Path)
    source = start.add_mutually_exclusive_group()
    source.add_argument(
        "--plan", dest="plans", action="append", type=Path, metavar="FILE",
        help="read an edited research plan from a JSON file",
    )
    source.add_argument(
        "--plan-json", dest="plans", action="append", metavar="JSON",
        help="use an inline JSON research plan",
    )
    start.add_argument(
        "--approve-plan", action="store_true", help="approve the supplied research plan"
    )
    start.add_argument("--discover", action="store_true")
    research = start.add_argument_group("supplemental discovery (requires --discover)")
    research.add_argument("--research-mode", choices=("off", "manual", "auto"), default="off")
    research.add_argument("--research-max-rounds", type=int, metavar="1..5")
    research.add_argument("--research-max-queries", type=int, metavar="1..8")
    research.add_argument("--research-max-results", type=int, metavar="1..50")
    research.add_argument("--research-max-revisions", type=int, metavar="0..5")
    research.add_argument("--research-timeout-minutes", type=int, metavar="1..240")
    research.add_argument("--research-max-cost-usd", type=float, metavar="USD")
    start.add_argument(
        "--full-text",
        action="store_true",
        help="download or import PDFs and run claim-level evidence verification",
    )
    start.add_argument(
        "--ocr", action="store_true", help="enable OCR for full-text PDFs (requires --full-text)"
    )
    start.add_argument(
        "--ocr-language",
        choices=("eng", "chi_sim", "eng+chi_sim"),
        help="OCR language (requires --ocr; default: eng)",
    )
    start.add_argument(
        "--verification-mode",
        choices=("deterministic", "hybrid", "hybrid_adjudication"),
        help="override full-text claim verification (hybrid modes require --full-text)",
    )
    start.add_argument(
        "--providers",
        nargs="+",
        action=_ExtendTupleAction,
        default=("arxiv", "semantic_scholar"),
        metavar="PROVIDER",
        help="registered provider id; repeat or provide multiple values",
    )
    start.add_argument("--max-results", type=int, default=10)
    start.add_argument(
        "--query",
        action="append",
        type=_query_text,
        default=[],
        help="exact scholarly query; repeat up to eight times",
    )

    retry_discovery_parser = commands.add_parser(
        "retry-discovery",
        help="run another literature discovery attempt for an existing run",
    )
    retry_discovery_parser.add_argument("run_id")
    retry_discovery_parser.add_argument(
        "--providers",
        nargs="+",
        action=_ExtendTupleAction,
        default=("arxiv", "semantic_scholar"),
        metavar="PROVIDER",
    )
    retry_discovery_parser.add_argument("--max-results", type=int, default=10)
    retry_discovery_parser.add_argument(
        "--query",
        action="append",
        type=_query_text,
        default=[],
    )

    resume = commands.add_parser("resume", help="resume a stored run")
    resume.add_argument("run_id")

    status = commands.add_parser("status", help="show one stored run")
    status.add_argument("run_id")

    commands.add_parser("list", help="list stored runs")

    events = commands.add_parser("events", help="show a run event log")
    events.add_argument("run_id")

    attempts = commands.add_parser(
        "discovery-attempts",
        help="show saved discovery attempt history",
    )
    attempts.add_argument("run_id")

    progress = commands.add_parser(
        "research-progress", help="show supplemental rounds, gaps, budget and usage"
    )
    progress.add_argument("run_id")
    decide = commands.add_parser(
        "research-decide", allow_abbrev=False,
        help="record a supplemental plan decision; resume separately",
    )
    decide.add_argument("run_id")
    decide.add_argument("--plan-id", required=True)
    decide.add_argument("--action", choices=("approve", "decline"), required=True)

    documents = commands.add_parser("documents", help="list full-text document state")
    documents.add_argument("run_id")

    claims = commands.add_parser("claims", help="list extracted atomic claims")
    claims.add_argument("run_id")

    evidence = commands.add_parser(
        "evidence",
        help="show claim-level verification results",
    )
    evidence.add_argument("run_id")

    evidence_decide = commands.add_parser(
        "evidence-decide",
        help="record a claim evidence review decision",
    )
    evidence_decide.add_argument("run_id")
    evidence_decide.add_argument("claim_id")
    evidence_decide.add_argument(
        "--action",
        choices=("accept_risk", "require_revision", "request_search", "acknowledge_conflict"),
        required=True,
    )
    evidence_decide.add_argument("--reason", required=True)
    evidence_decide.add_argument(
        "--verification-fingerprint",
        dest="verification_fingerprints",
        action="append",
        help="require the current blocking fingerprints to match; repeat for each blocker",
    )

    import_pdf = commands.add_parser(
        "import-pdf",
        help="import and index a local PDF for one citation key",
    )
    import_pdf.add_argument("run_id")
    import_pdf.add_argument("citation_key")
    import_pdf.add_argument("pdf_path", type=Path)

    export = commands.add_parser("export", help="create a reproducible audit ZIP")
    export.add_argument("run_id")
    export.add_argument("--output", required=True, type=Path)
    export.add_argument("--no-pdfs", action="store_true")

    cancel = commands.add_parser("cancel", help="cancel a stored run")
    cancel.add_argument("run_id")

    delete = commands.add_parser("delete", help="delete a terminal stored run")
    delete.add_argument("run_id")

    candidates = commands.add_parser("candidates", help="list discovered papers")
    candidates.add_argument("run_id")
    candidates.add_argument(
        "--status",
        choices=tuple(status.value for status in CandidateStatus),
    )

    approve = commands.add_parser("approve", help="approve one candidate")
    approve.add_argument("run_id")
    approve.add_argument("candidate_id")
    approve.add_argument("--reason", required=True)
    approve.add_argument("--category", required=True)
    approve.add_argument("--contribution", required=True)
    approve.add_argument("--tags", action="extend", nargs="+", required=True)

    for name in ("reject", "defer"):
        decision = commands.add_parser(name, help=f"{name} one candidate")
        decision.add_argument("run_id")
        decision.add_argument("candidate_id")
        decision.add_argument("--reason", required=True)

    close = commands.add_parser(
        "close-discovery", help="confirm all candidate decisions are complete"
    )
    close.add_argument("run_id")

    commands.add_parser("doctor", help="check local installation and configuration")
    commands.add_parser("plugins", help="list registered provider and agent plugins")

    ui = commands.add_parser("ui", help="open the local review workbench")
    ui.add_argument(
        "--host",
        choices=("127.0.0.1", "localhost"),
        default="127.0.0.1",
    )
    ui.add_argument("--port", type=_port_number, default=8765)
    ui.add_argument(
        "--no-browser",
        action="store_true",
        help="serve the workbench without opening a browser",
    )
    return parser


def _workbench_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="literature-review-workbench")
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    parser.add_argument("--db", type=Path, default=Path(".review-workflow/workflow.db"))
    parser.add_argument(
        "--artifacts",
        type=Path,
        default=Path(".review-workflow/artifacts"),
    )
    parser.add_argument(
        "--host",
        choices=("127.0.0.1", "localhost"),
        default="127.0.0.1",
    )
    parser.add_argument("--port", type=_port_number, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    return parser
