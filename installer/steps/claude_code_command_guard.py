"""Claude Code asks before risky commands."""
from installer import claude_code


def run(ctx):
    claude_code.set_hook(ctx, event="PreToolUse", matcher="Bash|PowerShell",
                         script="command_guard.py", timeout=10)
