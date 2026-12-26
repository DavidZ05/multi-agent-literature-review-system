"""Public CLI entry points and command dispatch."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Sequence
import webbrowser

from src.literature_review.activity import ActivityCoordinator, require_supported_platform
from src.literature_review.cli_options import (
    _ExtendTupleAction as _ExtendTupleAction,
    _parser,
    _port_number as _port_number,
    _query_text as _query_text,
    _workbench_parser,
)
from src.literature_review.commands.output import (
    _print_configuration_error,
    _print_json,
    run_with_errors,
)
from src.literature_review.commands.plans import (
    _approved_plan as _approved_plan,
    _default_corpus_path,
    _preview_plan,
    _start_corpus as _start_corpus,
)
from src.literature_review.commands.review import review_command
from src.literature_review.commands.runs import (
    StartSettings,
    prepare_start,
    resume_run,
    retry_run,
    start_run,
)
from src.literature_review.commands.system import _doctor_report, plugin_report, serve_workbench
from src.literature_review.config import AgentConfigurationError
from src.literature_review.orchestrator import Orchestrator
from src.literature_review.runtime import build_engine, retry_discovery
from src.literature_review.storage import SQLiteWorkflowStore
from src.literature_review.version import VERSION as VERSION
from src.literature_review.workbench.jobs import WorkflowJobManager
from src.literature_review.workbench.server import create_workbench_server


def _legacy_main() -> int:
    try:
        result = Orchestrator(
            corpus_path=_default_corpus_path(),
            output_dir=Path.cwd() / "outputs",
        ).run()
    except AgentConfigurationError as exc:
        _print_configuration_error(exc)
        return 2
    _print_json(result)
    return 0


def run_workbench(
    store: SQLiteWorkflowStore,
    artifact_root: Path,
    *,
    host: str,
    port: int,
    open_browser: bool,
    default_corpus_path: Path,
) -> int:
    artifact_root = Path(artifact_root).expanduser().resolve()
    return serve_workbench(
        store,
        artifact_root,
        activity=ActivityCoordinator.for_artifact_root(artifact_root),
        host=host,
        port=port,
        open_browser=webbrowser.open if open_browser else None,
        default_corpus_path=default_corpus_path,
        manager_factory=WorkflowJobManager,
        server_factory=create_workbench_server,
        cancel=lambda run_id: build_engine(store, artifact_root).cancel(run_id),
    )


def _dispatch(
    args: argparse.Namespace, store: SQLiteWorkflowStore, start: StartSettings | None
) -> int:
    if args.command == "ui":
        return run_workbench(
            store,
            args.artifacts,
            host=args.host,
            port=args.port,
            open_browser=not args.no_browser,
            default_corpus_path=_default_corpus_path(),
        )
    if args.command == "doctor":
        code, report = _doctor_report(store, args.artifacts)
        _print_json(report, stream=sys.stdout if code == 0 else sys.stderr)
        return code
    result: object
    if args.command == "plugins":
        result = plugin_report()
    elif args.command == "start":
        assert start is not None
        result = start_run(args, store, start, build_engine).to_dict()
    elif args.command == "resume":
        result = resume_run(args, store, build_engine).to_dict()
    elif args.command == "retry-discovery":
        result = retry_run(args, store, retry_discovery).to_dict()
    elif args.command == "cancel":
        result = build_engine(store, args.artifacts).cancel(args.run_id).to_dict()
    else:
        result = review_command(args, store)
    _print_json(result)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if not arguments:
        return _legacy_main()

    args = _parser().parse_args(arguments)
    if args.command is None:
        return _legacy_main()

    start = None
    try:
        if args.command == "plan":
            _preview_plan(args)
            return 0
        if args.command == "start":
            start = prepare_start(args)
    except AgentConfigurationError as exc:
        _print_configuration_error(exc)
        return 2
    except (OSError, TypeError, ValueError) as exc:
        _print_json(
            {"error": "invalid_request", "message": str(exc)}, stream=sys.stderr
        )
        return 2

    require_supported_platform()

    store = SQLiteWorkflowStore(args.db)
    store.initialize()
    return run_with_errors(args, store, lambda: _dispatch(args, store, start))


def workbench_main(argv: Sequence[str] | None = None) -> int:
    parser = _workbench_parser()
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    translated = [
        "--db",
        str(args.db),
        "--artifacts",
        str(args.artifacts),
        "ui",
        "--host",
        args.host,
        "--port",
        str(args.port),
    ]
    if args.no_browser:
        translated.append("--no-browser")
    return main(translated)


__all__ = ["main", "run_workbench", "workbench_main"]


if __name__ == "__main__":
    raise SystemExit(main())
