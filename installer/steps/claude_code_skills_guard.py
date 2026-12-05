"""Claude Code runs the skills guard before every file write."""
from installer import claude_code


def run(ctx):
    claude_code.set_hook(
        ctx,
        event="PreToolUse",
        matcher="Write|Edit|NotebookEdit",
        script="skills_guard.py",
        timeout=10,
        legacy=("skills-guard",),  # the bash guard this hook replaces
    )
