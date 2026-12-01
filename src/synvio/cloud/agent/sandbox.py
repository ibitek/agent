"""One disposable Vercel Sandbox per agent run: commands, builds and render checks.

The VM starts from the prepared developer image (Node, Playwright Chromium, the
React starter with node_modules, and the visual_review helper). It has no
credentials, no public ports and no network except the npm registry, which is
opened only for the duration of an install. Nothing runs on the API host.
"""
import base64
import hashlib
import json
import shlex
import time

ROOT = "/vercel/sandbox/project"
TIME_LIMIT = 300  # the Vercel function limit; the VM never outlives its run by more
MAX_OUTPUT = 6000
PREVIEW_PORT = 4173
MAX_SCREENSHOT_BYTES = 1_000_000


class SandboxUnavailable(RuntimeError):
    pass


class Output:
    def __init__(self, limit=60_000):
        self.value, self.limit = "", limit

    def write(self, text):
        self.value = (self.value + text)[-self.limit:]
        return len(text)

    def flush(self):
        pass


def tail(text, limit=MAX_OUTPUT):
    text = text.strip()
    return text if len(text) <= limit else "… (earlier output omitted)\n" + text[-limit:]


def available(store):
    from ..dev_environment import prepared
    try:
        return bool(prepared(store))
    except Exception:
        return False


class AgentSandbox:
    def __init__(self, store, task):
        self.store, self.task = store, task
        self.box, self.synced, self.compute, self.server = None, {}, None, None

    # ------------------------------------------------------------ lifecycle
    def start(self):
        if self.box is not None:
            return self.box
        from ..dev_environment import prepared
        from ..retail import track_compute
        from vercel.sandbox import NetworkPolicy, SandboxResources, SnapshotSource
        from vercel.sandbox import sync as sandbox
        image = prepared(self.store)
        if not image:
            raise SandboxUnavailable("The coding environment is not prepared yet, so commands and checks cannot run.")
        self.compute = track_compute(self.store, self.task["id"], "agent", TIME_LIMIT)
        self.compute.__enter__()
        self.box = sandbox.create_sandbox(source=SnapshotSource(snapshot_id=image["snapshot_id"]), persistent=False,
                                          execution_time_limit=TIME_LIMIT, resources=SandboxResources(vcpus=1, memory=2048),
                                          ports=[], env={}, network_policy=NetworkPolicy.deny_all(),
                                          tags={"app": "kaelia", "purpose": "agent"})
        self.box.fs.mkdir(ROOT, recursive=True)
        return self.box

    def close(self):
        try:
            if self.box is not None:
                self.box.stop()
                self.box.destroy()
        except Exception:
            pass
        finally:
            self.box = None
            if self.compute is not None:
                self.compute.__exit__(None, None, None)
                self.compute = None

    # ------------------------------------------------------------ files
    def sync(self, files):
        box = self.start()
        changed = {path: text for path, text in files.items()
                   if self.synced.get(path) != hashlib.sha256(text.encode("utf-8")).hexdigest()}
        removed = [path for path in self.synced if path not in files]
        if changed:
            with box.fs.batch() as batch:
                for path, text in changed.items():
                    batch.write_text(f"{ROOT}/{path}", text)
            self.synced.update({path: hashlib.sha256(text.encode("utf-8")).hexdigest() for path, text in changed.items()})
        if removed:
            box.run_command("rm", ["-f", *[f"{ROOT}/{path}" for path in removed]], kill_after=10, capture_output=True)
            for path in removed:
                self.synced.pop(path, None)

    # ------------------------------------------------------------ commands
    def run(self, command, *, timeout=60, network=False):
        from vercel.sandbox import NetworkPolicy
        box = self.start()
        timeout = max(5, min(int(timeout or 60), 120))
        output = Output()
        if network:
            box.update(network_policy=NetworkPolicy.custom(allow={"registry.npmjs.org": ()}))
        started = time.monotonic()
        try:
            result = box.run_command("bash", ["-lc", command], cwd=ROOT, kill_after=timeout, stdout=output, stderr=output,
                                     env={"CI": "1", "NPM_CONFIG_USERCONFIG": "/dev/null", "NPM_CONFIG_FUND": "false",
                                          "NPM_CONFIG_AUDIT": "false", "NPM_CONFIG_UPDATE_NOTIFIER": "false"})
        finally:
            if network:
                box.update(network_policy=NetworkPolicy.deny_all())
        timed_out = result.returncode in {-9, 124, 137}
        return {"exit_code": result.returncode, "timed_out": timed_out, "seconds": round(time.monotonic() - started, 1),
                "output": tail(output.value)}

    def install(self, files):
        """node_modules from the image when the lockfile matches the starter, else npm install from the registry."""
        from ..dev_environment import CACHE, starter_files
        if "package.json" not in files:
            return None
        if files.get("package-lock.json") and files.get("package-lock.json") == starter_files().get("package-lock.json"):
            return self.run(f"test -d node_modules || cp -a {CACHE}/node_modules ./node_modules", timeout=60)
        return self.run("npm install --ignore-scripts --no-audit --no-fund --registry=https://registry.npmjs.org", timeout=110, network=True)

    # ------------------------------------------------------------ verification
    def check(self, files, runtime, *, screenshots=True):
        """Build (apps), serve and render-check (web/app). Returns a compact, honest result."""
        self.sync(files)
        result = {"passed": True, "steps": [], "views": [], "screenshots": []}
        serve_dir = ROOT
        package = {}
        try:
            package = json.loads(files.get("package.json") or "{}")
        except ValueError:
            pass
        scripts = package.get("scripts") or {}
        if runtime == "app" or (runtime == "source" and "build" in scripts):
            installed = self.install(files)
            if installed is not None:
                result["steps"].append({"step": "install", **installed})
                if installed["exit_code"] != 0:
                    result["passed"] = False
                    return result
            built = self.run("npm run build -- --base=./" if runtime == "app" else "npm run build", timeout=110)
            result["steps"].append({"step": "build", **built})
            if built["exit_code"] != 0:
                result["passed"] = False
                return result
            serve_dir = f"{ROOT}/dist"
        if runtime == "source" and "test" in scripts and "build" not in scripts:
            installed = self.install(files)
            tested = self.run("npm test --silent", timeout=110)
            result["steps"] += [{"step": "install", **installed}] if installed else []
            result["steps"].append({"step": "test", **tested})
            result["passed"] = tested["exit_code"] == 0
            return result
        if runtime == "source" and "build" not in scripts:
            result["steps"].append({"step": "none", "output": "No automatic checks for this repository; use run_command for its own tests."})
            return result
        self.render(serve_dir, result, screenshots)
        return result

    def render(self, directory, result, screenshots):
        from ..browser_sessions import PYTHON
        from ..dev_environment import HELPER
        box = self.box
        if self.server is not None:
            try:
                self.server.kill()
            except Exception:
                pass
        self.server = box.create_command("python3", ["-m", "http.server", str(PREVIEW_PORT), "--bind", "127.0.0.1", "--directory", directory],
                                         env={}, kill_after=TIME_LIMIT)
        probe = (f"import socket,time\nfor i in range(30):\n try:\n  socket.create_connection(('127.0.0.1',{PREVIEW_PORT}),timeout=.2).close();break\n"
                 " except OSError:time.sleep(.1)\nelse:raise SystemExit('preview server did not start')")
        box.run_command("python3", ["-c", probe], kill_after=8, capture_output=True, check=True)
        output = Output()
        review = box.run_command(PYTHON, [HELPER, "--url", f"http://127.0.0.1:{PREVIEW_PORT}", "--root", ROOT],
                                 kill_after=45, stdout=output, stderr=output, env={})
        try:
            data = json.loads(output.value.strip().splitlines()[-1])
        except (ValueError, IndexError):
            result["passed"] = False
            result["steps"].append({"step": "render", "exit_code": review.returncode, "output": tail(output.value)})
            return
        result["views"] = [{"viewport": view["viewport"], "issues": view["issues"][:8], "title": view["metrics"].get("title"),
                            "horizontal_overflow": view["metrics"].get("horizontalOverflow")} for view in data.get("views", [])]
        result["passed"] = result["passed"] and bool(data.get("passed"))
        result["steps"].append({"step": "render", "exit_code": review.returncode, "output": "Rendered desktop and mobile in Chromium."})
        if screenshots:
            for view in data.get("views", []):
                try:
                    raw = box.fs.read_bytes(f"{ROOT}/{view['screenshot']}")
                except Exception:
                    continue
                if len(raw) <= MAX_SCREENSHOT_BYTES and raw.startswith(b"\x89PNG"):
                    result["screenshots"].append("data:image/png;base64," + base64.b64encode(raw).decode())

    def describe(self, result):
        """Text the model reads (screenshots travel separately as images)."""
        lines = ["Checks passed." if result["passed"] else "Checks FAILED."]
        for step in result["steps"]:
            status = "ok" if step.get("exit_code", 0) == 0 and not step.get("timed_out") else f"exit {step.get('exit_code')}" + (" (timed out)" if step.get("timed_out") else "")
            lines.append(f"- {step['step']}: {status}" + (f"\n{step['output']}" if step.get("output") and status != "ok" else ""))
        for view in result["views"]:
            issues = "; ".join(view["issues"]) or "no console errors, no overflow"
            lines.append(f"- {view['viewport']} render: {issues}")
        if not result["views"] and result["passed"]:
            lines.append("No render check for this project type.")
        return "\n".join(lines)


def quote(value):
    return shlex.quote(value)
