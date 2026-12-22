#!/usr/bin/env python3
"""Find, plan, or create a Git worktree.

    worktree.py list [--under FOLDER]       list existing checkouts
    worktree.py path BRANCH                 print the folder for a worktree of BRANCH
    worktree.py create BRANCH [--base REF]  create it there and print the folder

Run `path` and `create` inside the repo. New worktrees go to one place:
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
from itertools import chain
from pathlib import Path

QUIET = {"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
GIT_SELECTION = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX", "GIT_COMMON_DIR",
                 "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE")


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


def run(args, cwd, check=True, env=None):
    program = find(args[0])
    if program is None:
        raise Failed("%s is not installed" % args[0])
    result = subprocess.run(
        [program] + args[1:], cwd=str(cwd), env=dict(os.environ if env is None else env, **QUIET),
        stdin=subprocess.DEVNULL,
        capture_output=True, encoding="utf-8", errors="replace",
    )
    if check and result.returncode != 0:
        raise Failed((result.stderr or result.stdout).strip() or "%s failed" % args[0])
    return result


def inventory(under):
    env = os.environ.copy()
    for key in GIT_SELECTION:
        env.pop(key, None)
    env["GIT_NO_LAZY_FETCH"] = "1"

    def git(cwd, *args, check=True):
        return run(["git", "--no-optional-locks", *args], cwd, check=check, env=env)

    if under is None:
        folders = (Path.cwd(),)
    else:
        under = Path(under).expanduser()
        if not under.is_dir():
            raise Failed("not a directory: %s" % under)
        folders = (folder for folder in sorted(under.iterdir()) if (folder / ".git").exists())

    seen = set()
    for folder in folders:
        result = git(folder, "worktree", "list", "--porcelain", "-z", check=under is None)
        if result.returncode or not result.stdout:
            continue
        records = iter(result.stdout.rstrip("\0").split("\0\0"))
        first = next(records)
        repo = Path(first.split("\0", 1)[0].removeprefix("worktree ")).resolve()
        if repo in seen:
            continue
        seen.add(repo)

        for record in chain((first,), records):
            fields = dict(field.split(" ", 1) if " " in field else (field, "") for field in record.split("\0"))
            path = Path(fields["worktree"])
            branch = fields.get("branch", "").removeprefix("refs/heads/")
            head = fields.get("HEAD", "")
            subject = "-"
            if head.strip("0"):
                log = git(folder, "log", "-1", "--format=%s", head, "--", check=False)
                if log.returncode == 0:
                    subject = log.stdout.rstrip("\r\n") or "-"
            if "bare" in fields:
                status = "bare"
            elif not path.is_dir():
                status = "missing"
            elif "prunable" in fields:
                status = "unavailable"
            else:
                changes = git(path, "-c", "core.fsmonitor=false", "status", "--porcelain=v1",
                              "--untracked-files=normal", "--ignore-submodules=none", check=False)
                status = "unknown" if changes.returncode else "dirty" if changes.stdout else "clean"
            yield repo.name, branch or ("detached" if "detached" in fields else "-"), status, subject, str(path)


def list_worktrees(under):
    rows = inventory(under)
    first = next(rows, None)
    if first is None:
        print("No Git checkouts found.")
        return
    print("Repo\tBranch\tStatus\tLast commit\tPath")
    for row in chain((first,), rows):
        print("\t".join(field if field.isprintable() else repr(field) for field in row))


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
    parser = argparse.ArgumentParser(description="Find, plan, or create a Git worktree.")
    commands = parser.add_subparsers(dest="command", required=True)
    listing = commands.add_parser("list", help="list existing checkouts of the current repo")
    listing.add_argument("--under", metavar="FOLDER", help="list repos directly under this folder instead")
    commands.add_parser("path", help="print the folder for a worktree of BRANCH").add_argument("branch")
    make = commands.add_parser("create", help="create a worktree of BRANCH there and print the folder")
    make.add_argument("branch")
    make.add_argument("--base", help="where a new branch starts (default: the current commit)")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        if args.command == "list":
            list_worktrees(args.under)
            return 0
        here = Path.cwd()
        path = free_folder(main_checkout(here), args.branch)
        if args.command == "create":
            create(here, args.branch, path, args.base)
    except Failed as error:
        sys.stderr.write("worktree.py: %s\n" % error)
        return 1
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
