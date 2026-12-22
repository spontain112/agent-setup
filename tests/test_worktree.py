"""The worktree command: where a new git worktree goes, and creating it
there, with Herdr or with git."""
import json
import os
from pathlib import Path

from support import REPO, TempHomeTestCase, git, make_forward, make_stub

WORKTREE = REPO / "hooks" / "worktree.py"

HERDR = """import json, sys
from pathlib import Path
Path(__file__).with_name("herdr-calls.json").write_text(json.dumps(sys.argv[1:]), encoding="utf-8")
"""


class Worktree(TempHomeTestCase):
    def setUp(self):
        super().setUp()
        self.stubs = self.work / "stubs"
        make_forward(self.stubs, "git")
        self.repo = self.work / "my repo ü"
        git("init", "-q", "-b", "main", self.repo)
        git("commit", "-q", "--allow-empty", "-m", "one", cwd=self.repo)
        self.default_root = self.home / ".herdr" / "worktrees"
        self.inside_herdr = False

    def env(self, **extra):
        env = super().env(**extra)
        env["PATH"] = str(self.stubs)
        env.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com",
                   GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")
        if self.inside_herdr:
            make_stub(self.stubs, "herdr", HERDR)
            env["HERDR_ENV"] = "1"
        return env

    def configure(self, **settings):
        path = self.home / ".config" / "agent-setup" / "settings.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(settings), encoding="utf-8")

    def worktree(self, *args, cwd=None, ok=True):
        result = self.run_python(WORKTREE, *args, cwd=cwd or self.repo)
        if ok:
            self.assertEqual(result.returncode, 0, result.stderr)
            return Path(result.stdout.strip())
        self.assertNotEqual(result.returncode, 0)
        return result

    def list_rows(self, *args, cwd=None):
        result = self.run_python(WORKTREE, "list", *args, cwd=cwd or self.repo)
        self.assertEqual(result.returncode, 0, result.stderr)
        return [tuple(line.split("\t")) for line in result.stdout.splitlines()[1:]]

    def test_list_from_a_linked_checkout_shows_the_whole_repo(self):
        linked = self.work / "elsewhere ü"
        detached = self.work / "detached"
        git("worktree", "add", "-q", "-b", "fix/widget", linked, cwd=self.repo)
        git("commit", "-q", "--allow-empty", "-m", "Adjust widget", cwd=linked)
        git("worktree", "add", "-q", "--detach", detached, cwd=self.repo)
        (self.repo / "untracked").touch()
        (linked / "staged").touch()
        git("add", "staged", cwd=linked)

        self.assertEqual(set(self.list_rows(cwd=linked)), {
            (self.repo.name, "main", "dirty", "one", str(self.repo)),
            (self.repo.name, "fix/widget", "dirty", "Adjust widget", str(linked)),
            (self.repo.name, "detached", "clean", "one", str(detached)),
        })

    def test_list_under_deduplicates_and_finds_worktrees_outside_the_folder(self):
        group = self.work / "projects"
        group.mkdir()
        repos = [group / name for name in ("alpha", "beta")]
        for repo in repos:
            git("init", "-q", "-b", "main", repo)
            git("commit", "-q", "--allow-empty", "-m", repo.name, cwd=repo)
        linked = group / "alpha-linked"
        outside = self.work / "outside"
        git("worktree", "add", "-q", "-b", "linked", linked, cwd=repos[0])
        git("worktree", "add", "-q", "-b", "outside", outside, cwd=repos[0])
        (group / "not-a-repo").mkdir()

        self.inside_herdr = True
        rows = self.list_rows("--under", group, cwd=self.work)
        self.assertCountEqual(rows, [
            ("alpha", "main", "clean", "alpha", str(repos[0])),
            ("alpha", "linked", "clean", "alpha", str(linked)),
            ("alpha", "outside", "clean", "alpha", str(outside)),
            ("beta", "main", "clean", "beta", str(repos[1])),
        ])

    def test_list_keeps_a_missing_checkout_and_its_last_commit(self):
        missing = self.work / "missing"
        git("worktree", "add", "-q", "--no-checkout", "-b", "later", missing, cwd=self.repo)
        missing.rename(self.work / "moved")

        self.assertIn((self.repo.name, "later", "missing", "one", str(missing)), self.list_rows())

    def test_list_reports_an_unborn_branch(self):
        empty = self.work / "empty"
        git("init", "-q", "-b", "new", empty)
        self.assertEqual(self.list_rows(cwd=empty), [("empty", "new", "clean", "-", str(empty))])

    def test_list_under_refuses_a_missing_folder(self):
        missing = self.work / "no-such-folder"
        result = self.worktree("list", "--under", missing, ok=False)
        self.assertIn("not a directory", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_the_default_place_is_herdrs_folder(self):
        self.assertEqual(self.worktree("path", "fix"), self.default_root / "my-repo-ü" / "fix")

    def test_a_branch_with_slashes_makes_one_folder(self):
        self.assertEqual(self.worktree("path", "feat/new thing"), self.default_root / "my-repo-ü" / "feat-new-thing")

    def test_outside_herdr_the_root_can_be_configured(self):
        root = self.work / "trees"
        self.configure(worktree_root=str(root))
        self.assertEqual(self.worktree("path", "fix"), root / "my-repo-ü" / "fix")

    def test_inside_herdr_it_is_always_herdrs_folder(self):
        self.configure(worktree_root=str(self.work / "trees"))
        self.inside_herdr = True
        self.assertEqual(self.worktree("path", "fix"), self.default_root / "my-repo-ü" / "fix")

    def test_a_taken_name_gets_a_number(self):
        (self.default_root / "my-repo-ü" / "fix").mkdir(parents=True)
        self.assertEqual(self.worktree("path", "fix"), self.default_root / "my-repo-ü" / "fix-2")

    def test_the_repo_is_named_after_its_main_checkout(self):
        other = self.work / "elsewhere"
        git("worktree", "add", "-q", "-b", "other", other, cwd=self.repo)
        (other / "sub").mkdir()
        self.assertEqual(self.worktree("path", "fix", cwd=other / "sub").parent.name, "my-repo-ü")

    def test_create_with_git_makes_the_branch_there(self):
        path = self.worktree("create", "feat/x")
        self.assertEqual(path, self.default_root / "my-repo-ü" / "feat-x")
        self.assertEqual(git("branch", "--show-current", cwd=path).strip(), "feat/x")

    def test_create_checks_out_an_existing_branch(self):
        git("branch", "old", cwd=self.repo)
        path = self.worktree("create", "old")
        self.assertEqual(git("branch", "--show-current", cwd=path).strip(), "old")

    def test_create_from_a_base(self):
        git("commit", "-q", "--allow-empty", "-m", "two", cwd=self.repo)
        path = self.worktree("create", "fix", "--base", "HEAD~1")
        self.assertEqual(git("rev-parse", "HEAD", cwd=path), git("rev-parse", "HEAD~1", cwd=self.repo))

    def test_create_in_herdr_asks_herdr(self):
        self.inside_herdr = True
        path = self.worktree("create", "fix", "--base", "main")
        calls = json.loads((self.stubs / "herdr-calls.json").read_text(encoding="utf-8"))
        expected = self.default_root / "my-repo-ü" / "fix"
        self.assertEqual(path, expected)
        self.assertEqual(calls[:2], ["worktree", "create"])
        self.assertEqual(calls[calls.index("--branch") + 1], "fix")
        self.assertEqual(Path(calls[calls.index("--path") + 1]), expected)
        self.assertEqual(Path(calls[calls.index("--cwd") + 1]), self.repo)
        self.assertEqual(calls[calls.index("--base") + 1], git("rev-parse", "main", cwd=self.repo).strip())
        self.assertIn("--no-focus", calls)

    def test_outside_a_repo_it_says_so(self):
        result = self.worktree("path", "fix", cwd=self.work, ok=False)
        self.assertIn("git repo", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_a_new_branch_starts_where_the_caller_is(self):
        other = self.work / "elsewhere"
        git("worktree", "add", "-q", "-b", "other", other, cwd=self.repo)
        git("commit", "-q", "--allow-empty", "-m", "two", cwd=other)
        git("commit", "-q", "--allow-empty", "-m", "three", cwd=other)
        path = self.worktree("create", "fix", cwd=other)
        self.assertEqual(git("rev-parse", "HEAD", cwd=path), git("rev-parse", "HEAD", cwd=other))
        path = self.worktree("create", "fix2", "--base", "HEAD~1", cwd=other)
        self.assertEqual(git("rev-parse", "HEAD", cwd=path), git("rev-parse", "HEAD~1", cwd=other))

    def test_in_herdr_the_base_is_the_callers_commit(self):
        other = self.work / "elsewhere"
        git("worktree", "add", "-q", "-b", "other", other, cwd=self.repo)
        git("commit", "-q", "--allow-empty", "-m", "two", cwd=other)
        self.inside_herdr = True
        self.worktree("create", "fix", cwd=other)
        calls = json.loads((self.stubs / "herdr-calls.json").read_text(encoding="utf-8"))
        self.assertEqual(calls[calls.index("--base") + 1], git("rev-parse", "HEAD", cwd=other).strip())

    def test_names_windows_reserves_are_changed(self):
        for branch in ("aux", "CON", "nul.txt", "com1"):
            name = self.worktree("path", branch).name
            self.assertNotEqual(name.split(".")[0].upper(), branch.split(".")[0].upper())


class Pointer(TempHomeTestCase):
    def test_the_global_instructions_point_at_the_command(self):
        text = (REPO / "instructions.md").read_text(encoding="utf-8")
        self.assertIn("hooks/worktree.py create <branch>", text)
        self.assertTrue(WORKTREE.is_file())
