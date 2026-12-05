"""Codex runs the session-start program when a session starts or is
resumed. What that program does is decided in hooks/session_start.py."""
from installer import codex


def run(ctx):
    codex.set_hook(
        ctx,
        event="SessionStart",
        matcher="startup|resume",
        script="session_start.py",
        timeout=30,  # session_start.py stops its own tasks before this
    )
