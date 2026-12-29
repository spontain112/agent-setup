"""The commands the installer writes into an agent's configuration: they
stay harmless when the clone is gone, and the installer recognises only its
own entries as its own."""
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

from support import REPO
from test_installer import GUARD_MATCHER, InstallerTestCase

NOT_IN_A_CLONE = shutil.ignore_patterns(".git", ".github", "__pycache__", "tests", "docs")


class CloneCopyTestCase(InstallerTestCase):
    """Installs from a copy of the repo in a folder with a space in its
    name, with Claude Code and Codex installed."""

    def setUp(self):
        super().setUp()
        self.clone = self.work / "a clone"
        shutil.copytree(str(REPO), str(self.clone), ignore=NOT_IN_A_CLONE)
        self.install = self.clone / "install.py"
        self.claude.mkdir()
        self.codex = self.home / ".codex"
        self.codex.mkdir()
        (self.codex / "config.toml").write_text("[features]\nhooks = true\n", encoding="utf-8")
        self.codex_hooks = self.codex / "hooks.json"

    def written_commands(self):
        """Every command the installer wrote, by where it was written."""
        found = {}
        settings = self.read_settings()
        codex = json.loads(self.codex_hooks.read_text(encoding="utf-8"))
        for agent, data in (("Claude Code", settings), ("Codex", codex)):
            for event, groups in data["hooks"].items():
                for group in groups:
                    for hook in group["hooks"]:
                        key = "%s %s" % (agent, event)
                        if "command_guard.py" in hook["command"]:
                            key += " command-guard"
                        found[key] = hook["command"]
        found["status line"] = settings["statusLine"]["command"]
        return found

    def run_command(self, command, payload):
        return subprocess.run(
            command, shell=True, input=json.dumps(payload), capture_output=True,
            text=True, env=self.env(), cwd=str(self.home), timeout=60,
        )

    def blocking_payload(self):
        target = self.home / ".claude" / "skills" / "fresh" / "SKILL.md"
        return {"cwd": str(self.home), "tool_name": "Write", "tool_input": {"file_path": str(target)}}

    def plain(self, *parts):
        """The command form the installer wrote before: interpreter and path."""
        return '"%s" "%s"' % (Path(sys.executable).as_posix(), self.clone.joinpath(*parts).as_posix())


class WrittenCommands(CloneCopyTestCase):
    def test_command_guard_asks_in_claude_and_denies_in_codex(self):
        self.run_install("--apply")
        commands = self.written_commands()
        for agent, decision, extra in (("Claude Code", "ask", {}), ("Codex", "deny", {"turn_id": "test"})):
            with self.subTest(agent=agent):
                command = commands[agent + " PreToolUse command-guard"]
                for risky in ("rm -rf build", "git push origin main", "gh pr merge 123"):
                    payload = {"cwd": str(self.home), "tool_name": "Bash", "tool_input": {"command": risky}, **extra}
                    result = self.run_command(command, payload)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"], decision)
                payload = {"cwd": str(self.home), "tool_name": "Bash", "tool_input": {"command": "git status"}, **extra}
                result = self.run_command(command, payload)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))

    def test_guard_still_blocks_with_its_explanation_from_a_path_with_a_space(self):
        self.run_install("--apply")
        commands = self.written_commands()
        for where in ("Claude Code PreToolUse", "Codex PreToolUse"):
            with self.subTest(where=where):
                result = self.run_command(commands[where], self.blocking_payload())
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("Blocked", result.stderr)
                self.assertEqual(result.stdout, "")

    def test_every_command_is_silent_and_allows_when_the_clone_is_gone(self):
        self.run_install("--apply")
        commands = self.written_commands()
        self.assertEqual(len(commands), 7, commands)
        shutil.rmtree(str(self.clone))
        for where, command in commands.items():
            with self.subTest(where=where):
                result = self.run_command(command, self.blocking_payload())
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout + result.stderr, "")


class Recognition(CloneCopyTestCase):
    def test_another_tools_hook_with_the_same_file_name_is_left_alone(self):
        theirs = "python3 /opt/othertool/hooks/session_start.py"
        group = {"matcher": "startup", "hooks": [{"type": "command", "command": theirs}]}
        self.write_settings({"hooks": {"SessionStart": [group]}})
        self.codex_hooks.write_text(json.dumps({"hooks": {"SessionStart": [group]}}), encoding="utf-8")
        self.run_install("--apply")
        codex = json.loads(self.codex_hooks.read_text(encoding="utf-8"))
        for agent, data in (("Claude Code", self.read_settings()), ("Codex", codex)):
            with self.subTest(agent=agent):
                groups = data["hooks"]["SessionStart"]
                self.assertEqual(groups[0], group)
                self.assertEqual(len(groups), 2)

    def test_earlier_plain_command_for_this_clone_is_upgraded_in_place(self):
        plain = self.plain("hooks", "skills_guard.py")
        hooks = {"PreToolUse": [
            {"matcher": GUARD_MATCHER, "hooks": [{"type": "command", "command": plain, "timeout": 10}]},
        ]}
        self.write_settings({"hooks": hooks})
        self.codex_hooks.write_text(json.dumps({"hooks": hooks}), encoding="utf-8")
        self.run_install("--apply")
        (command,) = self.guard_commands()
        self.assertNotEqual(command, plain)
        self.assertEqual(self.run_command(command, self.blocking_payload()).returncode, 2)
        codex = json.loads(self.codex_hooks.read_text(encoding="utf-8"))
        (command,) = self.guard_commands(codex)
        self.assertNotEqual(command, plain)

    def test_earlier_plain_status_line_for_this_clone_is_upgraded_and_keeps_its_options(self):
        plain = self.plain("statusline", "status_line.py")
        self.write_settings({"statusLine": {"type": "command", "padding": 2, "command": plain}})
        result = self.run_install("--apply")
        entry = self.read_settings()["statusLine"]
        self.assertNotEqual(entry["command"], plain)
        self.assertEqual(entry["padding"], 2)
        self.assertNotIn("replaces the previous status line", result.stdout)

    def test_another_tools_status_line_with_the_same_file_name_is_reported_as_replaced(self):
        theirs = "python3 /opt/othertool/statusline/status_line.py"
        self.write_settings({"statusLine": {"type": "command", "padding": 2, "command": theirs}})
        result = self.run_install("--apply")
        self.assertIn("replaces the previous status line", result.stdout)
        self.assertNotIn("padding", self.read_settings()["statusLine"])

    def test_second_apply_is_a_no_op(self):
        self.run_install("--apply")
        before = self.snapshot()
        self.assertIn("Nothing to change", self.run_install("--apply").stdout)
        self.assertEqual(self.snapshot(), before)


if __name__ == "__main__":
    unittest.main()
