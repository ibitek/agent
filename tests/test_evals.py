"""Stage E: evaluation suite, scoring and the sequential run API. No provider calls."""
import pytest

from synvio.cloud import app as cloud
from synvio.cloud.evals import service

from test_routing_settings import catalog  # noqa: F401
from test_cloud_api import client, login  # noqa: F401


def test_every_case_is_meaningful_its_starting_files_do_not_pass():
    for case in service.SUITE["cases"]:
        score, results = service.score(case, case["baseline"], {"success": True, "verification_level": "render"})
        assert score < 7, (case["id"], score, results)


def test_a_correct_fix_scores_high_and_a_wrong_one_low():
    case = service.CASES["bugfix-counter"]
    fixed = {**case["baseline"], "app.js": case["baseline"]["app.js"].replace("getElementById('counter')", "getElementById('count')")}
    good, _ = service.score(case, fixed, {"success": True})
    wrong, _ = service.score(case, {**case["baseline"], "style.css": "body{}"}, {"success": True})
    assert good == 10.0 and wrong < 5
    landing = service.CASES["landing-new"]
    page = ('<h1>Mąka i Miód</h1><p>Chleb 12,50 zł</p><p>Rogal 4,00 zł</p><p>Tort 89,00 zł</p>'
            '<form><input type="email"></form><style>@media (max-width:600px){}</style>')
    assert service.score(landing, {"index.html": page}, {"success": True})[0] == 10.0


def finish(client, task_id, files, success=True):
    store = cloud.get_store()
    store.put_json("files", task_id, files)
    store.fields(task_id, status="completed" if success else "paused",
                 report={"success": success, "reason": "static_preview_ready", "duration_seconds": 42, "steps_used": 7, "verification_level": "render"},
                 cost_record={"estimated_cost_usd": "0.0200"})
    store.release(task_id)


def test_run_confirms_cost_runs_cases_in_order_scores_and_cleans_up(client, catalog, monkeypatch):
    login(client)
    started = []

    async def execute(value, request):
        started.append(value)
        return {"id": value}
    monkeypatch.setattr(cloud, "execute_task", execute)
    ask = client.post("/api/evals", json={"builder": "agent", "cases": ["bugfix-counter", "edit-heading-buttons", "landing-new"], "budget_per_case_usd": 1}).json()
    assert ask["confirm_required"] and ask["max_total_usd"] == "3"
    run = client.post("/api/evals", json={"builder": "agent", "cases": ["bugfix-counter", "edit-heading-buttons", "landing-new"], "budget_per_case_usd": 1, "confirm": True}).json()
    assert run["status"] == "running" and run["model"] == "moonshotai/kimi-k2.7-code"

    run = client.post(f"/api/evals/{run['id']}/advance").json()
    first = run["cases"][0]
    task = client.get("/api/tasks/" + first["task_id"]).json()
    assert first["status"] == "running" and started == [first["task_id"]] and task["model_id"] == "agent:auto" and task["parent_id"]
    assert task["model_budget_usd"] == pytest.approx(1 / 1.3)
    assert client.post(f"/api/evals/{run['id']}/advance").json()["cases"][1]["status"] == "pending"  # still running: nothing new starts

    base = service.CASES["bugfix-counter"]["baseline"]
    finish(client, first["task_id"], {**base, "app.js": base["app.js"].replace("'counter'", "'count'")})
    run = client.post(f"/api/evals/{run['id']}/advance").json()
    assert run["cases"][0]["score"] == 10.0 and run["cases"][0]["cost_usd"] and run["cases"][1]["status"] == "running"
    assert run["cases"][0]["task_id"] not in {item["id"] for item in client.get("/api/projects").json()["items"]}

    for index in (1, 2):
        finish(client, run["cases"][index]["task_id"], service.CASES[run["cases"][index]["case_id"]]["baseline"] or {"index.html": "<p>todo</p>"}, success=False)
        run = client.post(f"/api/evals/{run['id']}/advance").json()
    assert run["status"] == "done" and run["summary"]["cases_done"] == 3 and run["summary"]["success_rate"] == pytest.approx(0.33)
    assert client.get("/api/projects").json()["items"] == []  # evaluation projects never reach the sidebar
    from synvio.cloud.model_roles import evaluated_scores, _scores_memo
    _scores_memo.update(at=0.0)
    rating = evaluated_scores()["moonshotai/kimi-k2.7-code"]["coder"]
    assert rating["tasks"] == 3 and rating["score"] == run["summary"]["score"]
    assert client.get("/api/evals").json()["runs"][0]["id"] == run["id"]


def test_stop_skips_the_remaining_cases(client, catalog):
    login(client)
    run = client.post("/api/evals", json={"builder": "agent", "cases": "quick", "confirm": True}).json()
    stopped = client.post(f"/api/evals/{run['id']}/stop").json()
    assert stopped["status"] == "stopped" and {case["status"] for case in stopped["cases"]} == {"skipped"}
    assert client.post("/api/evals", json={"builder": "codex", "model_id": "agent:auto", "confirm": True}).status_code == 422
