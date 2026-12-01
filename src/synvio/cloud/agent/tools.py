"""Workspace tools in the OpenAI-compatible function format every routed model understands.

Edits go through ``file_actions.apply`` so path safety, allowed file types and the
"do not wipe a file during a small edit" check stay identical to the other executors.
"""
import hashlib
import json
import re

from ..file_actions import UnsafeFileOperation, apply

MAX_OUTPUT = 8000
MAX_CALLS_PER_TURN = 6


def _fn(name, description, properties=None, required=()):
    return {"type": "function", "function": {"name": name, "description": description, "parameters": {
        "type": "object", "properties": properties or {}, "required": list(required), "additionalProperties": False}}}


TOOLS = [
    _fn("list_files", "List every file in the project with its size. The map is also in the first message; call this only after big changes."),
    _fn("read_file", "Read part of a text file. Prefer a targeted range; at most 200 lines per call. Re-reading an unchanged range returns a short note instead of the text.",
        {"path": {"type": "string"}, "start_line": {"type": "integer", "minimum": 1}, "end_line": {"type": "integer", "minimum": 1}}, ["path"]),
    _fn("search", "Find text in the project (regular expression, case-insensitive). Returns file, line number and the matching line with one line of context. Use it before reading whole files.",
        {"pattern": {"type": "string"}, "path_prefix": {"type": "string"}}, ["pattern"]),
    _fn("write_file", "Create a file or replace it completely. For an existing file prefer edit_file.",
        {"path": {"type": "string"}, "content": {"type": "string"}}, ["path", "content"]),
    _fn("edit_file", "Replace one exact, unique fragment of an existing file with new text. Include enough surrounding text to make it unique.",
        {"path": {"type": "string"}, "old": {"type": "string"}, "new": {"type": "string"}}, ["path", "old", "new"]),
    _fn("delete_file", "Delete a file. Only when the user asked for removal.", {"path": {"type": "string"}}, ["path"]),
    _fn("finish", "End the task with an accurate summary of what changed and anything not done. Call it only after the files are saved.",
        {"summary": {"type": "string"}}, ["summary"]),
]
SANDBOX_TOOLS = [
    _fn("run_command", "Run a shell command in the project's disposable Linux sandbox (Node, npm, Python, git). Use it for builds, tests, linters "
        "and inspecting output. Files you change here are NOT saved; edit files with edit_file/write_file. No network unless needs_network "
        "is true (npm registry only).",
        {"command": {"type": "string"}, "timeout_seconds": {"type": "integer", "minimum": 5, "maximum": 120},
         "needs_network": {"type": "boolean"}}, ["command"]),
    _fn("check_project", "Build (apps) and render the project in Chromium at desktop and mobile sizes: console errors, failed requests, horizontal "
        "overflow, empty pages, plus screenshots when you can see images. Run it after changes and before finish."),
]
MEMORY_TOOLS = [
    _fn("recall", "Bring back details from earlier steps that were summarised away (a file excerpt you read, a command's output, an error). "
        "Prefer this over re-reading when you only need what you saw before.", {"query": {"type": "string"}}, ["query"]),
    _fn("save_memory", "Save one durable fact about this project for future runs: stack, conventions, decisions, the owner's preferences. "
        "Not for progress notes or temporary details.", {"note": {"type": "string"}}, ["note"]),
]
DELEGATE_TOOLS = [
    _fn("delegate", "Hand a focused job to a subagent with a short brief (it does not see this conversation and has no tools). "
        "reviewer: checks your diff against the request before you finish — use it for multi-file or tricky changes. "
        "vision: inspects screenshots (after check_project) or the task's reference images and answers your question. "
        "researcher: one web search with cited sources, for facts or current docs you do not know. At most 6 per run.",
        {"role": {"type": "string", "enum": ["reviewer", "vision", "researcher"]}, "goal": {"type": "string"},
         "context": {"type": "string"}, "images": {"type": "string", "enum": ["screenshots", "reference", "none"]}}, ["role", "goal"]),
]
NAMES = {tool["function"]["name"] for tool in TOOLS + SANDBOX_TOOLS + MEMORY_TOOLS + DELEGATE_TOOLS}


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


class ReadCache:
    """Never send the model the same unchanged text twice."""

    def __init__(self, saved=None):
        self.seen = dict(saved or {})  # "path:start-end" -> [content hash, step]

    def check(self, files, path, start, end, step):
        key = f"{path}:{start}-{end}"
        current = digest(files.get(path, ""))
        previous = self.seen.get(key)
        self.seen[key] = [current, step]
        if previous and previous[0] == current:
            return f"Unchanged since step {previous[1]}: you already have lines {start}-{end} of {path} in context. Use them instead of reading again."
        return None


def truncate(text, limit=MAX_OUTPUT):
    if len(text) <= limit:
        return text
    head = text[: limit * 2 // 3]
    tail = text[-limit // 4:]
    return f"{head}\n… [{len(text) - len(head) - len(tail)} characters omitted] …\n{tail}"


def file_map(files):
    return "\n".join(f"{path} ({len(content.encode('utf-8'))} B)" for path, content in sorted(files.items()))


def search(files, pattern, prefix=""):
    try:
        regex = re.compile(pattern, re.IGNORECASE)
    except re.error as exc:
        raise ValueError(f"Invalid search pattern: {exc}") from None
    hits = []
    for path in sorted(files):
        if prefix and not path.startswith(prefix):
            continue
        lines = files[path].splitlines()
        for number, line in enumerate(lines, 1):
            if regex.search(line):
                before = lines[number - 2].strip()[:160] if number > 1 else ""
                after = lines[number].strip()[:160] if number < len(lines) else ""
                hits.append({"path": path, "line": number, "text": line.strip()[:240], "before": before, "after": after})
                if len(hits) >= 40:
                    return {"matches": hits, "truncated": True}
    return {"matches": hits, "truncated": False}


def as_action(name, args):
    """Tool call -> file_actions operation (the format LoopGuard and apply understand)."""
    if name == "list_files":
        return {"action": "list"}
    if name == "read_file":
        start = int(args.get("start_line") or 1)
        return {"action": "read", "path": args["path"], "start_line": start, "end_line": int(args.get("end_line") or start + 199)}
    if name == "write_file":
        return {"action": "write", "path": args["path"], "content": args["content"]}
    if name == "edit_file":
        return {"action": "patch", "path": args["path"], "old": args["old"], "new": args["new"]}
    if name == "delete_file":
        return {"action": "delete", "path": args["path"]}
    raise ValueError(f"Unknown tool {name}.")


def run_tool(name, args, files, *, request, application, source_only, cache, step):
    """Returns (files, changed paths, output text, live events)."""
    if name not in NAMES or name in {"finish", "run_command", "check_project", "recall", "save_memory", "delegate"}:
        raise ValueError(f"Unknown tool {name}.")
    if name == "search":
        result = search(files, str(args.get("pattern", "")), str(args.get("path_prefix") or ""))
        return files, [], json.dumps(result, ensure_ascii=False), [{"event": "tool_call", "tool": "search", "pattern": str(args.get("pattern", ""))[:120], "success": True}]
    if name == "list_files":
        return files, [], file_map(files) or "The project is empty.", []
    action = as_action(name, args)
    if name == "read_file":
        note = cache.check(files, action["path"], action["start_line"], action["end_line"], step)
        if note:
            return files, [], note, [{"event": "tool_call", "tool": "dev_read_file", "path": action["path"], "success": True, "cached": True}]
    try:
        files, changed, output, events = apply(action, files, request, application=application, source_only=source_only)
    except UnsafeFileOperation:
        raise
    return files, changed, truncate(output), events
