"""Herdr is optional. Exercise its CLI contract without requiring an installation."""
import os
import unittest

from test_installer import InstallerTestCase

CLI = r'''
import json
import shlex
import sys
from pathlib import Path

home = Path.home()
if sys.argv[1:] == ["--skill"]:
    print("---\nname: herdr\n---\nShared skill")
elif sys.argv[1:] == ["integration", "status"]:
    for agent in ("claude", "codex"):
        print(agent + ": current (v1)")
elif sys.argv[1:3] == ["integration", "install"]:
    agent = sys.argv[3]
    assert agent in ("claude", "codex"), agent
    folder = home / ("." + agent)
    if agent == "codex":
        (folder / "config.toml").write_text("hooks = true")
    hook = (folder / "hooks" if agent == "claude" else folder) / "herdr-agent-state.sh"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("native hook")
    settings = folder / ("settings.json" if agent == "claude" else "hooks.json")
    entry = {"command": shlex.join(["bash", str(hook), "session"])}
    settings.write_text(json.dumps({"hooks": {"SessionStart": [{"hooks": [entry]}]}}))
else:
    sys.exit(1)
'''


class Herdr(InstallerTestCase):
    def env(self, **extra):
        return super().env(PATH=str(self.work), **extra)

    def test_missing_cli_is_reported_only_when_requested(self):
        self.assertNotIn("Herdr", self.run_install("--apply").stdout)
        self.assertIn("install the herdr CLI", self.run_install("--herdr", "--apply").stdout)
        self.assertEqual(self.snapshot(), {})


@unittest.skipIf(os.name == "nt", "the fake Herdr CLI uses a Unix shebang")
class WithHerdr(InstallerTestCase):
    def setUp(self):
        super().setUp()
        cli = self.work / "herdr"
        cli.write_text("#!/usr/bin/env python3\n" + CLI, encoding="utf-8")
        cli.chmod(0o755)
        self.skill = self.home / ".agents/skills/herdr/SKILL.md"

    def env(self, **extra):
        return super().env(PATH=str(self.work) + os.pathsep + os.environ["PATH"], **extra)

    def test_opt_in_and_dry_run(self):
        self.claude.mkdir()
        self.run_install("--apply")
        before = self.snapshot()
        result = self.run_install("--herdr")
        self.assertIn("Herdr integration for claude", result.stdout)
        self.assertNotIn("Herdr integration for codex", result.stdout)
        self.assertEqual(before, self.snapshot())
        self.assertFalse(self.skill.exists())

    def test_restore_with_a_different_home_then_repeat(self):
        old = "bash '/old home/.claude/hooks/herdr-agent-state.sh' session"
        self.write_settings({"hooks": {"SessionStart": [{"hooks": [
            {"command": old}, {"command": "keep-me"}]}]}})
        self.run_install("--herdr", "--apply")
        self.assertIn("Shared skill", self.skill.read_text())
        self.assertIn(old, self.backups()[0].read_text())
        self.assertNotIn(old, self.settings.read_text())
        self.assertIn("keep-me", self.settings.read_text())
        self.assertEqual(self.settings.read_text().count("herdr-agent-state.sh"), 1)
        self.assertEqual((self.claude / "hooks/herdr-agent-state.sh").read_text(), "native hook")
        before = self.snapshot()
        self.assertIn("Nothing to change", self.run_install("--herdr", "--apply").stdout)
        self.assertEqual(before, self.snapshot())

    def test_repair_registration_preserves_config_and_custom_skill(self):
        codex = self.home / ".codex"
        codex.mkdir()
        (codex / "config.toml").write_text("hooks = false")
        (codex / "herdr-agent-state.sh").write_text("old")
        self.skill.parent.mkdir(parents=True)
        self.skill.write_text("local edits")
        self.run_install("--herdr", "--apply")
        self.assertEqual(self.skill.read_text(), "local edits")
        self.assertEqual((codex / "config.toml").read_text(), "hooks = false")
        self.assertIn("herdr-agent-state.sh", (codex / "hooks.json").read_text())
        self.assertIn("session_start.py", (codex / "hooks.json").read_text())
        self.assertEqual(next(codex.glob("herdr-agent-state.sh.bak.*")).read_text(), "old")
