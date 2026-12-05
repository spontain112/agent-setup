#!/usr/bin/env python3
"""Session start: the one program every agent runs when a session starts.

Each agent's adapter has a single session-start entry, and it runs this
file. What happens at session start is decided here, in TASKS, so adding a
task never means touching an agent's configuration again.

It prints nothing, gives all tasks together a fixed amount of time, and
always exits 0: a session start is never delayed for long, made noisy or
failed by this setup.

A task is a Python program in the same folder as this file, run with the
interpreter that runs this file. A task that is missing (this file was
copied without it), fails or takes too long is skipped. Standard library
only.
"""
import os
import subprocess
import sys
import time

# Program and arguments of each task, in the order they run.
TASKS = [
    ["skills_link.py"],  # shared skills appear in Claude Code
    ["self_update.py"],  # the clone fast-forwards itself, in the background
]

# Seconds for all tasks together. Adapters give this program a little
# more than this before they stop it themselves.
TIME_LIMIT = 20.0


def time_limit():
    try:
        return float(os.environ["AGENT_SETUP_SESSION_START_TIMEOUT"])
    except (KeyError, ValueError):
        return TIME_LIMIT


def main():
    folder = os.path.dirname(os.path.abspath(__file__))
    deadline = time.time() + time_limit()
    for task in TASKS:
        program = os.path.join(folder, task[0])
        remaining = deadline - time.time()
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


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
