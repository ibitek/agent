"""Idempotent orchestration of a run over an adapter and the existing store."""
import hashlib
import json
import time
import uuid
from dataclasses import asdict

from fastapi import HTTPException

from ..common import public_error, resolve_model
from . import cost, events
from .adapter import RunSpec
from .state import RESUMABLE, derive_state, is_terminal

PREVIEWABLE_RUNTIMES = {"web", "app", "source"}


def fingerprint(spec, max_cost_usd):
    payload = json.dumps({**asdict(spec), "max_cost_usd": max_cost_usd}, sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


def result_target(task):
    """Where the finished work should open: Preview, Code & files or nowhere."""
    report = task.get("report") or {}
    produced = bool(report.get("files_created") or report.get("files_modified") or report.get("preview_source_ready"))
    if not produced:
        return {"produced_files": False, "open": None}
    return {"produced_files": True, "open": "preview" if task.get("runtime") in PREVIEWABLE_RUNTIMES else "code"}


def view(task):
    state = derive_state(task)
    try:
        estimate = cost.estimate(task["model"], None if task.get("model_budget_usd") is None else float(task["model_budget_usd"]) * float(cost.FACTOR))
    except (KeyError, ValueError):
        estimate = None
    return {
        "id": task["id"], "state": state.value, "terminal": is_terminal(state), "resumable": state in RESUMABLE,
        "task": str(task.get("task") or "")[:300], "model": {"id": task.get("model_id"), "name": task.get("model")},
        "runtime": task.get("runtime"), "result": result_target(task),
        "cost": {"estimate": estimate, "measured": cost.measured(task)},
        "error": public_error(RuntimeError(task["error"])) if task.get("error") else None,
        "created_at": task.get("created_at"), "updated_at": task.get("updated_at"),
    }


class RunService:
    def __init__(self, store, adapter):
        self.store, self.adapter = store, adapter

    def _task(self, run_id):
        from ..app import task_row
        return task_row(self.store, run_id)

    def get(self, run_id):
        return view(self._task(run_id))

    def events(self, run_id, after=0):
        self._task(run_id)
        return events.page(run_id, self.store.events(run_id, after), after)

    def create(self, request_id, spec, max_cost_usd):
        """Create at most one run per request id, even across a crash.

        The run id is reserved and stored with the request id BEFORE the task
        exists (state ``creating``). A crash between creating the task and
        marking the request ``created`` therefore leaves a record that names
        the task, and a retry adopts it instead of creating a second one.
        """
        marker = fingerprint(spec, max_cost_usd)
        cached = self.store.get_json("run-request", request_id)
        if cached and cached.get("state", "created") == "created":
            return self._replay(cached, marker)
        lock = self.store.key("run-create-lock", request_id)
        if not self.store.call("SET", lock, request_id, "NX", "EX", 60):
            raise HTTPException(409, "This request is already being created.")
        try:
            cached = self.store.get_json("run-request", request_id)  # a concurrent retry may have finished
            if cached:
                if cached["fingerprint"] != marker:
                    raise HTTPException(409, "This request identifier belongs to a different task or spending limit.")
                if cached.get("state", "created") == "created" or self.adapter.exists(self.store, cached["run_id"]):
                    # Interrupted after the task was created: adopt it, never submit again.
                    self._mark_created(request_id, marker, cached["run_id"])
                    return {**self.get(cached["run_id"]), "replayed": True}
                run_id = cached["run_id"]  # Interrupted before the task existed: safe to submit under the reserved id.
            else:
                estimate = cost.estimate(resolve_model(spec.model_id), max_cost_usd)
                if not estimate["affordable"]:
                    raise HTTPException(422, f"The spending limit is below the minimum for one model call (${estimate['minimum_call_usd']}). No work was started.")
                run_id = uuid.uuid4().hex
                self.store.put_json("run-request", request_id, {"fingerprint": marker, "run_id": run_id, "state": "creating"})
            self.adapter.submit(spec, run_id)
            self._mark_created(request_id, marker, run_id)
            return {**self.get(run_id), "replayed": False}
        finally:
            self.store.call("EVAL", "if redis.call('GET',KEYS[1])==ARGV[1] then return redis.call('DEL',KEYS[1]) else return 0 end", 1, lock, request_id)

    def _mark_created(self, request_id, marker, run_id):
        self.store.put_json("run-request", request_id, {"fingerprint": marker, "run_id": run_id, "state": "created"})

    def _replay(self, cached, marker):
        if cached["fingerprint"] != marker:
            raise HTTPException(409, "This request identifier belongs to a different task or spending limit.")
        return {**self.get(cached["run_id"]), "replayed": True}

    async def start(self, run_id, request):
        self._task(run_id)
        await self.adapter.start(run_id, request)
        return self.get(run_id)

    def cancel(self, run_id):
        self._task(run_id)
        self.adapter.cancel(self.store, run_id)
        return self.get(run_id)
