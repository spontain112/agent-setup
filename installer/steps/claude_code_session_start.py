"""Claude Code runs the session-start program when a session starts or is
resumed. What that program does (skill linking) is decided in
hooks/session_start.py, not here."""
from installer import claude_code


def run(ctx):
    claude_code.set_hook(
        ctx,
        event="SessionStart",
        matcher="startup|resume",
        script="session_start.py",
        timeout=30,  # session_start.py stops its own tasks before this
    )
