"""Shared SQLite repository errors, re-exported by storage.sqlite."""

from src.literature_review.models import RunStatus


class WorkflowStoreError(RuntimeError):
    pass


class RunAlreadyExistsError(WorkflowStoreError):
    pass


class RunNotFoundError(WorkflowStoreError):
    pass


class RunStatusMismatchError(WorkflowStoreError):
    def __init__(
        self,
        run_id: str,
        expected_status: RunStatus,
        actual_status: RunStatus,
    ) -> None:
        self.run_id = run_id
        self.expected_status = expected_status
        self.actual_status = actual_status
        super().__init__(
            f"run {run_id} has status {actual_status.value}, "
            f"expected {expected_status.value}"
        )


class UnsupportedSchemaVersionError(WorkflowStoreError):
    pass


class CandidateNotFoundError(WorkflowStoreError):
    pass


class CandidateDecisionNotAllowedError(WorkflowStoreError):
    def __init__(self, run_id: str, candidate_id: str, reason: str) -> None:
        self.run_id = run_id
        self.candidate_id = candidate_id
        self.reason = reason
        super().__init__(reason)
