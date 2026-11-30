"""Execution port. Everything that actually runs work sits behind this seam.

The run core never imports the worker or a provider. Swapping the adapter
(a fake in tests, a queue worker or Codex/OpenJarvis later) must not change
state, events or cost handling.
"""
import time
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class RunSpec:
    task: str
    model_id: str = "auto"
    provider_budget_usd: float | None = None
    project_id: str | None = None
    runtime: str = "python"
    operation: str = "edit"
    parent_id: str | None = None


class ExecutionAdapter(Protocol):
    name: str

    def submit(self, spec: RunSpec, run_id: str) -> str:
        """Create a queued run under ``run_id`` (reserved by the caller) and return it.

        Must not start paid work. Must refuse if ``run_id`` already exists.
        """

    def exists(self, store, run_id: str) -> bool:
        """Whether a run with this id was created, even if its creator crashed."""

    async def start(self, run_id: str, request) -> None:
        """Begin execution. Calling it twice must not execute twice."""

    def cancel(self, store, run_id: str) -> None:
        """Stop a queued run, or ask a running one to stop before its next paid call."""


class TaskWorkerAdapter:
    """Production adapter over the existing task, worker and pause machinery."""
    name = "task-worker"

    def submit(self, spec, run_id):
        from ..app import Task, create_task_with_id
        created = create_task_with_id(Task(task=spec.task, model_id=spec.model_id, model_budget_usd=spec.provider_budget_usd,
                                           project_id=spec.project_id, runtime=spec.runtime, operation=spec.operation, parent_id=spec.parent_id), run_id)
        return created["id"]

    def exists(self, store, run_id):
        return store.get(run_id) is not None

    async def start(self, run_id, request):
        from ..app import execute_task
        await execute_task(run_id, request)  # atomic claim: a second call is a no-op

    def cancel(self, store, run_id):
        from fastapi import HTTPException
        from ..app import cancel, pause_task, task_row
        status = task_row(store, run_id)["status"]
        if status not in {"queued", "running"}:
            return
        store.fields(run_id, cancel_requested=True)
        store.event(run_id, {"event": "cancel_requested", "text": "Cancel requested. No new model call will be sent."})
        try:
            cancel(run_id) if status == "queued" else pause_task(run_id)
        except HTTPException:
            pass  # The run moved on in the meantime; the view reflects the real state.
