"""One bounded task worker. Invoked by an active /run request, never a detached thread.

The worker owns the run's lifecycle (load, baseline, failure handling, lease
release). Which executor does the work is the coordinator's decision
(``runs.executors.select``); the executors share events, limits and
cancellation through ``RunContext``.
"""

import os
import sys
import tempfile
import time
from pathlib import Path

from .common import limits, public_error, validate_files
from .interruptions import check_paused
from .runs.executors import RunContext, select
from .store import Store


def run(task_id):
    store = Store()
    task = store.get(task_id)
    if not task or task["status"] != "running":
        return 1
    temporary = tempfile.TemporaryDirectory(prefix="synvio-cloud-")
    os.environ["OPENJARVIS_HOME"] = str(Path(temporary.name) / "sdk")
    baseline = None
    try:
        source = store.get_json("files", task["parent_id"]) if task.get("parent_id") else store.project(task.get("project_id") or "default")
        if source is None:
            raise RuntimeError("The previous file snapshot expired. No model was called.")
        baseline = validate_files(source)
        check_paused(store, task_id)
        if not store.get_json("baseline", task_id):
            store.put_json("baseline", task_id, baseline)
        executor = select(task)
        store.event(task_id, {"event": "executor_selected", "executor": executor.name, "purpose": executor.purpose})
        return executor.run(RunContext(store=store, task=task, baseline=baseline, policy=limits(), root=Path(temporary.name)))
    except Exception as exc:
        from .interruptions import pause_details
        pause = pause_details(exc)
        if baseline is not None:
            try:
                preserved = store.get_json("files", task_id)
                if preserved is None:
                    preserved = baseline
                store.finish(task, preserved, "paused", {"task": task["task"], "success": False,
                    "reason": "work_paused", "cost_record": (store.get(task_id) or {}).get("cost_record") or {},
                    "attempt_details": [{"final_answer": public_error(exc)}]})
            except Exception:
                pass  # An expired lease cannot publish a revision.
        store.fields(task_id, status="paused", error=public_error(exc), updated_at=time.time(), **pause)
        store.event(task_id, {"event": "task_error", "error": public_error(exc)})
        return 1
    finally:
        store.release(task_id)
        temporary.cleanup()


if __name__ == "__main__":
    raise SystemExit(run(sys.argv[1]))
