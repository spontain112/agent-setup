"""Codex denies risky commands; PreToolUse cannot request approval."""
from installer import codex


def run(ctx):
    codex.set_hook(ctx, event="PreToolUse", script="command_guard.py", timeout=10,
                   status_message="command-guard")
