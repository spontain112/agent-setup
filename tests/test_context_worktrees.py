"""Context task: worktrees of the session's repo that look done with.

Real git repositories in a temporary folder (with a space and a non-ASCII
letter in the path); GitHub is replaced by a stub `gh` that prints a fixed
pull request list."""
import json
import os
import shutil

from support import REPO, TempHomeTestCase, git, make_forward, make_stub

CONTEXT_WORKTREES = REPO / "hooks" / "context_worktrees.py"

GH = """import json, sys
from pathlib import Path
args = sys.argv[1:]
assert args[:2] == ["pr", "list"], args
print(Path(__file__).with_name("prs.json").read_text(encoding="utf-8"))
"""


class ContextWorktrees(TempHomeTestCase):
    def setUp(self):
        super().setUp()
        self.stubs = self.work / "stubs"
        make_forward(self.stubs, "git")
        make_stub(self.stubs, "gh", GH)
        root = self.work / "pro jects ü"
        origin = root / "origin"
        git("init", "-q", "-b", "main", origin)
        git("commit", "-q", "--allow-empty", "-m", "one", cwd=origin)
        self.repo = root / "repo"
        git("clone", "-q", origin, self.repo)
        self.trees = root / "trees"
        self.prs = []
        self.herdr_cwd = None

    # ---- fixtures ------------------------------------------------------

    def worktree(self, name, *args):
        path = self.trees / ("tree-" + name)
        if "--detach" in args:
            git("worktree", "add", "-q", "--detach", path, "origin/main", cwd=self.repo)
        else:
            git("worktree", "add", "-q", "-b", name, path, cwd=self.repo)
            git("commit", "-q", "--allow-empty", "-m", "work on " + name, cwd=path)
        return path

    def head(self, path):
        return git("rev-parse", "HEAD", cwd=path).strip()

    def pr(self, number, branch, state, oid):
        self.prs.append({"number": number, "headRefName": branch, "state": state, "headRefOid": oid})

    def env(self, **extra):
        env = super().env(**extra)
        env["PATH"] = str(self.stubs) + getattr(self, "extra_path", "")
        env.update(getattr(self, "extra_env", {}))
        if self.herdr_cwd is not None:
            listing = {"result": {"agents": [{"agent": "codex", "agent_session": {"value": "other"},
                                              "pane_id": "w1:p9", "cwd": str(self.herdr_cwd)}]}}
            make_stub(self.stubs, "herdr", "print(%r)\n" % json.dumps(listing))
            env["HERDR_ENV"] = "1"
        return env

    def context(self, cwd=None, args=(), payload=None, run_in=None):
        (self.stubs / "prs.json").write_text(json.dumps(self.prs), encoding="utf-8")
        if payload is None and not args:
            payload = {"session_id": "me", "cwd": str(cwd or self.repo)}
        result = self.run_python(CONTEXT_WORKTREES, *args, payload=payload, cwd=run_in)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        return result.stdout

    def line(self, text, name):
        lines = [l for l in text.splitlines() if "tree-" + name in l]
        self.assertEqual(len(lines), 1, text)
        return lines[0]

    # ---- pull requests -------------------------------------------------

    def test_a_merged_pr_at_the_worktree_head_is_a_candidate(self):
        done = self.worktree("done")
        self.pr(3, "done", "MERGED", self.head(done))
        text = self.context()
        self.assertIn("branch done, PR #3 merged", self.line(text, "done"))
        self.assertIn("candidate", text.lower())
        self.assertNotIn(str(self.repo) + " ", text)

    def test_commits_after_the_merged_pr_are_not_done_with(self):
        later = self.worktree("later")
        self.pr(3, "later", "MERGED", self.head(later))
        git("commit", "-q", "--allow-empty", "-m", "more", cwd=later)
        self.assertEqual(self.context(), "")

    def test_a_reused_branch_name_is_not_taken_for_the_merged_one(self):
        self.worktree("reused")
        self.pr(5, "reused", "MERGED", "0123456789abcdef0123456789abcdef01234567")
        self.assertEqual(self.context(), "")

    def test_a_closed_pr_is_not_called_merged(self):
        dropped = self.worktree("dropped")
        self.pr(2, "dropped", "CLOSED", self.head(dropped))
        self.assertIn("PR #2 closed without merging", self.line(self.context(), "dropped"))

    def test_the_newest_pr_of_a_branch_decides(self):
        wip = self.worktree("wip")
        self.pr(4, "wip", "OPEN", self.head(wip))
        self.pr(1, "wip", "MERGED", self.head(wip))
        self.assertEqual(self.context(), "")

    def test_a_branch_without_a_pr_is_not_reported(self):
        self.worktree("nopr")
        self.assertEqual(self.context(), "")

    # ---- other kinds ---------------------------------------------------

    def test_a_detached_checkout_already_on_main_is_a_candidate(self):
        self.worktree("onmain", "--detach")
        ahead = self.worktree("ahead", "--detach")
        git("commit", "-q", "--allow-empty", "-m", "two", cwd=ahead)
        text = self.context()
        self.assertIn("detached, already in main", self.line(text, "onmain"))
        self.assertNotIn("tree-ahead", text)

    def test_a_gone_folder_is_reported(self):
        gone = self.worktree("gone")
        shutil.rmtree(str(gone))
        self.assertIn("folder is gone", self.line(self.context(), "gone"))

    def test_a_locked_worktree_is_left_out(self):
        locked = self.worktree("locked")
        self.pr(3, "locked", "MERGED", self.head(locked))
        git("worktree", "lock", locked, cwd=self.repo)
        self.assertEqual(self.context(), "")

    # ---- uncommitted work ----------------------------------------------

    def test_uncommitted_files_are_counted_but_not_node_modules(self):
        done = self.worktree("done")
        self.pr(3, "done", "MERGED", self.head(done))
        (done / "node_modules" / "pkg").mkdir(parents=True)
        (done / "node_modules" / "pkg" / "x.js").write_text("x", encoding="utf-8")
        (done / "notes ü.md").write_text("work", encoding="utf-8")
        self.assertIn("1 uncommitted file", self.line(self.context(), "done"))

    def test_a_failed_status_is_not_read_as_clean(self):
        done = self.worktree("done")
        self.pr(3, "done", "MERGED", self.head(done))
        index = self.repo / ".git" / "worktrees" / "tree-done" / "index"
        index.write_bytes(b"not an index")
        self.assertIn("uncommitted files unknown", self.line(self.context(), "done"))

    # ---- whose worktree ------------------------------------------------

    def test_the_worktree_this_session_works_in_is_left_out(self):
        done = self.worktree("done")
        self.pr(3, "done", "MERGED", self.head(done))
        (done / "sub").mkdir()
        self.assertEqual(self.context(cwd=done / "sub"), "")

    def test_a_worktree_another_herdr_agent_works_in_is_left_out(self):
        done = self.worktree("done")
        self.pr(3, "done", "MERGED", self.head(done))
        self.herdr_cwd = done
        self.assertEqual(self.context(), "")

    def test_found_from_a_subfolder_and_from_another_worktree(self):
        done = self.worktree("done")
        self.pr(3, "done", "MERGED", self.head(done))
        other = self.worktree("other")
        (self.repo / "src").mkdir()
        self.line(self.context(cwd=self.repo / "src"), "done")
        self.line(self.context(cwd=other), "done")

    # ---- when it says nothing ------------------------------------------

    def test_without_gh_the_checks_that_need_no_github_still_run(self):
        done = self.worktree("done")
        self.pr(3, "done", "MERGED", self.head(done))
        self.worktree("onmain", "--detach")
        for leftover in self.stubs.glob("gh*"):
            leftover.unlink()
        text = self.context()
        self.line(text, "onmain")
        self.assertNotIn("tree-done", text)

    def test_silent_when_gh_fails(self):
        self.worktree("done")
        make_stub(self.stubs, "gh", "import sys\nprint('oops')\nsys.exit(1)\n")
        self.assertEqual(self.context(), "")

    def test_silent_outside_a_repo(self):
        self.assertEqual(self.context(cwd=self.work), "")

    def test_silent_on_input_it_cannot_read(self):
        self.worktree("onmain", "--detach")
        self.assertEqual(self.context(payload="{ not json"), "")

    # ---- a sweep on request --------------------------------------------

    def test_all_sweeps_every_repo_in_a_folder(self):
        self.worktree("onmain", "--detach")
        text = self.context(args=("--all", str(self.repo.parent)))
        self.assertIn("repo", text)
        self.line(text, "onmain")

    # ---- review fixes --------------------------------------------------

    def test_the_warning_comes_before_the_candidates(self):
        self.worktree("onmain", "--detach")
        text = self.context()
        self.assertLess(text.index("Candidates only"), text.index("tree-onmain"))

    def test_a_sweep_leaves_out_the_worktree_it_is_run_from(self):
        onmain = self.worktree("onmain", "--detach")
        self.worktree("also", "--detach")
        text = self.context(args=("--all", str(self.repo.parent)), run_in=onmain)
        self.assertNotIn("tree-onmain", text)
        self.line(text, "also")

    def test_an_inherited_git_dir_does_not_pick_the_repo(self):
        self.worktree("onmain", "--detach")
        self.extra_env = {"GIT_DIR": str(self.repo / ".git"), "GIT_WORK_TREE": str(self.repo)}
        self.assertEqual(self.context(cwd=self.work), "")

    def test_a_program_in_the_current_folder_is_never_run(self):
        self.worktree("done")
        planted = self.repo / "planted-ran"
        make_stub(self.repo, "gh", "open(%r, 'w').close()\n" % str(planted))
        for leftover in self.stubs.glob("gh*"):
            leftover.unlink()
        self.extra_path = os.pathsep + "."
        self.context(run_in=self.repo)
        self.assertFalse(planted.exists())
