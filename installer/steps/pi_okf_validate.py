"""pi runs OKF validate after every write and edit. The report says when
the hook is wired but cannot do anything on this target."""
from installer import okf_needs, pi


def run(ctx):
    if pi.extensions_folder(ctx) is None:
        return
    # Same name as the extension of the earlier setup, which it replaces.
    pi.set_extension(ctx, "okf-validate.ts")
    okf_needs.report_needs(ctx)
