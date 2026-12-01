"""Who does the work for a run, behind one shared contract.

The coordinator (``select``) picks exactly one executor per run:

* ``codex``          - Codex CLI in a Vercel Sandbox: work on the repository.
* ``web-builder``    - OpenJarvis engine writing web/app/source files.
* ``openjarvis-dev`` - OpenJarvis developer agent with real tests (python).
* ``verify``         - run the existing checks; never opens a model.

Every executor gets a ``RunContext`` and uses it for the three things that
must behave the same everywhere: events (Live/Activity), the spending limit
(``meter``) and cancellation (``check_stop``). Executors never write their own
cost callbacks or pause checks.
"""
import time
from dataclasses import dataclass
from pathlib import Path

from ..common import reasoning_for, redact_data
from ..interruptions import check_paused
from ..metering import MeteredEngine
from ..sandbox_runner import VercelTestRunner, project_files

DEFAULT_BUDGET_USD = 0.10


@dataclass
class RunContext:
    store: object
    task: dict
    baseline: dict
    policy: dict
    root: Path

    @property
    def task_id(self):
        return self.task["id"]

    def event(self, data):
        self.store.event(self.task_id, redact_data(data))

    def check_stop(self):
        check_paused(self.store, self.task_id)

    def meter(self, engine):
        """The only way an executor may call a model: under the run's limit, with cost persisted."""
        return MeteredEngine(engine, self.task["model"], self.task.get("model_budget_usd", DEFAULT_BUDGET_USD),
                             lambda event: self.store.write_cost(self.task_id, event))

    def config(self):
        from synvio.config import SYNVIOConfig
        policy = self.policy
        return SYNVIOConfig(provider="openai", engine="cloud", model_override=self.task["model"],
                            reasoning_mode=reasoning_for(self.task["model_id"]),
                            agent_steps_limit=policy["steps_per_attempt"], tool_execution_limit=policy["tool_calls_per_task"],
                            max_repair_attempts=1, total_step_limit=policy["steps_per_attempt"],
                            total_tool_limit=policy["tool_calls_per_task"], max_test_runs=policy["model_test_runs"],
                            test_timeout_seconds=policy["test_timeout_seconds"])


class CodexExecutor:
    name, purpose = "codex", "repository"

    def run(self, ctx):
        from ..codex_cli import run as codex_run
        return codex_run(ctx.store, ctx.task, ctx.baseline)


class WebBuilderExecutor:
    name, purpose = "web-builder", "repository"

    def run(self, ctx):
        from ..gateway import engine_for
        from ..web_builder import build
        with engine_for(ctx.config()) as engine:
            return build(ctx.store, ctx.task, ctx.baseline, ctx.meter(engine), check_stop=ctx.check_stop)


def _runner(ctx, workspace):
    runner = VercelTestRunner(workspace, timeout=ctx.policy["test_timeout_seconds"])
    runner.usage_owner = (ctx.store, ctx.task_id)
    runner.check_available()  # Test infrastructure must be ready before any paid model call.
    return runner


def _workspace(ctx):
    from synvio.autodev.workspace import Workspace
    workspace = Workspace.from_files(ctx.baseline, root=ctx.root / "project")
    workspace.clear_mutations()
    return workspace


class VerifyExecutor:
    name, purpose = "verify", "checks"

    def run(self, ctx):
        workspace = _workspace(ctx)
        runner = _runner(ctx, workspace)
        started = time.monotonic()
        outcome = runner.run()
        ctx.check_stop()
        test = outcome.to_dict()
        store, task, task_id = ctx.store, ctx.task, ctx.task_id
        # Verification is read-only: do not publish a global project update.
        store.put_json("files", task_id, project_files(workspace))
        store.put_json("thread-head", task.get("thread_id", task_id), task_id)
        cost = MeteredEngine(object(), task["model"], task.get("model_budget_usd", DEFAULT_BUDGET_USD)).summary()
        result = {"task": task["task"], "success": outcome.passed,
                  "reason": "tests_passed" if outcome.passed else "tests_failed",
                  "operation": "verify", "files_created": [], "files_modified": [],
                  "tests": [test], "final_test": test, "tokens": {}, "steps_used": 0,
                  "tool_calls": 0, "attempts": 1, "duration_seconds": time.monotonic() - started,
                  "estimated_cost_usd": 0.0, "cost_record": cost,
                  "attempt_details": [{"final_answer": "The checks passed. No project files were changed." if outcome.passed else "The checks failed. No project files were changed. See the actual output."}]}
        status = "completed" if outcome.passed else "failed"
        store.fields(task_id, status=status, report=result, cost_record=cost, updated_at=time.time())
        ctx.event({"event": "task_finished", "status": status, "success": outcome.passed})
        return 0


class OpenJarvisDeveloperExecutor:
    name, purpose = "openjarvis-dev", "repository"

    def run(self, ctx):
        from synvio.autodev.agent import DeveloperAgent
        from ..followups import prompt_for
        from ..gateway import engine_for
        from ..persona import PERSONA
        workspace = _workspace(ctx)
        runner = _runner(ctx, workspace)
        store, task, task_id = ctx.store, ctx.task, ctx.task_id
        with engine_for(ctx.config()) as engine:
            metered = ctx.meter(engine)

            def live_event(event):
                ctx.event(event)
                if event.get("event") == "tool_call" and event.get("tool") == "dev_write_file" and event.get("success"):
                    store.checkpoint(task_id, {"version": 1, "restart_from_files": True}, project_files(workspace))
                    ctx.event({"event": "preview_updated"})

            agent = DeveloperAgent(engine=metered, workspace=workspace, config=ctx.config(), model=task["model"],
                                   test_runner=runner, on_event=live_event)
            report = agent.fix(PERSONA + "\n\n" + prompt_for(task))
        ctx.check_stop()
        result = redact_data(report.to_dict())
        result.update(task=task["task"], workspace_root="project", log_path=f"tasks/{task_id}/events",
                      cost_record=metered.summary())
        recorded = [call for call in metered.calls if call["state"] == "recorded"]
        result["tokens"] = {
            "prompt_tokens": sum(call["input_tokens"] for call in recorded),
            "completion_tokens": sum(call["output_tokens"] for call in recorded),
            "total_tokens": sum(call["input_tokens"] + call["output_tokens"] for call in recorded),
        } if recorded else {}
        result["tokens_complete"] = not bool(metered.reserved_unknown)
        result["estimated_cost_usd"] = float(result["cost_record"]["estimated_cost_usd"])
        status = "completed" if report.success else "failed"
        store.finish(task, project_files(workspace), status, result)
        ctx.event({"event": "task_finished", "status": status, "success": report.success})
        return 0


class KaeliaAgentExecutor:
    """Kaelia's own agent: native tools on any routed model (Vercel AI Gateway / OpenRouter)."""
    name, purpose = "kaelia-agent", "repository"

    def run(self, ctx):
        from ..agent.loop import run as agent_run
        from ..model_router import RoutedEngine
        return agent_run(ctx.store, ctx.task, ctx.baseline, ctx.meter(RoutedEngine()), policy=ctx.policy, check_stop=ctx.check_stop)


EXECUTORS = {executor.name: executor for executor in (CodexExecutor(), WebBuilderExecutor(), VerifyExecutor(), OpenJarvisDeveloperExecutor(), KaeliaAgentExecutor())}


def select(task):
    """The coordinator's one decision: which executor runs this task."""
    if task.get("operation") == "verify":
        return EXECUTORS["verify"]
    if task.get("model_id", "").startswith(("codex:", "codex-browser:")):
        return EXECUTORS["codex"]
    if task.get("model_id", "").startswith("agent:") and task.get("runtime") in {"web", "app", "source"}:
        return EXECUTORS["kaelia-agent"]
    if task.get("runtime") in {"web", "app", "source"}:
        return EXECUTORS["web-builder"]
    return EXECUTORS["openjarvis-dev"]
