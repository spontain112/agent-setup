"""Command guard: prints an "ask" decision for a command that deletes files
recursively, pushes or merges a pull request, and nothing for any other."""
import json
import unittest

from support import REPO, TempHomeTestCase, git

GUARD = REPO / "hooks" / "command_guard.py"

DELETES = "deletes files recursively"
PUSHES = "pushes to a remote"
MERGES = "merges a pull request"

SHELL = {
    DELETES: [
        "rm -rf build",
        "rm -r build",
        "rm -R build",
        "rm -fr build",
        "rm -f -r build",
        "rm build -rf",
        "rm --recursive --force build",
        "rm --rec build",
        "/bin/rm -rf build",
        "\\rm -rf build",
        "'rm' \"-rf\" build",
        "rm \\\n  -rf build",
        "rm **/*.log",
        "cd x && rm -rf build",
        "cd x; rm -rf build",
        "true | rm -rf build",
        "sleep 1 & rm -rf build",
        "ls\nrm -rf build",
        "(cd x && rm -rf build)",
        "{ rm -rf build; }",
        "if true; then rm -rf build; fi",
        "for d in a b; do rm -rf $d; done",
        "clean() { rm -rf build; }; clean",
        "case $x in a) rm -rf build;; esac",
        "echo $(rm -rf build)",
        'echo "`rm -rf build`"',
        'echo "done: $(cd x && rm -rf build)"',
        ">log rm -rf build",
        "rm 2>/dev/null -rf build",
        "FOO=1 rm -rf build",
        "sudo rm -rf build",
        "sudo -u root rm -rf build",
        "env -i FOO=1 rm -rf build",
        "command rm -rf build",
        "timeout 10 nice -n 5 rm -rf build",
        "bash -c 'rm -rf build'",
        "bash -o pipefail -lc 'cd x && rm -rf build'",
        "sudo sh -c \"rm -rf build\"",
        "eval 'rm -rf build'",
        "trap 'rm -rf \"$tmp\"' EXIT",
        "bash <<'EOF'\nrm -rf build\nEOF",
        "bash <<< 'rm -rf build'",
        "echo 'rm -rf build' | sh",
        "cat <<EOF | sh\nrm -rf build\nEOF",
        "ssh host rm -rf build",
        "ssh host 'cd x && rm -rf build'",
        "docker run --rm image rm -rf /data",
        "tmux send-keys -t 1 'rm -rf build' Enter",
        "find . -name '*.pyc' -delete",
        "find . -type f -exec rm {} +",
        "find . -type d -exec sh -c 'rm -rf \"$1\"' _ {} \\;",
        "find . -name '*.pyc' | xargs rm",
        "find . -print0 | sudo xargs -0 rm -f",
        "fd -e pyc -x rm",
        "git clean -fdx",
        "git -C x clean -fd",
        "git rm -r src",
        "git worktree remove --force ../x",
        "npx rimraf build",
        "rsync -a --delete a/ b/",
        "python3 -c 'import shutil; shutil.rmtree(\"build\")'",
        "python3 - <<'EOF'\nimport shutil\nshutil.rmtree('build')\nEOF",
        "node -e 'fs.rmSync(\"build\", { recursive: true })'",
        "cmd /c rd /s /q build",
        "Remove-Item -Recurse -Force build",
        "pwsh -NoProfile -Command \"Remove-Item build -Recurse\"",
    ],
    PUSHES: [
        "git push",
        "git push origin main",
        "git push --force-with-lease",
        "git  push",
        "git -C x push",
        "git -c user.name=x --no-pager push origin HEAD",
        "git --git-dir=x/.git push",
        "/usr/bin/git push",
        "git add . && git commit -m 'a; b' && git push -u origin x",
        "git commit -m \"$(cat <<'EOF'\nit's (done)\nEOF\n)\" && git push",
        "GIT_SSH_COMMAND='ssh -i k' git push",
        "bash -c 'git push'",
        "git subtree push --prefix x origin y",
        "git submodule foreach 'git push'",
        "gh repo create x --source=. --push",
        "python3 -c 'import subprocess; subprocess.run([\"git\", \"push\"])'",
    ],
    MERGES: [
        "gh pr merge 5",
        "gh pr merge --squash --auto",
        "gh pr -R o/r merge 5",
        "gh --repo o/r pr merge 5",
        "GH_TOKEN=x gh pr merge 5",
        "gh api -X PUT repos/o/r/pulls/5/merge",
        "gh api repos/o/r/pulls/5/merge --method=put",
        "gh api graphql -f query='mutation { mergePullRequest(input: {}) { clientMutationId } }'",
        "curl -XPUT https://api.github.com/repos/o/r/pulls/5/merge",
    ],
}

QUIET_SHELL = [
    "",
    "ls -R",
    "rm file.txt",
    "rm -f file.txt",
    "rm -- -r",
    "rmdir empty",
    "grep -r rm .",
    "echo rm -rf build",
    "echo 'git push' > notes.txt",
    "# rm -rf build",
    "ls # then git push",
    "git status",
    "git stash push",
    "git push --dry-run",
    "git log --grep push",
    "git commit -m 'git push and rm -rf build'",
    "git commit -m \"$(cat <<'EOF'\ngit push\nrm -rf build\nEOF\n)\"",
    "cat > deploy.sh <<'EOF'\ngit push\nEOF",
    "gh pr create --title x --body 'gh pr merge comes later'",
    "gh pr view 5",
    "gh pr list --search merge",
    "gh api repos/o/r/pulls/5/merge",
    "git merge main",
    "git clean -nd",
    "git rm -r --cached src",
    "git worktree remove ../x",
    "find . -name '*.pyc'",
    "find . -exec grep -r x {} +",
    "find . | xargs grep rm",
    "docker run --rm image ls",
    "rsync -an --delete a/ b/",
    "echo $((1 << 2)); ls",
    "echo 'unfinished",
    "bash -c",
    "python3 -c 'print(1)'",
]

PYTHON = {
    DELETES: [
        "sh('rm -rf build')",
        "sh(f'rm -rf {folder}')",
        "command = 'rm -rf build'",
        "import os\nos.system(\"cd x && rm -rf build\")",
        "subprocess.run(['rm', '-rf', str(folder)], check=True)",
        "subprocess.run(['bash', '-c', 'rm -rf build'])",
        "sh('''\ncd x\nrm -rf build\n''')",
        "import shutil\nshutil.rmtree(folder)",
        "from shutil import rmtree\nrmtree(folder)",
        "for f in Path('.').rglob('*.pyc'):\n    f.unlink()",
        "!rm -rf build",
        "%%bash\nrm -rf build",
    ],
    PUSHES: [
        "sh('git push')",
        "run(['git', '-C', repo, 'push', *extra])",
        "run([\n    'git',  # it's git\n    'push',\n])",
        "await tool.bash({'command': 'git push', 'i': 'Pushing'})",
        "out = !git push",
    ],
    MERGES: [
        "sh('gh pr merge 5 --squash')",
        "subprocess.check_call(('gh', 'pr', 'merge', '5'))",
        "requests.put(f'https://api.github.com/repos/{repo}/pulls/5/merge')",
    ],
}

QUIET_PYTHON = [
    "print(1)",
    "# sh('git push')",
    "text = 'first commit, then git push'",
    "from shutil import rmtree",
    "sh('git status')",
    "Path('x').unlink()",
    "x = {'rm': 1, 'git': ['status']}",
    "os.makedirs(p, exist_ok=True); os.remove(p)",
    "'unfinished",
]

JAVASCRIPT = {
    DELETES: [
        "await sh`rm -rf ${folder}`",
        "await Bun.$`cd x && rm -rf build`",
        "execSync('rm -rf build')",
        "fs.rmSync(path.join(a, 'b'), {\n  recursive: true,\n  force: true,\n})",
        "await fs.promises.rm(folder, { recursive: true })",
        "await rimraf(folder)",
    ],
    PUSHES: [
        "spawnSync('git', ['push', 'origin', branch])",
        "Bun.spawn([\"git\", \"push\"])",
        "await tool.bash({ command: `git push` })",
    ],
    MERGES: [
        "await $`gh pr merge ${number}`",
        "fetch(`https://api.github.com/repos/${repo}/pulls/5/merge`, { method: 'PUT' })",
    ],
}

QUIET_JAVASCRIPT = [
    "console.log(1)",
    "// git push\nls()",
    "/* sh('rm -rf x') */ 1",
    "fs.mkdirSync(d, { recursive: true }); fs.unlinkSync(f)",
    "fs.rmSync(file)",
    "x.replace(/\"/g, '')",
]


class CommandGuardTestCase(TempHomeTestCase):
    def ask(self, tool_input, cwd=None):
        """The findings the guard wants a yes for; [] when it is silent."""
        result = self.run_python(GUARD, payload={"cwd": str(cwd or self.work), "tool_input": tool_input})
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        if not result.stdout:
            return []
        answer = json.loads(result.stdout)["hookSpecificOutput"]
        self.assertEqual((answer["hookEventName"], answer["permissionDecision"]), ("PreToolUse", "ask"))
        return answer["permissionDecisionReason"].split("\n")

    def check(self, asked, quiet, tool_input):
        for what, texts in asked.items():
            for text in texts:
                with self.subTest(text):
                    findings = self.ask(tool_input(text))
                    self.assertEqual({line.split(": ")[0] for line in findings}, {what})
        for text in quiet:
            with self.subTest(text):
                self.assertEqual(self.ask(tool_input(text)), [])


class Spellings(CommandGuardTestCase):
    def test_shell(self):
        self.check(SHELL, QUIET_SHELL, lambda text: {"command": text})

    def test_python(self):
        self.check(PYTHON, QUIET_PYTHON, lambda text: {"code": text, "language": "py"})

    def test_javascript(self):
        self.check(JAVASCRIPT, QUIET_JAVASCRIPT, lambda text: {"code": text, "language": "js"})


class Answer(CommandGuardTestCase):
    def test_every_finding_is_named_once(self):
        self.assertEqual(
            self.ask({"command": "cd x && rm -rf 'a b'; git push; git push && gh pr merge 5"}),
            [DELETES + ": rm -rf a b", PUSHES + ": git push", MERGES + ": gh pr merge 5"],
        )

    def test_a_long_command_is_cut(self):
        (line,) = self.ask({"command": "rm -rf " + "x" * 5000})
        self.assertLess(len(line), 300)

    def test_git_aliases_are_looked_up(self):
        git("init", "-q", cwd=self.work)
        git("config", "alias.up", "push origin", cwd=self.work)
        git("config", "alias.wipe", "!cd x && rm -rf build", cwd=self.work)
        git("config", "alias.loop", "!git loop", cwd=self.work)
        self.assertEqual(self.ask({"command": "git up main"}), [PUSHES + ": git push origin main"])
        elsewhere = "git -C '%s' up" % self.work.as_posix()
        self.assertEqual(self.ask({"command": elsewhere}, cwd=self.home), [PUSHES + ": git push origin"])
        self.assertEqual(self.ask({"command": "git wipe"}), [DELETES + ": rm -rf build"])
        self.assertEqual(self.ask({"command": "git loop"}), [])


class Unreadable(CommandGuardTestCase):
    def test_input_it_cannot_use_is_let_through(self):
        for payload in ("", "not json", "[]", {}, {"tool_input": None}, {"tool_input": {"command": 1}},
                        {"tool_input": {"command": "*** Begin Patch\n*** Add File: x\n+x\nrm -rf x\n*** End Patch"}},
                        {"tool_input": {"command": "git nope"}, "cwd": str(self.work / "gone")}):
            with self.subTest(payload):
                result = self.run_python(GUARD, payload=payload)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))


if __name__ == "__main__":
    unittest.main()
