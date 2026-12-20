#!/usr/bin/env python3
"""Context task: git worktrees that look done with.

    context_worktrees.py                  the session's repo, from {"cwd": ...} on standard input
    context_worktrees.py --all FOLDER...  every repo given, or inside a folder given

Run by session_start.py, it reports on the repo the session works in. Run
by hand with --all, it sweeps other repos. It prints plain text, nothing
when it finds nothing, never removes anything and always exits 0.

A linked worktree is a candidate when
  - its folder is gone (git worktree prune clears it),
  - its branch's newest pull request is merged, or closed without merging,
    and the worktree has no commit after that pull request's head,
  - or it is a detached checkout already contained in the main branch.
A locked worktree, the one this session works in and one another Herdr
agent works in are left out. Uncommitted files are counted (node_modules
ignored); when git cannot tell, it says so.

Folders and branch names are untrusted text: they are cleaned and capped
before they are printed. Standard library only.
"""
import json
import os
import subprocess
import sys
import unicodedata
from pathlib import Path

TIMEOUT = 5
MAX_LINES = 20
MAX_FIELD = 120
QUIET = {"GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0", "GCM_INTERACTIVE": "never",
         "GH_PROMPT_DISABLED": "1", "GH_NO_UPDATE_NOTIFIER": "1"}
# Inherited, these would make git look at another repo than the folder given.
GIT_SELECTION = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX", "GIT_COMMON_DIR",
                 "GIT_OBJECT_DIRECTORY", "GIT_NAMESPACE")


def clean(value, limit=MAX_FIELD):
    """`value` as one line of printable text, at most `limit` characters."""
    text = "".join(" " if unicodedata.category(c)[0] in "CZ" else c for c in str(value))
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def show_folder(path):
    """A folder for the text, with the home folder shown as ~."""
    home = os.path.expanduser("~").rstrip("/\\")
    path = os.path.normpath(str(path))
    if path.startswith(home) and path[len(home):len(home) + 1] in ("", "/", "\\"):
        path = "~" + path[len(home):]
    return clean(path)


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


def run(args, cwd):
    """Standard output of a command, or None when it fails or is missing."""
    program = find(args[0])
    if program is None:
        return None
    env = dict(os.environ, **QUIET)
    for name in GIT_SELECTION:
        env.pop(name, None)
    try:
        result = subprocess.run(
            [program] + args[1:], cwd=str(cwd), env=env, stdin=subprocess.DEVNULL,
            capture_output=True, timeout=TIMEOUT, encoding="utf-8", errors="replace",
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout if result.returncode == 0 else None


def same_or_inside(path, folder):
    try:
        Path(path).resolve().relative_to(Path(folder).resolve())
        return True
    except (ValueError, OSError):
        return False


# ---- git ---------------------------------------------------------------


def main_checkout(cwd):
    """The main checkout of the repo `cwd` is in, or None."""
    common = run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd)
    if not common:
        return None
    common = Path(common.strip())
    return common.parent if common.name == ".git" else None


def worktrees(repo):
    """Linked worktrees of `repo`: dicts with path, branch (or None),
    head, locked and prunable."""
    out = run(["git", "worktree", "list", "--porcelain", "-z"], repo)
    if out is None:
        return []
    found, current = [], {}
    for field in out.split("\0"):
        if not field:
            if current:
                found.append(current)
            current = {}
            continue
        key, _, value = field.partition(" ")
        current[key] = value
    if current:
        found.append(current)
    trees = []
    for fields in found[1:]:  # the first is the main checkout
        if "bare" in fields:
            continue
        branch = fields.get("branch", "")
        trees.append({
            "path": fields.get("worktree", ""),
            "branch": branch[len("refs/heads/"):] if branch.startswith("refs/heads/") else None,
            "head": fields.get("HEAD", ""),
            "locked": "locked" in fields,
            "prunable": "prunable" in fields,
        })
    return trees


def contained(path, commit, target):
    """Whether `commit` is `target` or an ancestor of it."""
    return commit == target or run(["git", "merge-base", "--is-ancestor", commit, target], path) is not None


def main_branch(repo):
    """The remote's main branch as `origin/<name>`, or None."""
    named = run(["git", "rev-parse", "--abbrev-ref", "refs/remotes/origin/HEAD"], repo)
    if named and named.strip().startswith("origin/"):
        return named.strip()
    for ref in ("origin/main", "origin/master"):
        if run(["git", "rev-parse", "--verify", "--quiet", "refs/remotes/" + ref], repo):
            return ref
    return None


def uncommitted(path):
    """How many files have uncommitted changes, node_modules left out;
    None when git cannot tell."""
    out = run(["git", "status", "--porcelain=v1", "-z", "--untracked-files=normal"], path)
    if out is None:
        return None
    fields = out.split("\0")
    count, index = 0, 0
    while index < len(fields):
        entry = fields[index]
        index += 1
        if len(entry) < 4:
            continue
        if entry[0] in "RC":
            index += 1  # the original name of a rename or copy
        if "node_modules" not in entry[3:].replace("\\", "/").rstrip("/").split("/"):
            count += 1
    return count


# ---- GitHub ------------------------------------------------------------


def pull_requests(repo):
    """The newest pull request per head branch, or {} when gh is missing
    or fails."""
    out = run(["gh", "pr", "list", "--state", "all", "--limit", "200",
               "--json", "number,state,headRefName,headRefOid"], repo)
    newest = {}
    try:
        items = json.loads(out) if out else []
    except ValueError:
        return {}
    for pr in items if isinstance(items, list) else []:
        if isinstance(pr, dict) and isinstance(pr.get("headRefName"), str):
            if pr["headRefName"] not in newest or pr.get("number", 0) > newest[pr["headRefName"]].get("number", 0):
                newest[pr["headRefName"]] = pr
    return newest


# ---- Herdr -------------------------------------------------------------


def herdr_folders():
    """Folders other Herdr agents work in."""
    if os.environ.get("HERDR_ENV") != "1":
        return []
    program = os.environ.get("HERDR_BIN_PATH")
    named = program and os.path.isabs(program) and os.path.isfile(program)
    out = run([program if named else "herdr", "agent", "list"], ".")
    try:
        agents = json.loads(out).get("result", {}).get("agents", []) if out else []
    except (ValueError, AttributeError):
        return []
    pane = os.environ.get("HERDR_PANE_ID")
    return [a["cwd"] for a in agents
            if isinstance(a, dict) and isinstance(a.get("cwd"), str) and a.get("pane_id") != pane]


# ---- the report --------------------------------------------------------


def candidates(repo, busy=()):
    """Lines for the worktrees of `repo` that look done with."""
    trees = [t for t in worktrees(repo)
             if not t["locked"] and not any(same_or_inside(f, t["path"]) for f in busy)]
    prs = pull_requests(repo) if any(t["branch"] for t in trees if not t["prunable"]) else {}
    main = None
    lines = []
    for tree in trees:
        path = tree["path"]
        if tree["prunable"] or not os.path.isdir(path):
            lines.append("- %s: the folder is gone (`git worktree prune` clears it)" % show_folder(path))
            continue
        if tree["branch"]:
            pr = prs.get(tree["branch"])
            if not pr or pr.get("state") not in ("MERGED", "CLOSED"):
                continue
            oid = pr.get("headRefOid")
            if not isinstance(oid, str) or not tree["head"] or not contained(path, tree["head"], oid):
                continue
            how = "merged" if pr["state"] == "MERGED" else "closed without merging"
            why = "branch %s, PR #%s %s" % (clean(tree["branch"]), clean(pr.get("number"), 10), how)
        else:
            main = main or main_branch(repo)
            if not main or not tree["head"] or not contained(path, tree["head"], main):
                continue
            why = "detached, already in %s" % clean(main.split("/", 1)[1])
        count = uncommitted(path)
        if count is None:
            why += ", uncommitted files unknown"
        elif count:
            why += ", %d uncommitted file%s" % (count, "" if count == 1 else "s")
        lines.append("- %s (%s)" % (show_folder(path), why))
    if len(lines) > MAX_LINES:
        lines = lines[:MAX_LINES] + ["- and %d more" % (len(lines) - MAX_LINES)]
    return lines


ADVICE = ("Candidates only: tell the user, and remove one only when they agree "
          "(`git worktree remove <folder>`), never one with uncommitted files.")


def session(data):
    cwd = data.get("cwd") if isinstance(data, dict) else None
    if not isinstance(cwd, str) or not os.path.isdir(cwd):
        return ""
    repo = main_checkout(cwd)
    if repo is None:
        return ""
    lines = candidates(repo, busy=[cwd] + herdr_folders())
    if not lines:
        return ""
    return "\n".join(["Worktrees of this repo that look done with. " + ADVICE] + lines)


def sweep(folders):
    repos = []
    for folder in map(Path, folders):
        if (folder / ".git").is_dir():
            repos.append(folder)
        elif folder.is_dir():
            repos.extend(sorted(p.parent for p in folder.glob("*/.git") if p.is_dir()))
    busy = [os.getcwd()] + herdr_folders()
    blocks = []
    for repo in repos:
        lines = candidates(repo, busy)
        if lines:
            blocks.append("\n".join(["%s:" % show_folder(repo)] + lines))
    if not blocks:
        return ""
    return "\n\n".join(["Worktrees that look done with. " + ADVICE] + blocks)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    if args[:1] == ["--all"]:
        text = sweep(args[1:])
    else:
        text = session(json.loads(sys.stdin.buffer.read().decode("utf-8")))
    if text:
        print(text)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
