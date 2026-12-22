"""Herdr is optional. Exercise its CLI contract without requiring an installation."""
import json
import os
import unittest

from support import make_stub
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
    for agent in ("claude", "codex", "antigravity-cli", "omp"):
        print(agent + ": current (v1)")
elif sys.argv[1:] == ["integration", "install", "antigravity-cli"]:
    # Like Herdr: its own group in agy's hooks file, other groups kept.
    folder = home / ".gemini/config"
    hook = folder / "hooks/herdr-agent-state.sh"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("native hook")
    settings = folder / "hooks.json"
    data = json.loads(settings.read_text()) if settings.exists() else {}
    entry = {"command": shlex.join(["bash", str(hook), "session"]), "timeout": 10, "type": "command"}
    data["herdr"] = {"PreInvocation": [entry]}
    settings.write_text(json.dumps(data))
elif sys.argv[1:] == ["integration", "install", "omp"]:
    hook = home / ".omp/agent/extensions/herdr-omp-agent-state.ts"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("native extension")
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

    def test_omp_gets_the_extension_once(self):
        (self.home / ".omp/agent").mkdir(parents=True)
        self.run_install("--herdr", "--apply")
        extension = self.home / ".omp/agent/extensions/herdr-omp-agent-state.ts"
        self.assertEqual(extension.read_text(), "native extension")
        self.assertIn("Nothing to change", self.run_install("--herdr", "--apply").stdout)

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


@unittest.skipIf(os.name == "nt", "Herdr's hooks are bash scripts, and the Herdr step does not "
                 "recognise its own registration in a JSON file with Windows paths")
class AgyWithHerdr(InstallerTestCase):
    """Herdr's group and this setup's share agy's hooks file, installed in
    either order."""

    def setUp(self):
        super().setUp()
        make_stub(self.work, "herdr", CLI)
        (self.home / ".gemini/config").mkdir(parents=True)

    def env(self, **extra):
        return super().env(PATH=str(self.work) + os.pathsep + os.environ["PATH"], **extra)

    def agy_groups(self):
        hooks = self.home / ".gemini/config/hooks.json"
        return json.loads(hooks.read_text(encoding="utf-8"))

    def assertBothAgyGroups(self):
        groups = self.agy_groups()
        self.assertEqual(sorted(groups), ["agent-setup", "herdr"])
        self.assertIn("session_start.py", groups["agent-setup"]["SessionStart"][0]["command"])
        before = self.snapshot()
        self.assertIn("Nothing to change", self.run_install("--herdr", "--apply").stdout)
        self.assertEqual(before, self.snapshot())

    def test_agy_herdr_and_session_context_together(self):
        self.run_install("--herdr", "--session-context", "--apply")
        self.assertBothAgyGroups()

    def test_agy_herdr_first_then_session_context(self):
        self.run_install("--herdr", "--apply")
        self.assertEqual(list(self.agy_groups()), ["herdr"])
        self.run_install("--session-context", "--apply")
        self.assertBothAgyGroups()

    def test_agy_session_context_first_then_herdr(self):
        self.run_install("--session-context", "--apply")
        self.assertEqual(list(self.agy_groups()), ["agent-setup"])
        self.run_install("--herdr", "--apply")
        self.assertBothAgyGroups()
