#!/usr/bin/env python3
"""Install the agent setup on this target.

    python3 install.py            report what would change (dry run)
    python3 install.py --apply    make the changes

    --herdr                 also Herdr's skill and integrations
    --session-context       sessions start knowing the other agents and stale worktrees (kept)
    --no-session-context    turn that off again

Run it with the Python interpreter the hooks should use: that interpreter
is written into every command the installer configures. Safe to run again.
See README.md for how the installer is put together.
"""
import argparse
import importlib
import pkgutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO))
sys.dont_write_bytecode = True

from installer import steps  # noqa: E402
from installer.context import Context  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description="Install the agent setup on this target.")
    parser.add_argument("--apply", action="store_true", help="make the changes (default: report only)")
    parser.add_argument("--herdr", action="store_true", help="include Herdr's shared skill and agent integrations")
    parser.add_argument(
        "--session-context", action=argparse.BooleanOptionalAction, default=None,
        help="turn on (or off) the context a session starts with: other agents and stale worktrees; "
        "the choice is kept for later runs",
    )
    args = parser.parse_args()

    ctx = Context(repo=REPO, home=Path.home(), python=sys.executable, apply=args.apply, herdr=args.herdr,
                  session_context=args.session_context)

    # Every module in installer/steps is one step. Steps are independent:
    # each checks one thing and changes at most that.
    failed = False
    for info in sorted(pkgutil.iter_modules(steps.__path__), key=lambda m: m.name):
        try:
            importlib.import_module("installer.steps." + info.name).run(ctx)
        except Exception as error:  # one broken step must not hide the others
            failed = True
            ctx.inactive("step %s" % info.name, "failed: %r" % (error,))

    ctx.print_report()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
