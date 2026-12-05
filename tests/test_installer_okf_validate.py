"""Installer step: Claude Code runs OKF validate after a file write, and
the report says when the hook cannot do anything on this target."""
import json
import subprocess
import unittest

from test_installer import InstallerTestCase

OVERRIDE = "AGENT_SETUP_OKF_VALIDATOR"
MATCHER = "Write|Edit"


class OkfValidateStepTestCase(InstallerTestCase):
    def setUp(self):
        super().setUp()
        self.extra_env = {}
        self.use_yaml(present=True)
        self.validator = self.home.joinpath(".agents", "skills", "okf-generate", "scripts", "validate.py")

    def env(self, **extra):
        return super().env(**dict(self.extra_env, **extra))

    def use_yaml(self, present):
        """Make `import yaml` succeed or fail, whatever is installed where
        the tests run."""
        folder = self.work / ("yaml-present" if present else "yaml-missing")
        folder.mkdir(exist_ok=True)
        (folder / "yaml.py").write_text("" if present else "raise ImportError('no yaml')\n", encoding="utf-8")
        self.extra_env["PYTHONPATH"] = str(folder)

    def write_validator(self, path=None):
        """A stand-in validator that rejects every bundle."""
        path = path or self.validator
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("import sys\nprint('stand-in found errors')\nsys.exit(1)\n", encoding="utf-8")
        return path

    def post_hooks(self):
        """(matcher, command) of every PostToolUse hook in the settings."""
        return [
            (group.get("matcher"), hook["command"])
            for group in self.read_settings().get("hooks", {}).get("PostToolUse", [])
            for hook in group.get("hooks", [])
        ]

    def inactive_lines(self, result):
        report = result.stdout.partition("Inactive:")[2]
        return [line for line in report.splitlines() if "OKF validate" in line]


class Wiring(OkfValidateStepTestCase):
    def test_apply_wires_the_hook_after_write_and_edit(self):
        self.claude.mkdir()
        self.run_install("--apply")
        ((matcher, command),) = self.post_hooks()
        self.assertEqual(matcher, MATCHER)
        self.assertIn("hooks/okf_validate.py", command.replace("\\", "/"))

    def test_written_command_reports_an_invalid_bundle(self):
        self.claude.mkdir()
        self.write_validator()
        self.run_install("--apply")
        ((_, command),) = self.post_hooks()
        bundle = self.work / "knowledge"
        bundle.mkdir()
        (bundle / "index.md").write_text('---\nokf_version: "0.3"\n---\n', encoding="utf-8")
        payload = {"cwd": str(self.work), "tool_input": {"file_path": str(bundle / "index.md")}}
        result = subprocess.run(
            command, shell=True, input=json.dumps(payload), capture_output=True,
            text=True, env=self.env(), cwd=str(self.home), timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        decision = json.loads(result.stdout)
        self.assertEqual(decision["decision"], "block")
        self.assertIn("stand-in found errors", decision["reason"])

    def test_legacy_entry_is_replaced_not_duplicated(self):
        self.write_settings(self.existing_settings())
        self.run_install("--apply")
        ((matcher, command),) = self.post_hooks()
        self.assertEqual(matcher, MATCHER)
        self.assertIn("okf_validate.py", command)
        self.assertNotIn("okf-validate", command)

    def test_other_post_edit_hooks_are_kept(self):
        settings = self.existing_settings()
        settings["hooks"]["PostToolUse"].append(
            {"matcher": "Bash", "hooks": [{"type": "command", "command": "my-post-check"}]}
        )
        self.write_settings(settings)
        self.run_install("--apply")
        hooks = self.post_hooks()
        self.assertEqual(len(hooks), 2)
        self.assertIn(("Bash", "my-post-check"), hooks)

    def test_second_apply_is_a_no_op(self):
        self.write_settings(self.existing_settings())
        self.run_install("--apply")
        before = self.snapshot()
        result = self.run_install("--apply")
        self.assertEqual(self.snapshot(), before)
        self.assertIn("Nothing to change", result.stdout)

    def test_dry_run_changes_nothing(self):
        self.write_settings(self.existing_settings())
        self.write_validator()
        before = self.snapshot()
        result = self.run_install()
        self.assertEqual(self.snapshot(), before)
        self.assertIn("okf_validate.py", result.stdout)


class Report(OkfValidateStepTestCase):
    def test_nothing_is_reported_when_validator_and_yaml_support_are_present(self):
        self.claude.mkdir()
        self.write_validator()
        self.assertEqual(self.inactive_lines(self.run_install("--apply")), [])

    def test_missing_validator_is_reported_and_the_hook_is_still_wired(self):
        self.claude.mkdir()
        result = self.run_install("--apply")
        (line,) = self.inactive_lines(result)
        self.assertIn("validator", line)
        self.assertIn("okf-generate", line)
        self.assertIn(OVERRIDE, line)
        self.assertEqual(len(self.post_hooks()), 1)

    def test_missing_yaml_support_is_reported(self):
        self.claude.mkdir()
        self.write_validator()
        self.use_yaml(present=False)
        (line,) = self.inactive_lines(self.run_install("--apply"))
        self.assertIn("PyYAML", line)

    def test_both_missing_gives_both_reasons(self):
        self.claude.mkdir()
        self.use_yaml(present=False)
        lines = self.inactive_lines(self.run_install())
        self.assertEqual(len(lines), 2)

    def test_validator_named_by_the_override_variable_counts(self):
        self.claude.mkdir()
        self.extra_env[OVERRIDE] = str(self.write_validator(self.work / "tools" / "validate.py"))
        self.assertEqual(self.inactive_lines(self.run_install()), [])

    def test_override_variable_naming_a_missing_file_is_reported(self):
        self.claude.mkdir()
        self.write_validator()
        self.extra_env[OVERRIDE] = str(self.work / "tools" / "validate.py")
        (line,) = self.inactive_lines(self.run_install())
        self.assertIn(OVERRIDE, line)
        self.assertIn("validate.py", line)

    def test_nothing_is_reported_about_the_hook_when_claude_code_is_not_installed(self):
        self.assertEqual(self.inactive_lines(self.run_install()), [])


if __name__ == "__main__":
    unittest.main()
