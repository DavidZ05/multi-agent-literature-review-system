"""Crash recovery for a PDF switch. All callers hold the run's activity lock."""

from __future__ import annotations

from contextlib import AbstractContextManager
import hashlib
import json
import os
from pathlib import Path
import re
from shutil import copyfile
import stat
from tempfile import TemporaryDirectory

from src.literature_review.citations import validate_citation_key
from src.literature_review.storage import LocalArtifactStore, SQLiteWorkflowStore
from .acquisition import document_relative_path
from .models import DocumentRecord


_PENDING = "documents/.staging/pending"
_INVALID = "PDF import recovery failed: inconsistent journal or evidence; preserved for inspection"


def _path(artifacts: LocalArtifactStore, run_id: str, name: str) -> Path:
    path = artifacts.path_for(run_id, name)
    # path_for prevents escapes, but a symlink into another artifact is unsafe too.
    if path != artifacts.root.resolve() / "runs" / run_id / name:
        raise ValueError(_INVALID)
    return path


def _sync(directory: Path) -> None:
    fd = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _sync_parents(paths: list[Path], root: Path) -> None:
    directories = set()
    for path in paths:
        for parent in path.parents:
            directories.add(parent)
            if parent == root:
                break
    for directory in sorted(directories, key=lambda p: len(p.parts), reverse=True):
        _sync(directory)


def _digest(path: Path) -> str | None:
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(mode):
        raise ValueError(_INVALID)
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _checksum(data: dict) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def _validate(data: dict, run_id: str) -> None:
    if (not isinstance(data, dict) or data.get("run_id") != run_id
            or data.get("version") != 1 or data.get("checksum") != _checksum(
                {k: v for k, v in data.items() if k != "checksum"}
            )):
        raise ValueError(_INVALID)
    key = validate_citation_key(data.get("citation_key"))
    old, new = data.get("old_id"), data.get("new_id")
    if old == new or not all(isinstance(i, str) and re.fullmatch(r"doc_[0-9a-f]{32}", i)
                             for i in (old, new)):
        raise ValueError(_INVALID)
    required = {
        document_relative_path(key), f"evidence/parsed/{key}.json",
        "evidence/document_manifest.json", "evidence/index_manifest.json",
    }
    optional = {
        "evidence/claim_verification.json", "evidence/latest_feedback.json",
        f"documents/history/{old}.pdf", f"evidence/history/documents/{old}.json",
    }
    files = data.get("files")
    if not isinstance(files, dict) or not required <= files.keys() <= required | optional:
        raise ValueError(_INVALID)
    for pair in files.values():
        if (not isinstance(pair, list) or len(pair) != 2 or pair[1] is None
                or any(d is not None and (not isinstance(d, str) or not re.fullmatch(
                    r"[0-9a-f]{64}", d)) for d in pair)):
            raise ValueError(_INVALID)


def _retire(pending: Path) -> None:
    # Never recursively delete a visible journal: interruption must leave either
    # the whole recovery record or no pending operation.
    with TemporaryDirectory(dir=pending.parent) as scratch:
        pending.rename(Path(scratch) / "finished")
        _sync(pending.parent)


def reconcile(store: SQLiteWorkflowStore, artifacts: LocalArtifactStore, run_id: str) -> None:
    pending = _path(artifacts, run_id, _PENDING)
    try:
        pending.stat()
    except FileNotFoundError:
        return
    journal = _path(artifacts, run_id, f"{_PENDING}/journal.json")
    if not journal.is_file():
        raise ValueError(_INVALID)
    data = json.loads(journal.read_text(encoding="utf-8"))
    _validate(data, run_id)
    document = store.get_document(run_id, data["citation_key"])
    if document is None or document.document_id not in (data["old_id"], data["new_id"]):
        raise ValueError(_INVALID)
    committed = document.document_id == data["new_id"]
    pdf = document_relative_path(data["citation_key"])
    if document.sha256 and document.sha256 != data["files"][pdf][int(committed)]:
        raise ValueError(_INVALID)

    # Validate the entire plan before changing anything. A prior recovery may
    # already have moved some backups into place.
    restore = []
    targets = []
    for name, (before, after) in data["files"].items():
        target = _path(artifacts, run_id, name)
        targets.append(target)
        current = _digest(target)
        if current == (after if committed else before):
            continue
        if committed or current != after:
            raise ValueError(_INVALID)
        backup = None
        if before is not None:
            backup = _path(artifacts, run_id, f"{_PENDING}/{name}.bak")
            if _digest(backup) != before:
                raise ValueError(_INVALID)
        restore.append((target, backup))
    for target, backup in restore:
        if backup is None:
            target.unlink()
        else:
            backup.replace(target)
    _sync_parents(targets, pending.parents[2])
    _retire(pending)


def publish_import(
    store: SQLiteWorkflowStore, artifacts: LocalArtifactStore,
    previous: DocumentRecord, replacement: DocumentRecord,
    prefix: str, files: dict[str, Path], transaction: AbstractContextManager,
) -> None:
    run_id = previous.run_id
    pending = _path(artifacts, run_id, _PENDING)
    staging = _path(artifacts, run_id, prefix)
    targets = {}
    hashes = {}
    for name, staged in files.items():
        target = _path(artifacts, run_id, name)
        target.parent.mkdir(parents=True, exist_ok=True)
        targets[name] = target
        before = _digest(target)
        if before is not None:
            backup = staging / (name + ".bak")
            copyfile(target, backup)
            with backup.open("rb") as stream:
                os.fsync(stream.fileno())
        hashes[name] = [before, _digest(staged)]
    data = {
        "version": 1, "run_id": run_id, "citation_key": previous.citation_key,
        "old_id": previous.document_id, "new_id": replacement.document_id, "files": hashes,
    }
    data["checksum"] = _checksum(data)
    _validate(data, run_id)
    before, after = hashes[replacement.relative_path]
    if (previous.sha256 and previous.sha256 != before) or replacement.sha256 != after:
        raise ValueError("PDF checksum changed before publication")
    artifacts.write_json(run_id, f"{prefix}/journal.json", data)
    _sync_parents(list(files.values()) + list(targets.values()), pending.parents[2])
    # Atomic rename transfers ownership from TemporaryDirectory to recovery.
    staging.rename(pending)
    try:
        _sync(pending.parent)
        with transaction:
            for name, target in targets.items():
                (pending / name).replace(target)
            _sync_parents(list(targets.values()), pending.parents[2])
    except BaseException:
        # Even if COMMIT itself raised, use the durable row as the authority.
        reconcile(store, artifacts, run_id)
        raise
    _retire(pending)
