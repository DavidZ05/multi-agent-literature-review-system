from __future__ import annotations

from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
from typing import Any, Callable
from uuid import uuid4

from src.literature_review.api import prompts
from src.literature_review.observability import track_agent
from src.literature_review.plugins import REPLACEABLE_AGENT_ROLES
from src.literature_review.version import VERSION
from src.literature_review.workflow.checkpoints import fingerprint_inputs


class AgentCheckpoints:
    """One ordered traversal of the drafting pipeline, shared across retries on disk."""

    def __init__(
        self,
        directory: Path | None,
        context: dict[str, Any],
        emit: Callable[[str, dict[str, Any]], None],
    ) -> None:
        self.directory = directory
        self.emit = emit
        if directory is not None:
            if directory.is_symlink():
                raise ValueError("agent checkpoint directory cannot be a symlink")
            directory.mkdir(parents=True, exist_ok=True)
            self.previous = fingerprint_inputs({"version": VERSION, "context": context})

    def invalidate_rejected_chain(self) -> None:
        # The next Writer generation breaks every downstream link, even if
        # its draft is identical. Leave the attempt journal intact.
        if self.directory is not None:
            (self.directory / "iteration_001_writer.json").unlink(missing_ok=True)

    def call(
        self,
        agent_id: str,
        iteration: int,
        operation: Callable[..., Any],
        *args: Any,
    ) -> Any:
        def invoke() -> Any:
            if agent_id not in REPLACEABLE_AGENT_ROLES:
                return operation(*args)
            # Plugins may edit arguments or retain their results. Neither
            # should change the approved corpus, journal, or later gates.
            return deepcopy(operation(*deepcopy(args)))

        if self.directory is None:
            with track_agent(agent_id):
                return invoke()

        event: dict[str, Any] = {"agent_id": agent_id, "iteration": iteration}
        if agent_id == "review_synthesizer":
            names = ("citation_audit", "domain_review", "structure_review")
            event["input_reports"] = {
                name: fingerprint_inputs(report)
                for name, report in zip(names, args[0], strict=True)
            }

        # Gate results participate in the chain but are never loaded from disk.
        path = None
        metadata = {
            "version": 2,
            **event,
            "previous_fingerprint": self.previous,
            "input_fingerprint": fingerprint_inputs(args),
        }
        if agent_id in REPLACEABLE_AGENT_ROLES:
            metadata["prompt_fingerprint"] = fingerprint_inputs(
                prompts.load_prompt(agent_id)
            )
            path = self.directory / f"iteration_{iteration:03d}_{agent_id}.json"
            cached = _load(path, metadata)
            if cached is not None:
                with track_agent(agent_id, reused=True):
                    self.previous = cached["checksum"]
                    self.emit(
                        "agent_reused",
                        {**event, "output_fingerprint": cached["output_fingerprint"]},
                    )
                    return cached["output"]

        self.emit("agent_started", dict(event))
        try:
            with track_agent(agent_id):
                output = invoke()
                output_fingerprint = fingerprint_inputs(output)
                record = {**metadata, "output_fingerprint": output_fingerprint}
                if path is not None:
                    # A repaired checkpoint must invalidate its suffix even if the
                    # recomputed output is identical and another interruption follows.
                    record["generation"] = uuid4().hex
                self.previous = fingerprint_inputs(record)
                if path is not None and _valid_output(agent_id, output):
                    _save(path, {**record, "checksum": self.previous, "output": output})
        except BaseException as exc:
            self.emit("agent_failed", {**event, "error_type": type(exc).__name__})
            raise
        self.emit("agent_completed", {**event, "output_fingerprint": output_fingerprint})
        return output


def _valid_output(agent_id: str, output: Any) -> bool:
    if agent_id in {"writer", "polish"}:
        return isinstance(output, str) and bool(output.strip())
    if not isinstance(output, dict) or not output:
        return False
    if agent_id == "review_synthesizer":
        return output.get("status") in ("accepted", "revise") and isinstance(
            output.get("blocking_agents"), list
        )
    if agent_id in {"domain_expert", "structure_mentor"}:
        return output.get("status") in ("accepted", "advisory", "revise")
    return True


def _load(path: Path, metadata: dict[str, Any]) -> dict[str, Any] | None:
    if path.is_symlink() or not path.is_file():
        return None
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(saved, dict):
            return None
        output = saved.pop("output")
        checksum = saved.pop("checksum")
        if not _valid_output(metadata["agent_id"], output):
            return None
        if checksum != fingerprint_inputs(saved):
            return None
        output_fingerprint = saved.pop("output_fingerprint")
        generation = saved.pop("generation")
        if not isinstance(generation, str) or len(generation) != 32:
            return None
        if saved != metadata or output_fingerprint != fingerprint_inputs(output):
            return None
        return {
            "output": output,
            "output_fingerprint": output_fingerprint,
            "checksum": checksum,
        }
    except (OSError, ValueError, KeyError, RecursionError):
        return None


def _save(path: Path, record: dict[str, Any]) -> None:
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as handle:
            temporary = Path(handle.name)
            json.dump(record, handle, ensure_ascii=True, allow_nan=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
