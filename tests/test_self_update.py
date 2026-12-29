"""Updater: at session start, at most once a day, the clone fast-forwards
itself. A local bare repository stands in for the remote."""
import json
import shutil
import subprocess
import sys
import time
import unittest

from support import REPO, TempHomeTestCase

GIT = shutil.which("git")

# Stands in for the installer in the test clone: records how it was run.
INSTALLER = """\
import json, sys
from pathlib import Path
with open(str(Path.home() / "installer-runs"), "a", encoding="utf-8") as runs:
    runs.write(json.dumps({"args": sys.argv[1:], "python": sys.executable}) + "\\n")
print("installer output")
"""


@unittest.skipUnless(GIT, "git is not on PATH")
class SelfUpdateTestCase(TempHomeTestCase):
    """Gives each test `self.clone` (the clone on a target, holding the
    updater), `self.remote` (the bare repository it was cloned from) and
    `self.source` (where the owner pushes a fix from)."""

    def setUp(self):
        super().setUp()
        self.remote = self.work / "remote.git"
        self.source = self.work / "source"
        self.clone = self.work / "clone"
        self.remote.mkdir()
        self.git(self.remote, "init", "--bare")
        self.git(self.remote, "symbolic-ref", "HEAD", "refs/heads/main")
        (self.source / "hooks").mkdir(parents=True)
        self.git(self.source, "init")
        self.git(self.source, "symbolic-ref", "HEAD", "refs/heads/main")
        for name in ("self_update.py", "session_start.py"):
            shutil.copy(str(REPO / "hooks" / name), str(self.source / "hooks" / name))
        (self.source / "install.py").write_text(INSTALLER, encoding="utf-8")
        self.commit(self.source, "initial")
        self.git(self.source, "remote", "add", "origin", str(self.remote))
        self.git(self.source, "push", "-u", "origin", "main")
        self.git(self.work, "clone", str(self.remote), str(self.clone))
        self.updater = self.clone / "hooks" / "self_update.py"

    def env(self, **extra):
        # The suite turns the updater off (see support.py); here it is on.
        settings = {"AGENT_SETUP_NO_UPDATE": "", "GIT_CONFIG_NOSYSTEM": "1"}
        settings.update(extra)
        return super().env(**settings)

    def git(self, folder, *args):
        result = subprocess.run(
            [GIT, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
             "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false", *args],
            cwd=str(folder), env=self.env(), capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def commit(self, repo, message):
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-m", message)

    def head(self, repo):
        return self.git(repo, "rev-parse", "HEAD")

    def push_fix(self, name="fix.txt", eligible=True):
        """The owner pushes a fix from another target. Returns its commit."""
        (self.source / name).write_text("fixed\n", encoding="utf-8")
        self.commit(self.source, "fix " + name)
        self.git(self.source, "push", "origin", "main")
        commit = self.head(self.source)
        if eligible:
            # Simulate this exact upstream snapshot having been observed a week ago.
            self.seed_pending(commit, time.time() - 7 * 86400 - 10)
        return commit

    def seed_pending(self, commit, seen_at):
        pending = self.clone / ".git" / "agent-setup-pending-update.json"
        pending.write_text(json.dumps({"upstream": "origin/main", "commit": commit,
                                       "seen_at": seen_at}), encoding="utf-8")

    def next_day(self):
        stamp = self.clone / ".git" / "agent-setup-last-update"
        stamp.write_text("2000-01-01\n", encoding="utf-8")

    def update(self, **env):
        """Run the updater to completion, the way its background run does."""
        result = subprocess.run(
            [sys.executable, str(self.updater), "--foreground"], input="",
            capture_output=True, text=True, cwd=str(self.home), env=self.env(**env), timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout + result.stderr, "")

    def installer_runs(self):
        runs = self.home / "installer-runs"
        if not runs.exists():
            return []
        return [json.loads(line) for line in runs.read_text(encoding="utf-8").splitlines()]

    def assertClean(self, repo):
        self.assertEqual(self.git(repo, "status", "--porcelain"), "")


class SelfUpdate(SelfUpdateTestCase):
    def test_new_snapshot_waits_seven_full_days(self):
        before = self.head(self.clone)
        fix = self.push_fix(eligible=False)
        self.update()
        self.assertEqual(self.head(self.clone), before)
        self.assertEqual(self.installer_runs(), [])
        receipt = self.clone / ".git" / "agent-setup-pending-update.json"
        observed = json.loads(receipt.read_text(encoding="utf-8"))
        self.assertEqual(observed["commit"], fix)
        self.assertLess(abs(time.time() - observed["seen_at"]), 30)
        self.seed_pending(fix, time.time() - 7 * 86400 + 60)
        self.next_day()
        self.update()
        self.assertEqual(self.head(self.clone), before)
        self.seed_pending(fix, time.time() - 7 * 86400 - 1)
        self.next_day()
        self.update()
        self.assertEqual(self.head(self.clone), fix)
        self.assertEqual(len(self.installer_runs()), 1)

    def test_newer_snapshot_cannot_inherit_an_older_snapshot_cooldown(self):
        eligible = self.push_fix()
        newer = self.push_fix("newer.txt", eligible=False)
        self.update()
        self.assertEqual(self.head(self.clone), eligible)
        self.assertNotEqual(self.head(self.clone), newer)
        self.next_day()
        self.update()
        self.assertEqual(self.head(self.clone), eligible)
        self.assertEqual(len(self.installer_runs()), 1)

    def test_rewritten_upstream_starts_a_new_observation(self):
        before = self.head(self.clone)
        old = self.push_fix()
        # Only the disposable test source and bare remote are modified.
        self.git(self.source, "reset", "--hard", before)
        (self.source / "rewrite.txt").write_text("replacement\n", encoding="utf-8")
        self.commit(self.source, "replacement")
        self.git(self.source, "push", "--force", "origin", "main")
        replacement = self.head(self.source)
        self.update()
        self.assertEqual(self.head(self.clone), before)
        self.assertNotEqual(replacement, old)
        self.assertEqual(self.installer_runs(), [])
        pending = json.loads((self.clone / ".git" / "agent-setup-pending-update.json").read_text(encoding="utf-8"))
        self.assertEqual(pending["commit"], replacement)
        self.assertLess(abs(time.time() - pending["seen_at"]), 30)

    def test_future_or_invalid_observation_cannot_skip_wait(self):
        before = self.head(self.clone)
        fix = self.push_fix(eligible=False)
        for invalid in (time.time() + 86400, True):
            with self.subTest(invalid=invalid):
                self.seed_pending(fix, invalid)
                self.next_day()
                self.update()
                self.assertEqual(self.head(self.clone), before)
                self.assertEqual(self.installer_runs(), [])

    def test_a_pushed_fix_reaches_the_clone(self):
        fix = self.push_fix()
        self.update()
        self.assertEqual(self.head(self.clone), fix)
        self.assertEqual((self.clone / "fix.txt").read_text(encoding="utf-8"), "fixed\n")
        self.assertClean(self.clone)

    def test_the_installer_is_applied_again_after_an_update(self):
        self.push_fix()
        self.update()
        self.assertEqual(self.installer_runs(), [{"args": ["--apply"], "python": sys.executable}])

    def test_nothing_new_leaves_the_clone_and_the_installer_alone(self):
        before = self.head(self.clone)
        self.update()
        self.assertEqual(self.head(self.clone), before)
        self.assertEqual(self.installer_runs(), [])
        self.assertClean(self.clone)

    def test_a_second_run_the_same_day_does_nothing(self):
        first = self.push_fix()
        self.update()
        self.push_fix("second.txt")
        self.update()
        self.assertEqual(self.head(self.clone), first)
        self.assertEqual(len(self.installer_runs()), 1)

    def test_it_runs_again_on_a_later_day(self):
        self.update()
        stamp = self.clone / ".git" / "agent-setup-last-update"
        self.assertTrue(stamp.is_file())
        stamp.write_text("2000-01-01\n", encoding="utf-8")
        fix = self.push_fix()
        self.update()
        self.assertEqual(self.head(self.clone), fix)

    def test_a_clone_with_local_changes_is_left_alone(self):
        self.push_fix()
        before = self.head(self.clone)
        edited = self.clone / "hooks" / "session_start.py"
        work_in_progress = edited.read_text(encoding="utf-8") + "# work in progress\n"
        edited.write_text(work_in_progress, encoding="utf-8")
        self.update()
        self.assertEqual(self.head(self.clone), before)
        self.assertEqual(edited.read_text(encoding="utf-8"), work_in_progress)
        self.assertEqual(self.installer_runs(), [])

    def test_a_clone_with_a_new_file_is_left_alone(self):
        self.push_fix()
        before = self.head(self.clone)
        (self.clone / "hooks" / "new_hook.py").write_text("# new\n", encoding="utf-8")
        self.update()
        self.assertEqual(self.head(self.clone), before)

    def test_it_updates_once_the_local_changes_are_gone(self):
        fix = self.push_fix()
        scratch = self.clone / "scratch.txt"
        scratch.write_text("scratch\n", encoding="utf-8")
        self.update()
        scratch.unlink()
        self.update()
        self.assertEqual(self.head(self.clone), fix)

    def test_an_unreachable_remote_is_skipped(self):
        self.push_fix()
        before = self.head(self.clone)
        self.git(self.clone, "remote", "set-url", "origin", str(self.work / "gone.git"))
        self.update()
        self.assertEqual(self.head(self.clone), before)
        self.assertEqual(self.installer_runs(), [])
        self.assertClean(self.clone)

    def test_an_unreachable_remote_is_not_tried_again_the_same_day(self):
        self.push_fix()
        before = self.head(self.clone)
        self.git(self.clone, "remote", "set-url", "origin", str(self.work / "gone.git"))
        self.update()
        self.git(self.clone, "remote", "set-url", "origin", str(self.remote))
        self.update()
        self.assertEqual(self.head(self.clone), before)

    def test_diverged_history_is_left_alone(self):
        self.push_fix()
        (self.clone / "local.txt").write_text("local\n", encoding="utf-8")
        self.commit(self.clone, "local commit")
        before = self.head(self.clone)
        self.update()
        self.assertEqual(self.head(self.clone), before)
        self.assertEqual(self.installer_runs(), [])
        self.assertClean(self.clone)

    def test_a_branch_without_an_upstream_is_left_alone(self):
        self.push_fix()
        self.git(self.clone, "checkout", "-b", "experiment")
        before = self.head(self.clone)
        self.update()
        self.assertEqual(self.head(self.clone), before)
        self.git(self.clone, "checkout", "main")
        self.assertEqual(self.head(self.clone), before)

    def test_it_can_be_turned_off(self):
        self.push_fix()
        before = self.head(self.clone)
        self.update(AGENT_SETUP_NO_UPDATE="1")
        self.assertEqual(self.head(self.clone), before)

    def test_a_copy_outside_a_clone_does_nothing(self):
        folder = self.work / "copied" / "hooks"
        folder.mkdir(parents=True)
        shutil.copy(str(self.updater), str(folder / "self_update.py"))
        shutil.copy(str(self.clone / "install.py"), str(folder.parent / "install.py"))
        self.updater = folder / "self_update.py"
        self.update()
        self.assertEqual(sorted(p.name for p in folder.parent.iterdir()), ["hooks", "install.py"])
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["self_update.py"])
        self.assertEqual(self.installer_runs(), [])


class SelfUpdateAtSessionStart(SelfUpdateTestCase):
    def session_start(self, **env):
        started = time.time()
        result = subprocess.run(
            [sys.executable, str(self.clone / "hooks" / "session_start.py")], input="{}",
            capture_output=True, text=True, cwd=str(self.home), env=self.env(**env), timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout + result.stderr, "")
        return time.time() - started

    def test_a_pushed_fix_reaches_the_clone_in_the_background(self):
        fix = self.push_fix()
        self.session_start()
        deadline = time.time() + 30
        while time.time() < deadline and not self.installer_runs():
            time.sleep(0.1)
        self.assertEqual(self.head(self.clone), fix)
        self.assertEqual(len(self.installer_runs()), 1)

    def test_a_remote_that_does_not_answer_does_not_delay_the_session_start(self):
        self.push_fix()
        before = self.head(self.clone)
        # A remote reached over a connection that never answers.
        silent = self.work / "silent.py"
        silent.write_text("import time\ntime.sleep(8)\n", encoding="utf-8")
        self.git(self.clone, "remote", "set-url", "origin", "ssh://remote.invalid/setup.git")
        connect = '"%s" "%s"' % (sys.executable.replace("\\", "/"), silent.as_posix())
        took = self.session_start(GIT_SSH_COMMAND=connect, AGENT_SETUP_UPDATE_TIMEOUT="2")
        self.assertLess(took, 6)
        time.sleep(4)  # the background run has given up by now
        self.assertEqual(self.head(self.clone), before)
        self.assertEqual(self.installer_runs(), [])


if __name__ == "__main__":
    unittest.main()
