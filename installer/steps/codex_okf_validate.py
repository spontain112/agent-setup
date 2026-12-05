"""Codex runs OKF validate after every patch it applies. The report says
when the hook is wired but cannot do anything on this target."""
from installer import codex, okf_needs


def run(ctx):
    if codex.hooks_file(ctx) is None:
        return
    codex.set_hook(
        ctx,
        event="PostToolUse",
        matcher="^apply_patch$",
        script=okf_needs.SCRIPT,
        timeout=30,
        status_message="okf-validate",
        legacy=("okf-validate",),  # the earlier script in the local bin folder
    )
    okf_needs.report_needs(ctx)
