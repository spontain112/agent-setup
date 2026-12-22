"""OKF validate, a hook this setup had until December 2026, is taken out of
every agent it was wired into. The hook is no longer in the clone, and pi
reports an error for an extension file that imports a missing one."""
from installer import claude_code, codex, pi

SCRIPT = "okf_validate.py"
LEGACY = ("okf-validate",)  # the earlier script in the local bin folder


def run(ctx):
    claude_code.remove_hook(ctx, event="PostToolUse", script=SCRIPT, legacy=LEGACY)
    codex.remove_hook(ctx, event="PostToolUse", script=SCRIPT, legacy=LEGACY)
    pi.remove_extension(ctx, "okf-validate.ts")
