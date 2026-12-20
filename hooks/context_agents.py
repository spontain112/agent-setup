#!/usr/bin/env python3
"""Context task: the other agents Herdr runs on this machine.

Run by session_start.py with {"session_id": ..., "cwd": ...} on standard
input. Inside Herdr (HERDR_ENV=1) it asks `herdr agent list` and prints the
other agents as plain text, leaving out this session (by its session id or
by its pane, HERDR_PANE_ID). It prints nothing outside Herdr, when Herdr
fails or when no other agent runs, and always exits 0.

Names and folders come from other sessions, so they are untrusted: control
and formatting characters are removed, every field is capped and terminal
titles are left out. Standard library only.
"""
import json
import os
import shutil
import subprocess
import sys
import unicodedata

MAX_AGENTS = 20
MAX_FIELD = 80
TIMEOUT = 5


def clean(value, limit=MAX_FIELD):
    """`value` as one line of printable text, at most `limit` characters."""
    text = "".join(
        " " if unicodedata.category(c)[0] in "CZ" else c for c in str(value)
    )
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def show_folder(path):
    """A folder for the text, with the home folder shown as ~."""
    home = os.path.expanduser("~").rstrip("/\\")
    path = str(path)
    if path.startswith(home) and path[len(home):len(home) + 1] in ("", "/", "\\"):
        path = "~" + path[len(home):]
    return clean(path, 120)


def herdr():
    named = os.environ.get("HERDR_BIN_PATH")
    if named and os.path.isfile(named):
        return named
    return shutil.which("herdr")


def agents():
    program = herdr()
    if not program:
        return []
    result = subprocess.run(
        [program, "agent", "list"], stdin=subprocess.DEVNULL, capture_output=True,
        timeout=TIMEOUT, encoding="utf-8", errors="replace",
    )
    if result.returncode != 0:
        return []
    found = json.loads(result.stdout).get("result", {}).get("agents", [])
    return [a for a in found if isinstance(a, dict)]


def is_this_session(agent, session_id):
    session = agent.get("agent_session")
    value = session.get("value") if isinstance(session, dict) else None
    if session_id and value == session_id:
        return True
    pane = os.environ.get("HERDR_PANE_ID")
    return bool(pane) and agent.get("pane_id") == pane


def describe(agent):
    name = clean(agent.get("name") or agent.get("pane_id") or "?")
    line = "- %s (%s, %s)" % (name, clean(agent.get("agent") or "?", 30), clean(agent.get("agent_status") or "?", 30))
    if agent.get("cwd"):
        line += " in " + show_folder(agent["cwd"])
    return line


def context(session_id):
    others = [a for a in agents() if not is_this_session(a, session_id)]
    if not others:
        return ""
    lines = ["Other coding agents running in Herdr on this machine:"]
    lines += [describe(a) for a in others[:MAX_AGENTS]]
    if len(others) > MAX_AGENTS:
        lines.append("- and %d more" % (len(others) - MAX_AGENTS))
    lines.append("Use the herdr skill to read or message them. Ask the user before starting another agent.")
    return "\n".join(lines)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if os.environ.get("HERDR_ENV") != "1":
        return
    data = json.load(sys.stdin)
    if not isinstance(data, dict):
        return
    session_id = data.get("session_id")
    text = context(session_id if isinstance(session_id, str) else None)
    if text:
        print(text)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
