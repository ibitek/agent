"""Evaluation runs: one builder + model over the suite, one case at a time, scored by deterministic checks.

A run is advanced by the open Evaluations page (POST /advance every few
seconds): when the current case's task has finished it is scored, its
temporary project is removed from the project list, and the next case starts.
Every case is an ordinary task with a hard budget, so the normal limits,
metering and daily spending limit apply. Scores feed the model cards' ratings.
"""
import hashlib
import json
import re
import time
import uuid
from decimal import Decimal
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

SUITE = json.loads(Path(__file__).with_name("suite.json").read_text(encoding="utf-8"))
CASES = {case["id"]: case for case in SUITE["cases"]}
KIND, INDEX, SCORES = "eval-run", "eval-runs", "model-scores"
MAX_CASE_BUDGET = Decimal("3")  # service USD per case; the owner's daily limit still applies

router = APIRouter(prefix="/api/evals")


# ---------------------------------------------------------------- scoring

def _texts(files, path):
    return {path: files[path]} if path else files


def check(rule, files, report):
    kind, path = rule["type"], rule.get("path")
    if kind == "file_exists":
        return path in files
    if kind == "report_success":
        return bool(report and report.get("success"))
    if kind == "verified":
        return bool(report and report.get("verification_level") in {"build", "render", "build_and_render", "checks"})
    if path and path not in files:
        return False  # a missing file fails the check instead of breaking the score
    texts = _texts(files, path)
    if kind == "contains":
        return any(rule["text"] in text for text in texts.values())
    if kind == "contains_any":
        return any(rule["text"].lower() in text.lower() for text in texts.values())
    if kind == "regex_any":
        return any(re.search(rule["pattern"], text, re.I) for text in texts.values())
    if kind == "regex_count":
        return sum(len(re.findall(rule["pattern"], text, re.I)) for text in texts.values()) >= int(rule.get("min", 1))
    raise ValueError(f"Unknown check type {kind}.")


def score(case, files, report):
    results = [{"name": rule["name"], "passed": check(rule, files or {}, report), "weight": rule.get("weight", 1)} for rule in case["checks"]]
    total = sum(item["weight"] for item in results)
    earned = sum(item["weight"] for item in results if item["passed"])
    return round(10 * earned / total, 1) if total else 0.0, results


# ---------------------------------------------------------------- storage

def _store():
    from ..store import Store
    return Store()


def save(store, run):
    store.put_json(KIND, run["id"], run, expiry=90 * 24 * 60 * 60)
    return run


def summarise(run):
    done = [case for case in run["cases"] if case["status"] in {"done", "failed"}]
    scores = [case["score"] for case in done if case.get("score") is not None]
    costs = [Decimal(case["cost_usd"]) for case in done if case.get("cost_usd")]
    durations = [case["duration_s"] for case in done if case.get("duration_s")]
    return {"cases_done": len(done), "cases_total": len(run["cases"]),
            "score": round(sum(scores) / len(scores), 1) if scores else None,
            "success_rate": round(sum(1 for case in done if case.get("success")) / len(done), 2) if done else None,
            "cost_usd": str(sum(costs, Decimal(0))) if costs else "0",
            "avg_cost_usd": str((sum(costs, Decimal(0)) / len(costs)).quantize(Decimal("0.0001"))) if costs else None,
            "avg_duration_s": round(sum(durations) / len(durations)) if durations else None}


def public(run):
    return {**run, "summary": summarise(run)}


# ---------------------------------------------------------------- cases as tasks

def project_id(run_id, case_id):
    return hashlib.sha256(f"eval:{run_id}:{case_id}".encode()).hexdigest()[:32]


def seed_fixture(store, run, case):
    """A completed parent revision holding the case's starting files (no lock, no model)."""
    if not case["baseline"]:
        return None
    value = hashlib.sha256(f"eval-fixture:{run['id']}:{case['id']}".encode()).hexdigest()[:32]
    now = time.time()
    store.fields(value, id=value, status="completed", task="Evaluation fixture: " + case["title"], workspace="project",
                 model=run["model"], model_id=run["model_id"], runtime=case["runtime"], operation="edit", created_at=now,
                 updated_at=now, deadline=now, report=None, error=None, thread_id=value, parent_id=None,
                 project_id=project_id(run["id"], case["id"]), followup_context=[], images=[], model_budget_usd=0.01)
    store.put_json("files", value, case["baseline"])
    store.put_json("thread-head", value, value)
    return value


def start_case(store, run, entry):
    from ..app import Task, create_task_with_id
    case = CASES[entry["case_id"]]
    parent = seed_fixture(store, run, case)
    value = uuid.uuid4().hex
    from ..routing_settings import provider_budget
    created = create_task_with_id(Task(task=case["prompt"], runtime=case["runtime"], operation="edit", parent_id=parent,
                                       project_id=None if parent else project_id(run["id"], case["id"]), model_id=run["model_id"],
                                       model_budget_usd=provider_budget(run["budget_per_case_usd"])), value)
    entry.update(status="running", task_id=created["id"], started_at=time.time())
    return created["id"]


def finish_case(store, run, entry, task):
    case = CASES[entry["case_id"]]
    files = store.get_json("files", task["id"]) or {}
    report = task.get("report") or {}
    value, results = score(case, files, report)
    from ..pricing import text_category
    from ..retail import service_amount
    cost = (task.get("cost_record") or {}).get("estimated_cost_usd")
    entry.update(status="done" if task["status"] == "completed" else "failed", score=value, checks=results,
                 success=bool(report.get("success")), reason=report.get("reason") or task.get("error"),
                 cost_usd=service_amount(cost, text_category(task.get("model"))) if cost else None, duration_s=round(report.get("duration_seconds") or (time.time() - entry["started_at"])),
                 steps=report.get("steps_used"), verification=report.get("verification_level"), finished_at=time.time())
    # Evaluation projects never clutter the owner's project list.
    pid = task.get("project_id")
    if pid:
        store.call("ZREM", store.key("projects"), pid)
        store.call("DEL", store.key("project-meta", pid))


def record_scores(store, run):
    """Agent runs rate the model in the Coding role (owner's own evaluations only)."""
    summary = summarise(run)
    if run["builder"] != "agent" or summary["score"] is None or summary["cases_done"] < 3:
        return
    scores = store.get_json(SCORES, "all") or {}
    scores.setdefault(run["model"], {})["coder"] = {"score": summary["score"], "tasks": summary["cases_done"], "at": time.time(), "run": run["id"]}
    store.put_json(SCORES, "all", scores, expiry=None)


# ---------------------------------------------------------------- API

class Start(BaseModel):
    builder: str = Field(pattern=r"^(?:agent|codex)$")
    model_id: str | None = Field(default=None, max_length=140)
    cases: str | list[str] = "quick"
    budget_per_case_usd: float = Field(default=1.0, gt=0, le=float(MAX_CASE_BUDGET))
    confirm: bool = False


@router.get("")
def overview():
    store = _store()
    ids = store.call("ZREVRANGE", store.key(INDEX), 0, 19) or []
    runs = [public(run) for value in ids if (run := store.get_json(KIND, value))]
    return {"suite": [{key: case[key] for key in ("id", "title", "category", "runtime", "quick")} | {"checks": len(case["checks"])} for case in SUITE["cases"]],
            "runs": runs, "max_case_budget_usd": str(MAX_CASE_BUDGET)}


@router.post("")
def start(body: Start, request: Request):
    from .. import auth
    from ..common import resolve_model
    auth.check_origin(request)
    selected = [case["id"] for case in SUITE["cases"] if case["quick"]] if body.cases == "quick" else \
        [case["id"] for case in SUITE["cases"]] if body.cases == "all" else [value for value in body.cases if value in CASES]
    if not selected:
        raise HTTPException(422, "Choose at least one evaluation case.")
    model_id = body.model_id or ("agent:auto" if body.builder == "agent" else "codex:gpt-6.1-sol")
    if body.builder == "agent" and not model_id.startswith("agent:"):
        raise HTTPException(422, "Kaelia Agent evaluations use agent:auto or agent:<model>.")
    if body.builder == "codex" and not model_id.startswith("codex:"):
        raise HTTPException(422, "Codex evaluations use a codex: model.")
    model = resolve_model(model_id)
    budget = Decimal(str(body.budget_per_case_usd))
    maximum = budget * len(selected)
    if not body.confirm:
        return {"confirm_required": True, "cases": len(selected), "max_total_usd": format(maximum.normalize(), "f"),
                "note": "Each case is a real task billed to your gateway or OpenAI account, up to the budget per case."}
    store = _store()
    run = {"id": uuid.uuid4().hex, "builder": body.builder, "model_id": model_id, "model": model, "status": "running",
           "budget_per_case_usd": format(budget.normalize(), "f"), "max_total_usd": format(maximum.normalize(), "f"), "created_at": time.time(),
           "cases": [{"case_id": value, "title": CASES[value]["title"], "category": CASES[value]["category"], "status": "pending"} for value in selected]}
    save(store, run)
    store.call("ZADD", store.key(INDEX), run["created_at"], run["id"])
    return public(run)


@router.post("/{value}/advance")
async def advance(value: str, request: Request):
    from ..app import execute_task, task_row
    store = _store()
    run = store.get_json(KIND, value)
    if not run:
        raise HTTPException(404, "Evaluation not found.")
    if run["status"] != "running":
        return public(run)
    lock = store.key("eval-advance", value)
    if not store.call("SET", lock, "1", "NX", "EX", 30):
        return public(run)  # another tab is advancing this run
    try:
        return await _advance(store, run, value, request)
    finally:
        store.call("DEL", lock)


async def _advance(store, run, value, request):
    from ..app import execute_task, task_row
    current = next((entry for entry in run["cases"] if entry["status"] == "running"), None)
    if current:
        task = task_row(store, current["task_id"])
        if task["status"] == "queued":
            await execute_task(task["id"], request)  # the page re-triggers a queued case that never started
            return public(run)
        if task["status"] == "running":
            return public(run)
        finish_case(store, run, current, task)
        save(store, run)
    pending = next((entry for entry in run["cases"] if entry["status"] == "pending"), None)
    if not pending:
        run.update(status="done", finished_at=time.time())
        save(store, run)
        record_scores(store, run)
        return public(run)
    try:
        task_id = start_case(store, run, pending)
    except HTTPException as exc:
        if exc.status_code == 429:  # another task holds the workspace: try again on the next advance
            return public(run)
        pending.update(status="failed", score=0.0, reason=str(exc.detail), checks=[])
        save(store, run)
        return public(run)
    save(store, run)
    await execute_task(task_id, request)
    return public(store.get_json(KIND, value) or run)


@router.post("/{value}/stop")
def stop(value: str, request: Request):
    from .. import auth
    auth.check_origin(request)
    store = _store()
    run = store.get_json(KIND, value)
    if not run:
        raise HTTPException(404, "Evaluation not found.")
    for entry in run["cases"]:
        if entry["status"] == "pending":
            entry["status"] = "skipped"
    run.update(status="stopped", finished_at=time.time())
    save(store, run)
    return public(run)
