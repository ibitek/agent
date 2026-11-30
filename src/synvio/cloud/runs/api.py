"""``/api/runs``: the stable contract for the conversation -> result flow."""
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from ..common import resolve_model
from . import cost
from .adapter import RunSpec, TaskWorkerAdapter
from .service import RunService

router = APIRouter(prefix="/api/runs")
ID = r"^[a-f0-9]{32}$"


class Estimate(BaseModel):
    model_id: str = "auto"
    max_cost_usd: float | None = Field(default=None, gt=0, allow_inf_nan=False)


class Create(Estimate):
    request_id: str = Field(pattern=ID)
    task: str = Field(min_length=1, max_length=10000)
    project_id: str | None = Field(default=None, pattern=ID)
    parent_id: str | None = Field(default=None, pattern=ID)
    runtime: str = Field(default="python", pattern=r"^(python|web|app|source)$")
    operation: str = Field(default="edit", pattern=r"^(edit|verify)$")
    start: bool = False


def service():
    from ..app import get_store
    return RunService(get_store(), TaskWorkerAdapter())


def run_id(value):
    import re
    if not re.fullmatch(r"[a-f0-9]{32}", value):
        raise HTTPException(404, "Run not found.")
    return value


@router.post("/estimate")
def estimate(body: Estimate):
    return cost.estimate(resolve_model(body.model_id), body.max_cost_usd)


@router.get("/executors")
def executors():
    """Who can do the work here, and what is missing. No model call, no secret values."""
    from .executors import EXECUTORS
    from .openjarvis import probe
    return {"executors": [{"name": item.name, "purpose": item.purpose} for item in EXECUTORS.values()],
            "openjarvis": probe()}


@router.post("", status_code=202)
async def create(body: Create, request: Request):
    spec = RunSpec(task=body.task, model_id=body.model_id, provider_budget_usd=None if body.max_cost_usd is None else float(cost.provider_cap(body.max_cost_usd)),
                   project_id=body.project_id, runtime=body.runtime, operation=body.operation, parent_id=body.parent_id)
    runs = service()
    created = runs.create(body.request_id, spec, body.max_cost_usd)
    if body.start and created["state"] == "queued":
        return await runs.start(created["id"], request) | {"replayed": created["replayed"]}
    return created


@router.post("/{value}/start")
async def start(value: str, request: Request):
    return await service().start(run_id(value), request)


@router.get("/{value}")
def get(value: str):
    return service().get(run_id(value))


@router.get("/{value}/events")
def events(value: str, after: int = Query(default=0, ge=0)):
    return service().events(run_id(value), after)


@router.post("/{value}/cancel")
def cancel(value: str):
    return service().cancel(run_id(value))
