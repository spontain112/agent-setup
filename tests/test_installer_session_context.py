"""Installer: the owner's opt-in to session context, and the Antigravity
CLI (agy) adapter that runs the session-start program."""
import json

from test_installer import InstallerTestCase


class SessionContextTestCase(InstallerTestCase):
    def setUp(self):
        super().setUp()
        self.choice = self.home / ".config" / "agent-setup" / "settings.json"
        self.agy = self.home / ".gemini" / "config"
        self.hooks = self.agy / "hooks.json"

    def opted_in(self):
        if not self.choice.exists():
            return None
        return json.loads(self.choice.read_text(encoding="utf-8")).get("session_context")

    def agy_hooks(self):
        return json.loads(self.hooks.read_text(encoding="utf-8"))


class OptIn(SessionContextTestCase):
    def test_off_by_default(self):
        self.run_install("--apply")
        self.assertIsNone(self.opted_in())

    def test_dry_run_records_nothing(self):
        result = self.run_install("--session-context")
        self.assertIn("session context", result.stdout)
        self.assertFalse(self.choice.exists())

    def test_the_choice_outlives_a_run_without_the_flag(self):
        self.run_install("--session-context", "--apply")
        self.assertIs(self.opted_in(), True)
        # The daily updater runs the installer without flags.
        self.run_install("--apply")
        self.assertIs(self.opted_in(), True)

    def test_it_can_be_turned_off_again(self):
        self.run_install("--session-context", "--apply")
        self.run_install("--no-session-context", "--apply")
        self.assertIs(self.opted_in(), False)

    def test_other_settings_in_the_file_are_kept(self):
        self.choice.parent.mkdir(parents=True)
        self.choice.write_text(json.dumps({"worktree_root": "/somewhere"}), encoding="utf-8")
        self.run_install("--session-context", "--apply")
        data = json.loads(self.choice.read_text(encoding="utf-8"))
        self.assertEqual(data, {"worktree_root": "/somewhere", "session_context": True})


class Agy(SessionContextTestCase):
    def setUp(self):
        super().setUp()
        self.agy.mkdir(parents=True)

    def ours(self):
        (entry,) = self.agy_hooks()["agent-setup"]["SessionStart"]
        return entry

    def test_not_wired_without_the_opt_in(self):
        self.run_install("--apply")
        self.assertFalse(self.hooks.exists())

    def test_wired_with_the_opt_in(self):
        self.run_install("--session-context", "--apply")
        entry = self.ours()
        self.assertEqual(entry["type"], "command")
        self.assertIn("session_start.py", entry["command"])
        self.assertIn("runpy", entry["command"])  # the guarded form
        self.assertGreater(entry["timeout"], 20)

    def test_other_groups_are_kept_and_a_rerun_changes_nothing(self):
        herdr = {"PreInvocation": [{"type": "command", "command": "bash herdr-agent-state.sh session"}]}
        self.hooks.write_text(json.dumps({"herdr": herdr}), encoding="utf-8")
        self.run_install("--session-context", "--apply")
        self.assertEqual(self.agy_hooks()["herdr"], herdr)
        before = self.snapshot()
        self.assertIn("Nothing to change", self.run_install("--apply").stdout)
        self.assertEqual(before, self.snapshot())

    def test_an_entry_from_a_moved_clone_is_updated(self):
        old = {"type": "command", "command": "python3 /old/agent-setup/hooks/session_start.py", "timeout": 30}
        self.hooks.write_text(json.dumps({"agent-setup": {"SessionStart": [old]}}), encoding="utf-8")
        self.run_install("--session-context", "--apply")
        self.assertNotIn("/old/", self.ours()["command"])

    def test_turning_it_off_removes_only_our_group(self):
        self.hooks.write_text(json.dumps({"herdr": {"PreInvocation": []}}), encoding="utf-8")
        self.run_install("--session-context", "--apply")
        self.run_install("--no-session-context", "--apply")
        self.assertEqual(self.agy_hooks(), {"herdr": {"PreInvocation": []}})


class ClaudeCode(SessionContextTestCase):
    def test_a_cleared_session_starts_the_program_too(self):
        self.claude.mkdir()
        self.run_install("--session-context", "--apply")
        (group,) = self.read_settings()["hooks"]["SessionStart"]
        self.assertIn("clear", group["matcher"].split("|"))
