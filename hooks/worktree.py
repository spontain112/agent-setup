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
one starts at REF, or at the current commit, both read in the checkout it
is run from. A name Windows reserves (aux, con, nul...) gets a leading "_". Removing a worktree after its
branch is merged is left to `git worktree remove` or `herdr worktree
remove`. Standard library only.
"""
import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

QUIET = {"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}


class Failed(Exception):
    pass


def find(name):
    """The program `name` from an absolute folder on PATH, or None. Unlike
    shutil.which it never looks in the current folder (Windows does) or in
    a relative PATH entry, where a repo could plant a program of that name."""
    if os.path.isabs(name):
        return name if os.path.isfile(name) else None
    endings = [""]
    if os.name == "nt":
        endings = [e for e in os.environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD").split(";") if e]
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        folder = folder.strip('"')
        if not folder or not os.path.isabs(folder):
            continue
        for ending in endings:
            candidate = os.path.join(folder, name + ending)
            if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                return candidate
    return None


def run(args, cwd, check=True):
    program = find(args[0])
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


# Names Windows keeps for devices, with or without an extension.
RESERVED = {"CON", "PRN", "AUX", "NUL"} | {"%s%d" % (p, n) for p in ("COM", "LPT") for n in range(1, 10)}


def folder_name(text):
    name = re.sub(r"[^\w.-]+", "-", text).strip("-.") or "worktree"
    return "_" + name if name.split(".")[0].upper() in RESERVED else name


def free_folder(repo, branch):
    base = root() / folder_name(repo.name) / folder_name(branch)
    path, number = base, 1
    while os.path.lexists(str(path)):
        number += 1
        path = base.with_name("%s-%d" % (base.name, number))
    return path


def create(here, branch, path, base):
    """Create the worktree from the caller's checkout `here`: a new branch
    starts at its commit, and a relative base (HEAD~1) is read there."""
    exists = run(["git", "rev-parse", "--verify", "--quiet", "refs/heads/" + branch], here, check=False)
    if exists.returncode == 0:
        if base:
            raise Failed("branch %s exists already; --base is only for a new branch" % branch)
        start = None
    else:
        # rev-list gives the commit, also for a tag; no "^" in the argument,
        # which cmd.exe would eat where git is a .cmd file.
        start = run(["git", "rev-list", "-n", "1", base or "HEAD", "--"], here).stdout.strip()
    if inside_herdr():
        program = os.environ.get("HERDR_BIN_PATH")
        named = program and os.path.isabs(program) and os.path.isfile(program)
        args = [program if named else "herdr", "worktree", "create",
                "--cwd", str(here), "--branch", branch, "--path", str(path), "--no-focus"]
        if start:
            args += ["--base", start]
        run(args, here)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    if start:
        run(["git", "worktree", "add", "-b", branch, str(path), start], here)
    else:
        run(["git", "worktree", "add", str(path), branch], here)


def main():
    parser = argparse.ArgumentParser(description="Where a new git worktree goes, and creating it there.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("path", help="print the folder for a worktree of BRANCH").add_argument("branch")
    make = commands.add_parser("create", help="create a worktree of BRANCH there and print the folder")
    make.add_argument("branch")
    make.add_argument("--base", help="where a new branch starts (default: the current commit)")
    args = parser.parse_args()
    try:
        here = Path.cwd()
        path = free_folder(main_checkout(here), args.branch)
        if args.command == "create":
            create(here, args.branch, path, args.base)
    except Failed as error:
        sys.stderr.write("worktree.py: %s\n" % error)
        return 1
    sys.stdout.reconfigure(encoding="utf-8")
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
