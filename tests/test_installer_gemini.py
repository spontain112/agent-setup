"""Installer: Gemini CLI reads AGENTS.md and the global instructions,
against a temporary home folder."""
import json
import os

from support import REPO, TempHomeTestCase


class GeminiTestCase(TempHomeTestCase):
    def setUp(self):
        super().setUp()
        self.gemini = self.home / ".gemini"
        self.settings = self.gemini / "settings.json"

    def env(self, **extra):
        # Copies, so the instructions test runs where links are not possible.
        extra.setdefault("AGENT_SETUP_NO_LINKS", "1")
        return super().env(**extra)

    def run_install(self, *args):
        result = self.run_python(REPO / "install.py", *args)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def write_settings(self, data):
        self.gemini.mkdir(parents=True, exist_ok=True)
        text = data if isinstance(data, str) else json.dumps(data)
        self.settings.write_text(text, encoding="utf-8")

    def read_settings(self):
        return json.loads(self.settings.read_text(encoding="utf-8"))

    def backups(self):
        return sorted(self.gemini.glob("settings.json.bak.*"))


class ContextFileName(GeminiTestCase):
    def test_not_installed_means_no_gemini_folder_and_an_inactive_note(self):
        result = self.run_install("--apply")
        self.assertFalse(self.gemini.exists())
        self.assertIn("Gemini CLI: not installed", result.stdout)

    def test_dry_run_writes_nothing(self):
        self.gemini.mkdir()
        result = self.run_install()
        self.assertFalse(self.settings.exists())
        self.assertIn("Gemini CLI reads AGENTS.md and GEMINI.md", result.stdout)

    def test_fresh_settings_name_both_files(self):
        self.gemini.mkdir()
        self.run_install("--apply")
        self.assertEqual(self.read_settings(), {"context": {"fileName": ["AGENTS.md", "GEMINI.md"]}})

    def test_other_settings_and_names_are_kept(self):
        self.write_settings({
            "theme": "Dracula",
            "context": {"fileName": ["CONTEXT.md", "GEMINI.md"], "includeDirectoryTree": False},
        })
        self.run_install("--apply")
        self.assertEqual(self.read_settings(), {
            "theme": "Dracula",
            "context": {"fileName": ["CONTEXT.md", "GEMINI.md", "AGENTS.md"], "includeDirectoryTree": False},
        })
        self.assertEqual(len(self.backups()), 1)

    def test_a_single_name_becomes_a_list(self):
        self.write_settings({"context": {"fileName": "GEMINI.md"}})
        self.run_install("--apply")
        self.assertEqual(self.read_settings()["context"]["fileName"], ["GEMINI.md", "AGENTS.md"])

    def test_second_apply_is_a_no_op(self):
        self.gemini.mkdir()
        self.run_install("--apply")
        before = self.settings.read_bytes()
        result = self.run_install("--apply")
        self.assertEqual(self.settings.read_bytes(), before)
        self.assertNotIn("Gemini CLI reads", result.stdout)
        self.assertEqual(self.backups(), [])

    def test_settings_it_cannot_understand_are_left_alone_and_reported(self):
        self.write_settings('{"context": {"fileName": 3}}')
        result = self.run_install("--apply")
        self.assertEqual(self.settings.read_text(encoding="utf-8"), '{"context": {"fileName": 3}}')
        self.assertIn("left alone", result.stdout)


class GlobalInstructions(GeminiTestCase):
    def test_instructions_reach_gemini_md(self):
        self.gemini.mkdir()
        self.run_install("--apply")
        gemini_md = self.gemini / "GEMINI.md"
        self.assertTrue(os.path.isfile(str(gemini_md)))
        self.assertEqual(
            gemini_md.read_bytes().replace(b"\r\n", b"\n"),
            (REPO / "instructions.md").read_bytes().replace(b"\r\n", b"\n"),
        )


if __name__ == "__main__":
    import unittest

    unittest.main()
