"""Installer steps for Codex: both hooks and the session-start program are
merged into ~/.codex/hooks.json, and the report says what the owner still
has to do before Codex runs them."""
import json
import subprocess
import unittest

from test_installer import InstallerTestCase

PATCH_MATCHER = "^apply_patch$"
STATUS_ITEMS = (
    '"hostname", "project-name", "git-branch", "branch-changes", "used-tokens", "context-used", '
    '"context-window-size", "model-with-reasoning", "five-hour-limit", "weekly-limit", "estimated-thread-cost"'
)
CONFIG = "[features]\nhooks = true\n\n[tui]\nstatus_line = [" + STATUS_ITEMS + "]\n"
HERDR = "bash herdr-agent-state.sh session"


class CodexTestCase(InstallerTestCase):
    def setUp(self):
        super().setUp()
        self.codex = self.home / ".codex"
        self.hooks_file = self.codex / "hooks.json"
        self.config = self.codex / "config.toml"

    def install_codex(self, hooks=None, config=CONFIG):
        self.codex.mkdir(exist_ok=True)
        if hooks is not None:
            self.hooks_file.write_text(json.dumps(hooks, indent=2) + "\n", encoding="utf-8")
        if config is not None:
            self.config.write_text(config, encoding="utf-8")

    def entries(self, event):
        """(matcher, hook) of every hook Codex runs on `event`."""
        data = json.loads(self.hooks_file.read_text(encoding="utf-8"))
        return [
            (group.get("matcher"), hook)
            for group in data.get("hooks", {}).get(event, [])
            for hook in group.get("hooks", [])
        ]

    def commands(self, event):
        return [hook["command"].replace("\\", "/") for _, hook in self.entries(event)]

    def earlier_setup(self):
        """hooks.json as found on a target that ran the earlier bash setup."""
        local_bin = self.home / ".local" / "bin"
        return {
            "hooks": {
                "SessionStart": [{"hooks": [{"command": HERDR, "timeout": 10, "type": "command"}]}],
                "PreToolUse": [
                    {
                        "hooks": [
                            {
                                "type": "command",
                                "command": str(local_bin / "skills-guard"),
                                "timeout": 10,
                                "statusMessage": "skills-guard",
                            }
                        ]
                    }
                ],
                "PostToolUse": [
                    {
                        "matcher": PATCH_MATCHER,
                        "hooks": [
                            {
                                "type": "command",
                                "command": str(local_bin / "okf-validate"),
                                "timeout": 30,
                                "statusMessage": "okf-validate",
                            }
                        ],
                    }
                ],
            }
        }

    def codex_lines(self, result):
        report = result.stdout.partition("Inactive:")[2]
        return [line for line in report.splitlines() if "Codex" in line]


class CodexPresent(CodexTestCase):
    def test_apply_wires_both_hooks_and_session_start(self):
        self.install_codex()
        self.run_install("--apply")
        ((matcher, guard),) = self.entries("PreToolUse")
        self.assertIsNone(matcher)
        self.assertIn("/hooks/skills_guard.py", guard["command"].replace("\\", "/"))
        self.assertEqual(guard["type"], "command")
        self.assertEqual(guard["statusMessage"], "skills-guard")
        ((matcher, validate),) = self.entries("PostToolUse")
        self.assertEqual(matcher, PATCH_MATCHER)
        self.assertIn("/hooks/okf_validate.py", validate["command"].replace("\\", "/"))
        (start,) = self.commands("SessionStart")
        self.assertIn("/hooks/session_start.py", start)

    def test_written_guard_command_blocks_a_private_skill(self):
        self.install_codex()
        self.run_install("--apply")
        ((_, guard),) = self.entries("PreToolUse")
        patch = "*** Begin Patch\n*** Add File: %s\n+x\n*** End Patch\n" % (
            self.codex / "skills" / "new-skill" / "SKILL.md"
        ).as_posix()
        payload = {"cwd": str(self.home), "tool_name": "apply_patch", "tool_input": {"command": patch}}
        result = subprocess.run(
            guard["command"], shell=True, input=json.dumps(payload), capture_output=True,
            text=True, env=self.env(), cwd=str(self.home), timeout=60,
        )
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn(".agents/skills", result.stderr.replace("\\", "/"))

    def test_earlier_scripts_are_replaced_in_place(self):
        self.install_codex(self.earlier_setup())
        self.run_install("--apply")
        (guard,) = self.commands("PreToolUse")
        (validate,) = self.commands("PostToolUse")
        self.assertIn("/hooks/skills_guard.py", guard)
        self.assertIn("/hooks/okf_validate.py", validate)
        text = self.hooks_file.read_text(encoding="utf-8")
        self.assertNotIn(".local", text)

    def test_unrelated_entries_are_preserved(self):
        hooks = self.earlier_setup()
        hooks["hooks"]["PreToolUse"].append({"matcher": "^shell$", "hooks": [{"type": "command", "command": "my-check"}]})
        hooks["hooks"]["Stop"] = [{"hooks": [{"type": "command", "command": "my-stop"}]}]
        hooks["other"] = {"kept": True}
        self.install_codex(hooks)
        self.run_install("--apply")
        starts = self.entries("SessionStart")
        self.assertEqual(starts[0], (None, {"command": HERDR, "timeout": 10, "type": "command"}))
        self.assertEqual(len(starts), 2)
        self.assertIn(("^shell$", {"type": "command", "command": "my-check"}), self.entries("PreToolUse"))
        self.assertEqual(self.commands("Stop"), ["my-stop"])
        data = json.loads(self.hooks_file.read_text(encoding="utf-8"))
        self.assertEqual(data["other"], {"kept": True})

    def test_existing_file_is_backed_up_once(self):
        self.install_codex(self.earlier_setup())
        before = self.hooks_file.read_bytes()
        self.run_install("--apply")
        (backup,) = sorted(self.codex.glob("hooks.json.bak.*"))
        self.assertEqual(backup.read_bytes(), before)

    def test_second_apply_adds_nothing(self):
        self.install_codex(self.earlier_setup())
        self.run_install("--apply")
        before = self.snapshot()
        result = self.run_install("--apply")
        self.assertEqual(self.snapshot(), before)
        self.assertIn("Nothing to change", result.stdout)

    def test_dry_run_changes_nothing_and_names_the_file(self):
        self.install_codex(self.earlier_setup())
        before = self.snapshot()
        result = self.run_install()
        self.assertEqual(self.snapshot(), before)
        self.assertIn("hooks.json", result.stdout)
        self.assertIn("skills_guard.py", result.stdout)

    def test_config_file_is_never_edited(self):
        self.install_codex(config="model = \"x\"\n")
        self.run_install("--apply")
        self.assertEqual(self.config.read_text(encoding="utf-8"), "model = \"x\"\n")


class CodexReport(CodexTestCase):
    def trust_lines(self, result):
        return [line for line in self.codex_lines(result) if "trust" in line]

    def test_trust_step_is_reported_once_when_hooks_are_added(self):
        self.install_codex()
        self.assertEqual(len(self.trust_lines(self.run_install("--apply"))), 1)

    def test_trust_step_is_reported_in_a_dry_run(self):
        self.install_codex(self.earlier_setup())
        self.assertEqual(len(self.trust_lines(self.run_install())), 1)

    def test_trust_step_is_not_reported_when_nothing_changed(self):
        self.install_codex()
        self.run_install("--apply")
        self.assertEqual(self.codex_lines(self.run_install("--apply")), [])

    def test_hooks_turned_off_in_the_codex_configuration_is_reported(self):
        for config in (None, "model = \"x\"\n", "[features]\nhooks = false\n", "[tui]\nhooks = true\n"):
            with self.subTest(config=config):
                self.config.unlink() if self.config.exists() else None
                self.install_codex(config=config)
                lines = [l for l in self.codex_lines(self.run_install()) if "Codex hooks" in l and "config.toml" in l]
                self.assertEqual(len(lines), 1)
                self.assertIn("hooks = true", lines[0])

    def test_hooks_turned_on_is_recognised_in_every_spelling(self):
        for config in (
            "[features]\nhooks = true\n",
            "hooks = true\n\n[tui]\nx = 1\n",
            "features.hooks = true\n",
            "features = { hooks = true }\n",
            "[features]\nother = 1\nhooks=true # on\n",
        ):
            with self.subTest(config=config):
                self.install_codex(config=config)
                lines = [l for l in self.codex_lines(self.run_install()) if "Codex hooks" in l and "config.toml" in l]
                self.assertEqual(lines, [])

    def test_missing_validator_is_reported_when_only_codex_is_installed(self):
        self.install_codex()
        report = self.run_install("--apply").stdout.partition("Inactive:")[2]
        self.assertIn("OKF validate", report)
        self.assertIn("validator", report)


class CodexStatusLine(CodexTestCase):
    def status_lines(self, result):
        return [line for line in self.codex_lines(result) if "status line" in line]

    def test_missing_status_line_is_reported_with_the_line_to_add(self):
        self.install_codex(config="[features]\nhooks = true\n")
        (line,) = self.status_lines(self.run_install("--apply"))
        self.assertIn("not set in ~/.codex/config.toml", line)
        self.assertIn("under [tui]", line)
        self.assertIn("status_line = [" + STATUS_ITEMS + "]", line)

    def test_a_different_status_line_is_reported(self):
        self.install_codex(config='[tui]\nstatus_line = ["model"]\n')
        (line,) = self.status_lines(self.run_install())
        self.assertIn("is different in", line)

    def test_status_line_outside_tui_does_not_count(self):
        self.install_codex(config="[features]\nstatus_line = [" + STATUS_ITEMS + "]\n")
        self.assertEqual(len(self.status_lines(self.run_install())), 1)

    def test_the_status_line_is_recognised_in_every_spelling(self):
        items = STATUS_ITEMS.split(", ")
        for config in (
            CONFIG,
            "tui.status_line = [" + STATUS_ITEMS + "]\n",
            "[tui]\nstatus_line = [\n  " + ",\n  ".join(items) + ",  # trailing comma\n]\nother = 1\n",
        ):
            with self.subTest(config=config):
                self.install_codex(config=config)
                self.assertEqual(self.status_lines(self.run_install()), [])

    def test_config_toml_is_never_edited(self):
        self.install_codex(config="model = \"x\"\n")
        self.run_install("--apply")
        self.assertEqual(self.config.read_text(encoding="utf-8"), "model = \"x\"\n")


class CodexAbsent(CodexTestCase):
    def test_nothing_is_created_and_codex_is_reported_as_not_installed(self):
        self.claude.mkdir()
        result = self.run_install("--apply")
        self.assertFalse(self.codex.exists())
        (line,) = self.codex_lines(result)
        self.assertIn("not installed", line)

    def test_no_change_is_reported_for_codex(self):
        result = self.run_install()
        self.assertNotIn("hooks.json", result.stdout)


if __name__ == "__main__":
    unittest.main()
