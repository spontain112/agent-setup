#!/usr/bin/env python3
"""Updater: at most once a day, fast-forward the clone this file is in.

    self_update.py                Runs at session start (see
                                  session_start.py). Checks whether an
                                  update is due and, if so, starts one in
                                  the background and returns at once.
    self_update.py --foreground   Does the update itself and returns when
                                  it is finished. The background run.

A fix pushed from one target reaches the others this way. The clone is
fetched daily, but an observed upstream commit must age seven full days
before it is fast-forwarded. After a successful fast-forward the installer
is applied again, with the
interpreter that runs this file, so copied files and new steps arrive too.

Nothing happens, silently, when

- the AGENT_SETUP_NO_UPDATE environment variable is set to anything,
- this file is not in the hooks folder of a git clone of the setup (it was
  copied by hand, or installed as a plugin),
- the clone is on a branch that tracks nothing, or on no branch,
- the clone has local changes, new files included,
- an update was already tried today, whether it worked or not,
- the fetch fails or takes too long, or
- the tracked branch cannot be reached by a fast-forward.

The day of the last try is kept in the clone's git folder
(agent-setup-last-update), so the clone stays clean. It is written before
the fetch: a target that is offline tries again tomorrow, not at every
session start.

Unlike the hooks, this program finds the clone from its own path. It
never asks for a password or passphrase, prints nothing and always exits
0. Standard library only.
"""
import datetime
import json
import math
import os
import subprocess
import sys
import time

STAMP = "agent-setup-last-update"
PENDING = "agent-setup-pending-update.json"
COOLDOWN_SECONDS = 7 * 24 * 60 * 60

# Seconds the fetch may take (AGENT_SETUP_UPDATE_TIMEOUT overrides it), a
# local git command may take, and the installer may take.
FETCH_TIMEOUT = 60.0
LOCAL_TIMEOUT = 10.0
INSTALL_TIMEOUT = 120.0

QUIET = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def git_environment():
    env = dict(os.environ)
    # The clone is named on the command line; a session started from
    # inside a git hook must not point git somewhere else.
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX"):
        env.pop(name, None)
    # Never ask for anything: not on the terminal, not in a window.
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_ASKPASS"] = ""
    env["SSH_ASKPASS_REQUIRE"] = "never"
    env["GCM_INTERACTIVE"] = "never"
    return env


class Clone:
    def __init__(self, folder):
        self.folder = folder
        self.env = git_environment()

    def git(self, *args, **options):
        """Standard output of a git command in the clone, or None when it
        failed or took too long."""
        try:
            result = subprocess.run(
                ["git", "-C", self.folder] + list(args),
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                universal_newlines=True, env=self.env, timeout=options.get("timeout", LOCAL_TIMEOUT),
            )
        except (OSError, subprocess.SubprocessError):
            return None
        return result.stdout.strip() if result.returncode == 0 else None

    def no_ssh_questions(self):
        """Make ssh fail instead of asking, unless the owner already chose
        how git runs ssh."""
        if "GIT_SSH_COMMAND" in self.env or "GIT_SSH" in self.env:
            return
        if self.git("config", "--get", "core.sshCommand"):
            return
        self.env["GIT_SSH_COMMAND"] = "ssh -oBatchMode=yes"


def find_clone():
    """The clone this file is in: a git work tree whose root holds the
    installer and, in its hooks folder, this file. None otherwise."""
    folder = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
    if not os.path.isfile(os.path.join(folder, "install.py")):
        return None
    clone = Clone(folder)
    root = clone.git("rev-parse", "--show-toplevel")
    try:
        if not root or not os.path.samefile(root, folder):
            return None
    except OSError:
        return None
    return clone


def stamp_path(clone):
    """Where the day of the last try is kept, or None when no update can
    be tried now: nothing tracked, or local changes."""
    if clone.git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}") is None:
        return None
    if clone.git("status", "--porcelain") != "":
        return None
    git_folder = clone.git("rev-parse", "--absolute-git-dir")
    if not git_folder or not os.path.isdir(git_folder):
        return None
    return os.path.join(git_folder, STAMP)


def tried_today(stamp, today):
    try:
        with open(stamp, encoding="utf-8") as handle:
            return handle.read().strip() == today
    except (OSError, ValueError):
        return False


def fetch_timeout():
    try:
        return float(os.environ["AGENT_SETUP_UPDATE_TIMEOUT"])
    except (KeyError, ValueError):
        return FETCH_TIMEOUT


def start_in_background():
    """Run this file with --foreground, detached from the session: it
    outlives the program that started it and shares none of its output."""
    options = dict(QUIET)
    if os.name == "nt":
        # No console window, and not stopped along with the caller.
        options["creationflags"] = 0x08000000 | 0x00000200  # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
    else:
        options["start_new_session"] = True
    subprocess.Popen([sys.executable, os.path.realpath(__file__), "--foreground"], **options)


def clear_pending(path):
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass


def cooled_candidate(clone, path, upstream, before, latest):
    """Keep the first observed snapshot until it has aged seven full days.

    Git commit dates can predate publication, so only this clone's first
    observation counts. A later descendant must wait its own cooldown.
    A rewritten upstream or invalid receipt starts a new observation.
    """
    if before == latest or clone.git("merge-base", "--is-ancestor", before, latest) is None:
        clear_pending(path)
        return None
    now = time.time()
    try:
        with open(path, encoding="utf-8") as handle:
            record = json.load(handle)
        commit = record["commit"]
        seen_at = record["seen_at"]
        valid = (
            record["upstream"] == upstream
            and isinstance(commit, str) and len(commit) in (40, 64)
            and all(c in "0123456789abcdef" for c in commit)
            and type(seen_at) in (int, float) and math.isfinite(seen_at)
            and 0 < seen_at <= now and commit != before
            and clone.git("merge-base", "--is-ancestor", before, commit) is not None
            and clone.git("merge-base", "--is-ancestor", commit, latest) is not None
        )
    except (OSError, ValueError, TypeError, KeyError):
        valid = False
    if valid:
        return commit if now - seen_at >= COOLDOWN_SECONDS else None
    # Atomically persist the receipt, outside the working tree.
    tmp = path + "." + str(os.getpid()) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump({"upstream": upstream, "commit": latest, "seen_at": now}, handle)
    os.replace(tmp, path)
    return None


def update(clone, stamp, today):
    with open(stamp, "w", encoding="utf-8") as handle:
        handle.write(today + "\n")

    clone.no_ssh_questions()
    if clone.git("fetch", "--quiet", timeout=fetch_timeout()) is None:
        return
    before = clone.git("rev-parse", "HEAD")
    upstream = clone.git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}")
    latest = clone.git("rev-parse", "@{upstream}")
    if not before or not upstream or not latest:
        return
    pending = os.path.join(os.path.dirname(stamp), PENDING)
    candidate = cooled_candidate(clone, pending, upstream, before, latest)
    if (candidate is None or clone.git("status", "--porcelain") != ""
            or clone.git("rev-parse", "HEAD") != before
            or clone.git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}") != upstream):
        return
    # Merge the exact observed commit, never a newer moving branch tip.
    if clone.git("merge", "--ff-only", "--quiet", candidate, timeout=60) is None:
        return
    after = clone.git("rev-parse", "HEAD")
    if after != candidate or before == after:
        return
    clear_pending(pending)

    # Something new arrived: apply the installer again, so that copies it
    # made are refreshed and new steps take effect.
    installer = os.path.join(clone.folder, "install.py")
    if os.path.isfile(installer):
        subprocess.run([sys.executable, installer, "--apply"], cwd=clone.folder, timeout=INSTALL_TIMEOUT, **QUIET)


def main(argv):
    if os.environ.get("AGENT_SETUP_NO_UPDATE"):
        return
    clone = find_clone()
    if clone is None:
        return
    stamp = stamp_path(clone)
    today = datetime.date.today().isoformat()
    if stamp is None or tried_today(stamp, today):
        return
    if argv == ["--foreground"]:
        update(clone, stamp, today)
    else:
        start_in_background()


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except Exception:
        pass
    sys.exit(0)
