"""Installer step: OKF validate, which this setup no longer has, is taken out
of Claude Code, Codex and pi, and nothing else is."""
import json
import unittest

from test_installer import InstallerTestCase

GUARDED = (
    "/usr/bin/python3 -c \"import os,runpy,sys;p=sys.argv[1];sys.argv=sys.argv[1:];"
    "os.path.isfile(p) and runpy.run_path(p,run_name='__main__')\" /somewhere/clone/hooks/okf_validate.py"
)
OTHER = {"type": "command", "command": "my-post-check"}
WRITTEN = (
    "// Written by agent-setup's install.py. Do not edit: run the installer again\n"
    "// when the clone or the Python interpreter has moved.\n"
    'import extension from "/somewhere/clone/adapters/pi/okf-validate.ts";\n'
)


class RetiredOkfValidate(InstallerTestCase):
    def setUp(self):
        super().setUp()
        self.codex_hooks = self.home / ".codex" / "hooks.json"
        self.extension = self.home / ".pi" / "agent" / "extensions" / "okf-validate.ts"
        for path in (self.settings, self.codex_hooks, self.extension):
            path.parent.mkdir(parents=True)

    def wire(self, path, *groups):
        path.write_text(json.dumps({"hooks": {"PostToolUse": list(groups)}}), encoding="utf-8")

    def hooks(self, path):
        return json.loads(path.read_text(encoding="utf-8"))["hooks"]

    def test_the_entry_is_removed_from_claude_code_and_codex(self):
        for command in (GUARDED, "/home/x/.local/bin/okf-validate"):
            for path in (self.settings, self.codex_hooks):
                with self.subTest(command=command, path=path.name):
                    self.wire(path, {"matcher": "Write|Edit", "hooks": [{"type": "command", "command": command}]})
                    self.run_install("--apply")
                    self.assertNotIn("PostToolUse", self.hooks(path))

    def test_other_hooks_after_a_write_are_kept(self):
        ours = {"type": "command", "command": GUARDED}
        for path in (self.settings, self.codex_hooks):
            self.wire(path, {"matcher": "Write", "hooks": [ours, OTHER]}, {"matcher": "Bash", "hooks": [OTHER]})
        self.run_install("--apply")
        for path in (self.settings, self.codex_hooks):
            self.assertEqual(
                self.hooks(path)["PostToolUse"],
                [{"matcher": "Write", "hooks": [OTHER]}, {"matcher": "Bash", "hooks": [OTHER]}],
            )

    def test_the_file_the_installer_wrote_for_pi_is_removed(self):
        self.extension.write_text(WRITTEN, encoding="utf-8")
        self.run_install("--apply")
        self.assertFalse(self.extension.exists())

    def test_a_pi_extension_of_that_name_from_elsewhere_is_kept(self):
        self.extension.write_text("export default function (pi) {}\n", encoding="utf-8")
        self.run_install("--apply")
        self.assertTrue(self.extension.exists())

    def test_dry_run_reports_the_removals_and_makes_none(self):
        group = {"hooks": [{"type": "command", "command": GUARDED}]}
        self.wire(self.settings, group)
        self.wire(self.codex_hooks, group)
        self.extension.write_text(WRITTEN, encoding="utf-8")
        before = self.snapshot()
        report = self.run_install().stdout
        self.assertEqual(self.snapshot(), before)
        self.assertIn("Claude Code PostToolUse hook okf_validate.py removed", report)
        self.assertIn("Codex PostToolUse hook okf_validate.py removed", report)
        self.assertIn("okf-validate.ts: removed", report)

    def test_nothing_is_reported_where_it_was_never_installed(self):
        report = self.run_install("--apply").stdout
        self.assertNotIn("okf_validate.py", report)
        self.assertNotIn("okf-validate.ts", report)


if __name__ == "__main__":
    unittest.main()
