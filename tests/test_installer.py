"""Installer: reports by default, applies with --apply, against a temporary
home folder."""
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

from support import REPO, TempHomeTestCase

INSTALL = REPO / "install.py"
GUARD_MATCHER = "Write|Edit|NotebookEdit"


class InstallerTestCase(TempHomeTestCase):
    install = INSTALL

    def setUp(self):
        super().setUp()
        self.claude = self.home / ".claude"
        self.settings = self.claude / "settings.json"

    def run_install(self, *args):
        result = self.run_python(self.install, *args)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def write_settings(self, settings):
        self.claude.mkdir(exist_ok=True)
        self.settings.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")

    def read_settings(self):
        return json.loads(self.settings.read_text(encoding="utf-8"))

    def guard_commands(self, settings=None):
        """Commands of every PreToolUse hook that runs a skills guard."""
        settings = self.read_settings() if settings is None else settings
        return [
            hook["command"]
            for group in settings.get("hooks", {}).get("PreToolUse", [])
            for hook in group.get("hooks", [])
            if "skills_guard" in hook["command"] or "skills-guard" in hook["command"]
        ]

    def snapshot(self):
        """Every file under the home folder with its content."""
        return {
            str(p.relative_to(self.home)): p.read_bytes()
            for p in sorted(self.home.rglob("*"))
            if p.is_file()
        }

    def backups(self):
        return sorted(self.claude.glob("settings.json.bak.*"))

    def existing_settings(self):
        """Settings as found on a target that ran the earlier bash setup."""
        local_bin = self.home / ".local" / "bin"
        return {
            "hooks": {
                "SessionStart": [
                    {
                        "matcher": "^(startup|resume)$",
                        "hooks": [{"type": "command", "command": "bash herdr-agent-state.sh session", "timeout": 10}],
                    }
                ],
                "PreToolUse": [
                    {
                        "matcher": GUARD_MATCHER,
                        "hooks": [{"type": "command", "command": str(local_bin / "skills-guard"), "timeout": 10}],
                    },
                    {
                        "matcher": "Bash",
                        "hooks": [{"type": "command", "command": "my-bash-check", "timeout": 5}],
                    },
                ],
                "PostToolUse": [
                    {
                        "matcher": "Write|Edit",
                        "hooks": [{"type": "command", "command": str(local_bin / "okf-validate"), "timeout": 30}],
                    }
                ],
            },
            "statusLine": {"type": "command", "command": "printf hello"},
            "enabledPlugins": {"some-plugin@some-marketplace": True},
            "theme": "dark",
        }


class DryRun(InstallerTestCase):
    def test_dry_run_is_the_default_and_changes_nothing(self):
        self.write_settings(self.existing_settings())
        before = self.snapshot()
        result = self.run_install()
        self.assertEqual(self.snapshot(), before)
        self.assertIn("--apply", result.stdout)
        self.assertIn(str(self.settings), result.stdout)

    def test_dry_run_on_a_home_without_settings_creates_nothing(self):
        self.claude.mkdir()
        self.run_install()
        self.assertEqual(self.snapshot(), {})


class Apply(InstallerTestCase):
    def test_apply_on_a_home_without_settings_wires_the_guard(self):
        self.claude.mkdir()
        self.run_install("--apply")
        groups = self.read_settings()["hooks"]["PreToolUse"]
        self.assertEqual(len(groups), 2)
        groups = [g for g in groups if g.get("matcher") == GUARD_MATCHER]
        self.assertEqual(groups[0]["matcher"], GUARD_MATCHER)
        self.assertEqual(len(groups[0]["hooks"]), 1)
        self.assertEqual(groups[0]["hooks"][0]["type"], "command")
        self.assertEqual(self.backups(), [])

    def test_written_command_runs_the_guard_from_the_clone(self):
        self.claude.mkdir()
        self.run_install("--apply")
        (command,) = self.guard_commands()
        target = self.home / ".claude" / "skills" / "fresh" / "SKILL.md"
        payload = {"cwd": str(self.home), "tool_input": {"file_path": str(target)}}
        result = subprocess.run(
            command, shell=True, input=json.dumps(payload), capture_output=True,
            text=True, env=self.env(), cwd=str(self.home), timeout=60,
        )
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("Blocked", result.stderr)

    def test_written_command_records_the_interpreter_that_ran_the_installer(self):
        self.claude.mkdir()
        self.run_install("--apply")
        (command,) = self.guard_commands()
        self.assertIn(Path(sys.executable).as_posix(), command.replace("\\", "/"))

    def test_unrelated_settings_are_preserved(self):
        original = self.existing_settings()
        self.write_settings(original)
        self.run_install("--apply")
        after = self.read_settings()
        for key in ("enabledPlugins", "theme"):
            self.assertEqual(after[key], original[key])
        self.assertEqual(after["hooks"]["SessionStart"][0], original["hooks"]["SessionStart"][0])
        self.assertIn(original["hooks"]["PreToolUse"][1], after["hooks"]["PreToolUse"])
        self.assertEqual(list(after), list(original))

    def test_legacy_guard_is_replaced_not_duplicated(self):
        self.write_settings(self.existing_settings())
        self.run_install("--apply")
        (command,) = self.guard_commands()
        self.assertIn("skills_guard.py", command)
        self.assertNotIn("skills-guard", command)
        self.assertEqual(len(self.read_settings()["hooks"]["PreToolUse"]), 3)

    def test_edited_file_is_backed_up(self):
        self.write_settings(self.existing_settings())
        original = self.settings.read_bytes()
        self.run_install("--apply")
        (backup,) = self.backups()
        self.assertEqual(backup.read_bytes(), original)

    def test_second_apply_is_a_no_op(self):
        self.write_settings(self.existing_settings())
        self.run_install("--apply")
        before = self.snapshot()
        result = self.run_install("--apply")
        self.assertEqual(self.snapshot(), before)
        self.assertIn("Nothing to change", result.stdout)

    def test_entry_from_another_interpreter_and_clone_is_replaced(self):
        self.write_settings(
            {"hooks": {"PreToolUse": [{
                "matcher": GUARD_MATCHER,
                "hooks": [
                    {"type": "command", "command": "keep-me"},
                    {"type": "command", "timeout": 10,
                     "command": '"/old/bin/python3" "/old/clone/agent-setup/hooks/skills_guard.py"'},
                ],
            }]}}
        )
        self.run_install("--apply")
        (command,) = self.guard_commands()
        self.assertNotIn("/old/", command)
        commands = [
            hook["command"]
            for group in self.read_settings()["hooks"]["PreToolUse"]
            for hook in group["hooks"]
        ]
        self.assertIn("keep-me", commands)
        self.assertEqual(len(commands), 3)

    def test_moved_clone_rewires_to_the_new_location(self):
        self.claude.mkdir()
        self.run_install("--apply")
        moved = self.work / "moved-clone"
        moved.mkdir()
        shutil.copy(str(INSTALL), str(moved / "install.py"))
        shutil.copytree(str(REPO / "installer"), str(moved / "installer"))
        shutil.copytree(str(REPO / "hooks"), str(moved / "hooks"))
        self.install = moved / "install.py"
        self.run_install("--apply")
        (command,) = self.guard_commands()
        self.assertIn("moved-clone", command)


class StatusLine(InstallerTestCase):
    def status_line(self):
        return self.read_settings()["statusLine"]

    def test_apply_sets_the_status_line_to_the_program_in_the_clone(self):
        self.claude.mkdir()
        self.run_install("--apply")
        entry = self.status_line()
        self.assertEqual(entry["type"], "command")
        self.assertIn(Path(sys.executable).as_posix(), entry["command"].replace("\\", "/"))
        self.assertIn("statusline/status_line.py", entry["command"].replace("\\", "/"))

    def test_written_command_prints_the_status_line(self):
        self.claude.mkdir()
        self.run_install("--apply")
        result = subprocess.run(
            self.status_line()["command"], shell=True, input=json.dumps({"cwd": str(self.home)}).encode("utf-8"),
            capture_output=True, env=self.env(), cwd=str(self.home), timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.decode("utf-8").endswith(":\x1b[34m~\x1b[0m"), result.stdout)

    def test_previous_status_line_is_replaced_reported_and_kept_in_the_backup(self):
        self.write_settings(self.existing_settings())
        result = self.run_install("--apply")
        self.assertNotIn("printf hello", json.dumps(self.status_line()))
        self.assertIn("replaces the previous status line", result.stdout)
        (backup,) = self.backups()
        self.assertIn(str(backup), result.stdout)
        previous = json.loads(backup.read_text(encoding="utf-8"))["statusLine"]
        self.assertEqual(previous, {"type": "command", "command": "printf hello"})

    def test_dry_run_reports_the_replacement_without_making_it(self):
        self.write_settings(self.existing_settings())
        result = self.run_install()
        self.assertIn("replaces the previous status line", result.stdout)
        self.assertEqual(self.status_line(), {"type": "command", "command": "printf hello"})

    def test_first_status_line_is_not_reported_as_a_replacement(self):
        self.claude.mkdir()
        result = self.run_install("--apply")
        self.assertIn("status line", result.stdout)
        self.assertNotIn("replaces the previous status line", result.stdout)

    def test_entry_from_another_interpreter_and_clone_is_updated_and_keeps_its_options(self):
        self.write_settings({"statusLine": {
            "type": "command", "padding": 2,
            "command": '"/old/bin/python3" "/old/clone/agent-setup/statusline/status_line.py"',
        }})
        result = self.run_install("--apply")
        entry = self.status_line()
        self.assertNotIn("/old/", entry["command"])
        self.assertEqual(entry["padding"], 2)
        self.assertNotIn("replaces the previous status line", result.stdout)


class SessionStartEntry(InstallerTestCase):
    """Claude Code gets one session-start entry, which runs
    hooks/session_start.py."""

    def session_commands(self):
        return [
            hook["command"]
            for group in self.read_settings()["hooks"]["SessionStart"]
            for hook in group["hooks"]
        ]

    def ours(self):
        return [c for c in self.session_commands() if "session_start.py" in c]

    def test_apply_adds_the_entry_for_new_resumed_and_cleared_sessions(self):
        self.claude.mkdir()
        self.run_install("--apply")
        (group,) = self.read_settings()["hooks"]["SessionStart"]
        self.assertEqual(group["matcher"], "startup|resume|clear")
        (hook,) = group["hooks"]
        self.assertEqual(hook["type"], "command")
        self.assertIn("session_start.py", hook["command"])

    def test_existing_session_start_entry_is_preserved(self):
        original = self.existing_settings()
        self.write_settings(original)
        self.run_install("--apply")
        groups = self.read_settings()["hooks"]["SessionStart"]
        self.assertEqual(groups[0], original["hooks"]["SessionStart"][0])
        self.assertEqual(len(groups), 2)
        self.assertEqual(len(self.ours()), 1)

    def test_second_apply_does_not_add_a_second_entry(self):
        self.write_settings(self.existing_settings())
        self.run_install("--apply")
        self.run_install("--apply")
        self.assertEqual(len(self.session_commands()), 2)
        self.assertEqual(len(self.ours()), 1)

    def test_written_command_links_a_shared_skill_into_claude_code(self):
        self.claude.mkdir()
        skill = self.home / ".agents" / "skills" / "research"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("research\n", encoding="utf-8")
        self.run_install("--apply")
        (command,) = self.ours()
        result = subprocess.run(
            command, shell=True, input=json.dumps({"source": "startup"}), capture_output=True,
            text=True, env=self.env(), cwd=str(self.home), timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout + result.stderr, "")
        seen = self.claude / "skills" / "research" / "SKILL.md"
        self.assertEqual(seen.read_text(encoding="utf-8"), "research\n")


class Detection(InstallerTestCase):
    def test_agent_that_is_not_installed_is_not_wired_and_is_reported(self):
        result = self.run_install("--apply")
        self.assertEqual(self.snapshot(), {})
        self.assertIn("Inactive", result.stdout)
        self.assertIn("Claude Code", result.stdout)

    def test_settings_that_are_not_valid_json_are_left_alone_and_reported(self):
        self.claude.mkdir()
        self.settings.write_text("{ not json", encoding="utf-8")
        result = self.run_install("--apply")
        self.assertEqual(self.settings.read_text(encoding="utf-8"), "{ not json")
        self.assertEqual(self.backups(), [])
        self.assertIn("Inactive", result.stdout)
        self.assertIn(str(self.settings), result.stdout)


if __name__ == "__main__":
    unittest.main()
