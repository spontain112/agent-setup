#!/usr/bin/env python3
"""Session start: the one program every agent runs when a session starts.

Each agent's adapter has a single session-start entry, and it runs this
file. What happens at session start is decided here, in TASKS and
CONTEXT_TASKS, so adding a task never means touching an agent's
configuration again.

TASKS run silently: their output is discarded. CONTEXT_TASKS print plain
text for the agent to read (ADR 0002). They run only when the owner opted
in (`session_context` in ~/.config/agent-setup/settings.json, which
`install.py --session-context` sets) and the input is a known agent's:
Claude Code, Codex and omp send `session_id`, the Antigravity CLI (agy) sends
`conversationId`. Without the opt-in the input is not read. A context
task gets {"session_id": ..., "cwd": ...} on standard input, in UTF-8.
What they print is joined and wrapped once, in the shape
that agent reads; with nothing to say this program prints nothing.

All tasks together get a fixed amount of time, context tasks a shorter
deadline of their own; a context task still running then is killed with
its child processes, and what the others printed is kept. A task that is
missing (this file was copied without it), fails or takes too long is
skipped. It always exits 0: a session start is never delayed for long or
failed by this setup.

A task is a Python program in the same folder as this file, run with the
interpreter that runs this file. Standard library only.
"""
import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

# Program and arguments of each silent task, in the order they run.
TASKS = [
    ["skills_link.py"],  # shared skills appear in Claude Code
    ["self_update.py"],  # the clone fast-forwards itself, in the background
]

# Program and arguments of each context task, in the order their text is
# joined. They run at the same time, beside the silent tasks.
CONTEXT_TASKS = [
    ["context_agents.py"],  # the other agents Herdr runs
    ["context_worktrees.py"],  # worktrees of this repo that look done with
]

# Seconds for all tasks together. Adapters give this program a little
# more than this before they stop it themselves.
TIME_LIMIT = 20.0

# Seconds context tasks may take, counted from the start.
CONTEXT_TIME_LIMIT = 6.0

# Characters of context at most; what comes after is cut off.
CONTEXT_LIMIT = 8000

# Seconds and bytes of the agent's input read at most. An agent that
# leaves its end open must not hold the session start.
INPUT_TIME_LIMIT = 2.0
INPUT_LIMIT = 1 << 20

# Context tasks never wait for a password or a question.
QUIET = {"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never",
         "GH_PROMPT_DISABLED": "1", "GH_NO_UPDATE_NOTIFIER": "1"}


def seconds(variable, default):
    try:
        return float(os.environ[variable])
    except (KeyError, ValueError):
        return default


def opted_in():
    path = Path.home() / ".config" / "agent-setup" / "settings.json"
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("session_context") is True
    except (OSError, ValueError, AttributeError):
        return False


def read_input(seconds_left):
    """The agent's input as text (UTF-8, whatever the console uses), or ""
    when it does not end in time. Read from the file descriptor in a
    daemon thread, so an input that never ends is simply left behind."""
    chunks = []

    def read():
        try:
            size = 0
            while size < INPUT_LIMIT:
                chunk = os.read(sys.stdin.fileno(), 65536)
                if not chunk:
                    break
                chunks.append(chunk)
                size += len(chunk)
            chunks.append(None)  # ended
        except (OSError, ValueError, AttributeError):
            pass

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    reader.join(max(0.0, seconds_left))
    if reader.is_alive() or not chunks or chunks[-1] is not None:
        return ""
    return b"".join(chunks[:-1]).decode("utf-8", "replace")


def normalised(text):
    """(shape, input for context tasks) from an agent's input; shape is
    "agy", "hook" (Claude Code, Codex, omp) or None for anything else."""
    try:
        data = json.loads(text)
    except ValueError:
        return None, None
    if not isinstance(data, dict):
        return None, None
    if isinstance(data.get("conversationId"), str):
        shape, session = "agy", data["conversationId"]
    elif isinstance(data.get("session_id"), str):
        shape, session = "hook", data["session_id"]
    else:
        return None, None
    cwd = data.get("cwd")
    if not isinstance(cwd, str):
        paths = data.get("workspacePaths")
        cwd = paths[0] if isinstance(paths, list) and paths and isinstance(paths[0], str) else None
    return shape, {"session_id": session, "cwd": cwd}


def wrapped(shape, text):
    if shape == "agy":
        return {"injectSteps": [{"systemMessage": {"systemMessage": text}}]}
    return {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}}


class ContextTask:
    """One context task, started at once and read in a thread of its own."""

    def __init__(self, program, args, payload, deadline):
        self.output = None
        self.expired = False
        options = {}
        if os.name == "nt":
            options["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            options["start_new_session"] = True
        self.process = subprocess.Popen(
            [sys.executable, program] + args,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env=dict(os.environ, **QUIET), **options,
        )
        self.thread = threading.Thread(target=self._read, args=(payload,), daemon=True)
        self.thread.start()
        # The deadline holds on its own, also while silent tasks still run.
        self.timer = threading.Timer(max(0.0, deadline - time.monotonic()), self._expire)
        self.timer.daemon = True
        self.timer.start()

    def _expire(self):
        if self.process.poll() is None:
            self.expired = True
            self.kill()

    def _read(self, payload):
        try:
            out, _ = self.process.communicate(json.dumps(payload).encode("utf-8"))
        except (OSError, ValueError):
            return
        if self.process.returncode == 0:
            self.output = out.decode("utf-8", "replace").strip()

    def finish(self, deadline):
        self.thread.join(max(0.0, deadline - time.monotonic()))
        self.timer.cancel()
        if self.thread.is_alive() or self.expired:
            self.kill()
            self.thread.join(1.0)
            return ""
        return self.output or ""

    def kill(self):
        """Stop the task and every process it started."""
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.process.pid)],
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=5)
            else:
                os.killpg(self.process.pid, signal.SIGKILL)
        except (OSError, subprocess.SubprocessError):
            pass
        try:
            self.process.kill()
        except OSError:
            pass


def start_context(folder, payload, deadline):
    started = []
    for task in CONTEXT_TASKS:
        program = os.path.join(folder, task[0])
        if not os.path.isfile(program):
            continue
        try:
            started.append(ContextTask(program, task[1:], payload, deadline))
        except (OSError, subprocess.SubprocessError):
            pass
    return started


def run_silent(folder, deadline):
    for task in TASKS:
        program = os.path.join(folder, task[0])
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        if not os.path.isfile(program):
            continue
        try:
            subprocess.run(
                [sys.executable, program] + task[1:],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=remaining,
            )
        except (OSError, subprocess.SubprocessError):
            pass


def main():
    folder = os.path.dirname(os.path.abspath(__file__))
    start = time.monotonic()
    deadline = start + seconds("AGENT_SETUP_SESSION_START_TIMEOUT", TIME_LIMIT)
    context_deadline = min(deadline, start + seconds("AGENT_SETUP_CONTEXT_TIMEOUT", CONTEXT_TIME_LIMIT))

    tasks, shape = [], None
    if opted_in():  # otherwise the input is not even read
        wait = min(INPUT_TIME_LIMIT, context_deadline - time.monotonic())
        shape, payload = normalised(read_input(wait))
        if shape:
            tasks = start_context(folder, payload, context_deadline)
    run_silent(folder, deadline)
    texts = [t.finish(context_deadline) for t in tasks]
    text = "\n\n".join(t for t in texts if t)[:CONTEXT_LIMIT]
    if text:
        sys.stdout.write(json.dumps(wrapped(shape, text)) + "\n")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
