#!/usr/bin/env python3
"""Where a new git worktree goes, and creating it there.

    worktree.py path BRANCH                 print the folder for a worktree of BRANCH
    worktree.py create BRANCH [--base REF]  create it there and print the folder

Run it inside the repo. Every worktree of every repo goes to one place:
<root>/<repo>/<branch>, where <repo> is the name of the repo's main
checkout, and characters that do not belong in a folder name become "-".
A folder that is already taken gets "-2", "-3" and so on.

The root is Herdr's worktree folder, ~/.herdr/worktrees, inside Herdr
(HERDR_ENV=1) and by default. Outside Herdr, `worktree_root` in
~/.config/agent-setup/settings.json names another.

`create` asks Herdr (`herdr worktree create`) inside Herdr, and git
(`git worktree add`) otherwise. A branch that exists is checked out; a new
one starts at REF, or at the current commit. Removing a worktree after its
branch is merged is left to `git worktree remove` or `herdr worktree
remove`. Standard library only.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

QUIET = {"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}


class Failed(Exception):
    pass


def run(args, cwd, check=True):
    program = shutil.which(args[0])
    if program is None:
        raise Failed("%s is not installed" % args[0])
    result = subprocess.run(
        [program] + args[1:], cwd=str(cwd), env=dict(os.environ, **QUIET), stdin=subprocess.DEVNULL,
        capture_output=True, encoding="utf-8", errors="replace",
    )
    if check and result.returncode != 0:
        raise Failed((result.stderr or result.stdout).strip() or "%s failed" % args[0])
    return result


def inside_herdr():
    return os.environ.get("HERDR_ENV") == "1"


def main_checkout(cwd):
    result = run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd, check=False)
    common = Path(result.stdout.strip()) if result.returncode == 0 else None
    if common is None or common.name != ".git":
        raise Failed("not inside a git repo with a main checkout: %s" % cwd)
    return common.parent


def root():
    default = Path.home() / ".herdr" / "worktrees"
    if inside_herdr():
        return default
    try:
        settings = json.loads((Path.home() / ".config" / "agent-setup" / "settings.json").read_text(encoding="utf-8"))
        configured = settings.get("worktree_root")
    except (OSError, ValueError, AttributeError):
        configured = None
    return Path(os.path.expanduser(configured)) if isinstance(configured, str) and configured else default


def folder_name(text):
    return re.sub(r"[^\w.-]+", "-", text).strip("-.") or "worktree"


def free_folder(repo, branch):
    base = root() / folder_name(repo.name) / folder_name(branch)
    path, number = base, 1
    while os.path.lexists(str(path)):
        number += 1
        path = base.with_name("%s-%d" % (base.name, number))
    return path


def create(repo, branch, path, base):
    if inside_herdr():
        program = os.environ.get("HERDR_BIN_PATH")
        args = [program if program and os.path.isfile(program) else "herdr", "worktree", "create",
                "--cwd", str(repo), "--branch", branch, "--path", str(path), "--no-focus"]
        if base:
            args += ["--base", base]
        run(args, repo)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    exists = run(["git", "rev-parse", "--verify", "--quiet", "refs/heads/" + branch], repo, check=False)
    if exists.returncode == 0:
        if base:
            raise Failed("branch %s exists already; --base is only for a new branch" % branch)
        run(["git", "worktree", "add", str(path), branch], repo)
    else:
        run(["git", "worktree", "add", "-b", branch, str(path)] + ([base] if base else []), repo)


def main():
    parser = argparse.ArgumentParser(description="Where a new git worktree goes, and creating it there.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("path", help="print the folder for a worktree of BRANCH").add_argument("branch")
    make = commands.add_parser("create", help="create a worktree of BRANCH there and print the folder")
    make.add_argument("branch")
    make.add_argument("--base", help="where a new branch starts (default: the current commit)")
    args = parser.parse_args()
    try:
        repo = main_checkout(Path.cwd())
        path = free_folder(repo, args.branch)
        if args.command == "create":
            create(repo, args.branch, path, args.base)
    except Failed as error:
        sys.stderr.write("worktree.py: %s\n" % error)
        return 1
    sys.stdout.reconfigure(encoding="utf-8")
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
