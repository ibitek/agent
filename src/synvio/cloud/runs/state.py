"""Run state derived from a stored task row. Pure, no I/O."""
from enum import Enum


class RunState(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    CANCELLING = "cancelling"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    PAUSED = "paused"
    BUDGET_BLOCKED = "budget_blocked"


TERMINAL = frozenset({RunState.SUCCEEDED, RunState.FAILED, RunState.CANCELLED, RunState.PAUSED, RunState.BUDGET_BLOCKED})
# Terminal states from which the user may continue from saved work.
RESUMABLE = frozenset({RunState.FAILED, RunState.PAUSED, RunState.CANCELLED, RunState.BUDGET_BLOCKED})


def budget_blocked(task):
    """True when the spending guard, not the user or a crash, stopped the run."""
    error = str(task.get("error") or "")
    record = task.get("cost_record") or {}
    return task.get("failure_kind") == "budget" or "BudgetExceeded" in error or "AI budget has been reached" in error or any(
        call.get("preflight_exceeded") for call in record.get("calls") or [])


def derive_state(task):
    status = task.get("status")
    cancel = bool(task.get("cancel_requested"))
    if status == "queued":
        return RunState.QUEUED
    if status == "running":
        return RunState.CANCELLING if cancel or task.get("pause_requested") else RunState.RUNNING
    if status == "completed":
        return RunState.SUCCEEDED
    if status == "cancelled":
        return RunState.CANCELLED
    if status == "paused":
        if cancel:
            return RunState.CANCELLED
        return RunState.BUDGET_BLOCKED if budget_blocked(task) else RunState.PAUSED
    if status == "failed":
        return RunState.BUDGET_BLOCKED if budget_blocked(task) else RunState.FAILED
    raise ValueError(f"Unknown task status: {status!r}")


def is_terminal(state):
    return state in TERMINAL
