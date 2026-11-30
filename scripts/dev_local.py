"""Run Kaelia locally, offline, through the normal application path.

    python scripts/dev_local.py            # http://127.0.0.1:8000

What is real: the FastAPI app, sign-in, /api/assistant routing, task creation,
/api/tasks/{id}/run with its atomic claim, the worker, the coordinator
(``runs.executors.select``), RunContext events/limits/cancellation, /api/runs,
Live, Activity, Preview and Code & files.

What is replaced, and only here: Redis is an in-memory emulator, and the
executor is a scripted stand-in that edits files like a Codex run would. No
model is called and no request leaves this machine: any outbound HTTP raises.
Never deploy this file; production uses the real executors.

Sign in with the local-only test password below (or set SYNVIO_PASSWORD).
"""
import os
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

LOCAL_REDIS = "https://redis.local.test"
LOCAL_PASSWORD = "kaelia-local-dev-password-0001"  # Local-only test credential. Not used anywhere else.
os.environ.setdefault("SYNVIO_PASSWORD", LOCAL_PASSWORD)
os.environ.update({
    "SYNVIO_CLOUD_DEV": "1",
    "SYNVIO_SESSION_SECRET": "kaelia-local-dev-session-secret-0000000001",
    "UPSTASH_REDIS_REST_URL": LOCAL_REDIS, "UPSTASH_REDIS_REST_TOKEN": "local",
    "SYNVIO_ENABLE_TASKS": "1", "SYNVIO_SANDBOX_SNAPSHOT": "local-offline",
    "OPENAI_API_KEY": "offline-demo-key-never-sent",
})
for name in ("VERCEL", "SYNVIO_AUTH_PROVIDER", "SYNVIO_ENABLE_GATEWAY"):
    os.environ.pop(name, None)

import fakeredis  # noqa: E402
import httpx  # noqa: E402

redis = fakeredis.FakeRedis(decode_responses=True)
_real_post = httpx.post


def local_post(url, *, json=None, **kwargs):
    if url != LOCAL_REDIS:
        raise RuntimeError(f"Offline mode: blocked outbound request to {url}")
    return httpx.Response(200, json={"result": redis.execute_command(*json)}, request=httpx.Request("POST", url))


def blocked(*args, **kwargs):
    raise RuntimeError("Offline mode: outbound network is disabled.")


httpx.post = local_post
httpx.Client.send = blocked
httpx.AsyncClient.send = blocked

from synvio.cloud import app as cloud  # noqa: E402
from synvio.cloud import worker  # noqa: E402
from synvio.cloud.runs import executors  # noqa: E402

PAGE = """<!doctype html><html><head><meta name="viewport" content="width=device-width, initial-scale=1">
<style>body{margin:0;font-family:system-ui;background:#111;color:#f4f1ed;display:grid;place-items:center;min-height:100vh}
main{max-width:520px;padding:40px;border:1px solid #303030;border-radius:24px;background:#181818}
h1{margin:0 0 12px;font-size:34px;letter-spacing:-.04em}p{color:#a7a29c;line-height:1.6}
a{display:inline-block;margin-top:16px;padding:10px 16px;border-radius:12px;background:#f0ece6;color:#231e1a;text-decoration:none;font-weight:700}</style>
</head><body><main><h1>Kaelia Coffee</h1><p>Fresh beans, slow mornings. Order ahead and pick up in five minutes.</p><a href="#order">Order now</a></main></body></html>
"""


class ScriptedRepositoryExecutor:
    """Offline stand-in with the same contract as a repository executor: events, checks, files."""
    purpose = "repository"

    def __init__(self, name):
        self.name = name

    def run(self, ctx):
        steps = [
            {"event": "codex_workspace", "runtime": f"Offline scripted {self.name} executor (no model)", "execution_backend": "local"},
            {"event": "command_started", "command": "ls"},
            {"event": "command_result", "command": "ls", "returncode": 0, "stdout_tail": "index.html"},
            {"event": "tool_call", "tool": "dev_write_file", "path": "index.html", "success": True},
        ]
        for step in steps:
            ctx.check_stop()
            ctx.event(step)
            time.sleep(1.2)
        files = {**ctx.baseline, "index.html": PAGE}
        ctx.store.checkpoint(ctx.task_id, {"version": 1, "restart_from_files": True}, files)
        ctx.event({"event": "preview_updated"})
        time.sleep(1.2)
        ctx.check_stop()
        report = {"task": ctx.task["task"], "success": True, "files_created": [p for p in files if p not in ctx.baseline],
                  "files_modified": [p for p in files if p in ctx.baseline and ctx.baseline[p] != files[p]],
                  "preview_source_ready": True, "cost_record": ctx.meter(object()).summary(),
                  "attempt_details": [{"final_answer": "Built the landing page in index.html. Open Preview to see it."}]}
        ctx.store.finish(ctx.task, files, "completed", report)
        ctx.event({"event": "task_finished", "status": "completed", "success": True})
        return 0


_select = executors.select


def local_select(task):
    # The real coordinator decides; only repository executors are swapped for the offline script.
    chosen = _select(task)
    return ScriptedRepositoryExecutor(chosen.name) if chosen.purpose == "repository" else chosen


worker.select = local_select


async def run_locally(store, value, oidc_token=None):
    # Same worker and coordinator as production, in a thread instead of a subprocess.
    thread = threading.Thread(target=worker.run, args=(value,), daemon=True)
    thread.start()


cloud.run_worker = run_locally


def serve():
    import uvicorn
    from starlette.staticfiles import StaticFiles
    dist = Path(os.environ.get("KAELIA_WEB_DIST") or ROOT / "web" / "dist")  # another build, e.g. for before/after
    if not (dist / "index.html").exists():
        raise SystemExit("Build the web app first: npm run build")
    from starlette.exceptions import HTTPException as StaticMissing
    static = StaticFiles(directory=dist, html=True)

    async def application(scope, receive, send):
        # Like Vercel: /api goes to the Python app, everything else is the static web build (SPA fallback).
        if scope["type"] == "http" and not scope["path"].startswith("/api"):
            try:
                return await static(scope, receive, send)
            except StaticMissing:
                return await static({**scope, "path": "/", "raw_path": b"/"}, receive, send)
        return await cloud.app(scope, receive, send)

    print(f"Kaelia local (offline) on http://127.0.0.1:{os.environ.get('PORT', '8000')}  password: {os.environ['SYNVIO_PASSWORD']}")
    uvicorn.run(application, host="127.0.0.1", port=int(os.environ.get("PORT", "8000")), log_level="warning")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Kaelia local, offline")
    parser.add_argument("--port", default=os.environ.get("PORT", "8000"))
    parser.add_argument("--dist", default=os.environ.get("KAELIA_WEB_DIST"), help="serve another web build")
    args = parser.parse_args()
    os.environ["PORT"] = str(args.port)
    if args.dist:
        os.environ["KAELIA_WEB_DIST"] = args.dist
    serve()
