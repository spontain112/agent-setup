"""Codex runs the skills guard before every tool call; the guard itself
picks out the file writes."""
from installer import codex


def run(ctx):
    codex.set_hook(
        ctx,
        event="PreToolUse",
        script="skills_guard.py",
        timeout=10,
        status_message="skills-guard",
        legacy=("skills-guard",),  # the bash guard this hook replaces
    )
