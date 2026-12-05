"""Claude Code runs OKF validate after every file write. The report says
when the hook is wired but cannot do anything on this target."""
from installer import claude_code, okf_needs


def run(ctx):
    if claude_code.settings_file(ctx) is None:
        return
    claude_code.set_hook(
        ctx,
        event="PostToolUse",
        matcher="Write|Edit",
        script=okf_needs.SCRIPT,
        timeout=30,
        legacy=("okf-validate",),  # the earlier script in the local bin folder
    )
    okf_needs.report_needs(ctx)
