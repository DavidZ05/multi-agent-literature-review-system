"""Local diagnostics and workbench lifecycle."""

from __future__ import annotations

import os
from pathlib import Path
import sys
from typing import Callable

from src.literature_review.activity import ActivityCoordinator
from src.literature_review.commands.plans import _default_corpus_path
from src.literature_review.config import AgentRuntimeConfig
from src.literature_review.corpus import load_papers
from src.literature_review.models import ResearchRun
from src.literature_review.plugins import build_agent_factory, build_provider_registry
from src.literature_review.storage import RunNotFoundError, SQLiteWorkflowStore
from src.literature_review.workbench.deletion import ArtifactDeletionManager
from src.literature_review.workbench.jobs import WorkflowJobManager
from src.literature_review.workbench.server import WorkbenchHTTPServer
from src.literature_review.workbench.service import WorkbenchService


def plugin_report() -> dict[str, object]:
    return {
        "providers": list(build_provider_registry().options()),
        "agents": build_agent_factory().manifest(),
    }


def _doctor_report(
    store: SQLiteWorkflowStore,
    artifact_root: Path,
) -> tuple[int, dict[str, object]]:
    checks: list[dict[str, object]] = []

    def checked(name: str, operation: Callable[[], object]) -> None:
        try:
            detail = operation()
        except Exception as exc:
            checks.append({"name": name, "status": "error", "detail": str(exc)})
        else:
            checks.append({"name": name, "status": "ok", "detail": detail})

    checked("database", lambda: str(store.path.expanduser().resolve()))

    artifact_root = Path(artifact_root).expanduser().resolve()

    def check_artifacts() -> str:
        artifact_root.mkdir(parents=True, exist_ok=True)
        if not os.access(artifact_root, os.W_OK):
            raise PermissionError("artifact directory is not writable")
        return str(artifact_root)

    checked("artifacts", check_artifacts)
    checked(
        "default_corpus",
        lambda: f"{len(load_papers(_default_corpus_path()))} verified seed papers",
    )
    checked(
        "agent_configuration",
        lambda: AgentRuntimeConfig.from_env().active_backend,
    )
    checked(
        "provider_plugins",
        lambda: ", ".join(build_provider_registry().names()),
    )
    checked(
        "agent_plugins",
        lambda: ", ".join(build_agent_factory().manifest()),
    )
    status = "ok" if all(item["status"] == "ok" for item in checks) else "error"
    return (0 if status == "ok" else 2), {
        "status": status,
        "python": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        "checks": checks,
    }


def serve_workbench(
    store: SQLiteWorkflowStore,
    artifact_root: Path,
    *,
    activity: ActivityCoordinator,
    host: str,
    port: int,
    open_browser: Callable[[str], object] | None,
    manager_factory: Callable[..., WorkflowJobManager],
    server_factory: Callable[..., WorkbenchHTTPServer],
    cancel: Callable[[str], ResearchRun],
    default_corpus_path: Path,
) -> int:
    manager = manager_factory(store, artifact_root)
    server = None
    try:
        deletion_manager = ArtifactDeletionManager(artifact_root)
        service = WorkbenchService(
            store,
            cancel=cancel,
            deletion_manager=deletion_manager,
        )
        try:
            def run_exists(run_id: str) -> bool:
                try:
                    store.get_run(run_id)
                except RunNotFoundError:
                    return False
                return True

            reconciliation = deletion_manager.reconcile_pending(
                run_exists,
                activity=activity,
            )
            if reconciliation.unresolved:
                print(
                    "Warning: "
                    f"{reconciliation.unresolved} artifact quarantines "
                    "need manual recovery.",
                    file=sys.stderr,
                )
        except Exception:
            print(
                "Warning: artifact reconciliation failed; continuing.",
                file=sys.stderr,
            )
        server = server_factory(
            service,
            manager,
            host=host,
            port=port,
            default_corpus_path=default_corpus_path,
        )
        url = f"http://{host}:{server.server_address[1]}/"
        print(f"Literature Review Workbench: {url}", flush=True)
        if open_browser is not None:
            open_browser(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        return 0
    finally:
        manager.shutdown(wait=True)
        if server is not None:
            server.server_close()
