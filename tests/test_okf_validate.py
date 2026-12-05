"""OKF validate: always exits 0; prints a block decision when an edited
Markdown file leaves its OKF bundle invalid, and nothing otherwise.

A small stand-in validator is used, so the tests do not need the OKF repo
or PyYAML."""
import json
import os
import time
import unittest

from support import REPO, TempHomeTestCase

HOOK = REPO / "hooks" / "okf_validate.py"
OVERRIDE = "AGENT_SETUP_OKF_VALIDATOR"
SCRIPT = ("okf-generate", "scripts", "validate.py")

# Stands in for the OKF validator: `validate.py <bundle> --strict` exits 1
# with a message when a Markdown file in the bundle contains BROKEN, 0 when
# none does, and 2 when it is called any other way.
STAND_IN = '''\
import sys
from pathlib import Path

LABEL = %r
if len(sys.argv) != 3 or sys.argv[2] != "--strict":
    sys.exit(2)
bad = [p.name for p in sorted(Path(sys.argv[1]).rglob("*.md")) if "BROKEN" in p.read_text(encoding="utf-8")]
if bad:
    print("%%s found errors in %%s" %% (LABEL, ", ".join(bad)))
    sys.exit(1)
'''


class OkfValidateTestCase(TempHomeTestCase):
    def setUp(self):
        super().setUp()
        self.extra_env = {}
        self.use_yaml(present=True)
        self.shared = self.home.joinpath(".agents", "skills", *SCRIPT)
        self.bundle = self.work / "project" / "knowledge"
        self.make_bundle(self.bundle)

    def env(self, **extra):
        return super().env(**dict(self.extra_env, **extra))

    def use_yaml(self, present):
        """Make `import yaml` succeed or fail in the hook, whatever is
        installed where the tests run."""
        folder = self.work / ("yaml-present" if present else "yaml-missing")
        folder.mkdir(exist_ok=True)
        (folder / "yaml.py").write_text("" if present else "raise ImportError('no yaml')\n", encoding="utf-8")
        self.extra_env["PYTHONPATH"] = str(folder)

    def make_bundle(self, root):
        root.mkdir(parents=True)
        (root / "index.md").write_text('---\nokf_version: "0.3"\n---\n# Index\n', encoding="utf-8")

    def write_validator(self, path, label="stand-in"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(STAND_IN % label, encoding="utf-8")
        return path

    def write_md(self, path, valid=True):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# Concept\n" if valid else "# Concept\nBROKEN\n", encoding="utf-8")
        return path

    def edit(self, path, cwd=None):
        """The hook's run after a Claude Code Write call."""
        return self.run_python(
            HOOK,
            payload={"cwd": str(cwd or self.work), "tool_name": "Write",
                     "tool_input": {"file_path": str(path), "content": "x"}},
        )

    def assertSilent(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr, "")

    def assertBlocks(self, result, *expected):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotEqual(result.stdout, "", "expected a block decision")
        decision = json.loads(result.stdout)
        self.assertEqual(decision["decision"], "block")
        for text in expected:
            self.assertIn(text, decision["reason"])
        return decision["reason"]


class Behaviour(OkfValidateTestCase):
    def setUp(self):
        super().setUp()
        self.write_validator(self.shared)

    def test_invalid_bundle_gives_a_block_decision_with_the_validators_output(self):
        concept = self.write_md(self.bundle / "metrics" / "revenue.md", valid=False)
        self.assertBlocks(self.edit(concept), "stand-in found errors in revenue.md", str(self.bundle))

    def test_validator_output_that_is_not_utf8_is_still_handed_back(self):
        self.shared.write_text(
            "import sys\nsys.stdout.buffer.write(b'bad byte \\xff in revenue.md')\nsys.exit(1)\n",
            encoding="utf-8",
        )
        concept = self.write_md(self.bundle / "metrics" / "revenue.md")
        self.assertBlocks(self.edit(concept), "bad byte", "in revenue.md")

    def test_valid_bundle_is_silent(self):
        self.assertSilent(self.edit(self.write_md(self.bundle / "metrics" / "revenue.md")))

    def test_file_outside_a_bundle_is_silent(self):
        self.write_md(self.bundle / "broken.md", valid=False)
        self.assertSilent(self.edit(self.write_md(self.work / "project" / "notes.md", valid=False)))

    def test_file_in_a_hidden_folder_is_silent(self):
        self.write_md(self.bundle / "broken.md", valid=False)
        self.assertSilent(self.edit(self.write_md(self.bundle / ".obsidian" / "note.md")))

    def test_file_that_is_not_markdown_is_silent(self):
        self.write_md(self.bundle / "broken.md", valid=False)
        self.assertSilent(self.edit(self.bundle / "data.json"))

    def test_index_without_the_okf_version_key_is_not_a_bundle(self):
        folder = self.work / "docs"
        folder.mkdir()
        (folder / "index.md").write_text("---\ntitle: Docs\n---\n", encoding="utf-8")
        self.assertSilent(self.edit(self.write_md(folder / "page.md", valid=False)))

    def test_search_for_the_bundle_stops_at_the_home_folder(self):
        (self.home / "index.md").write_text('---\nokf_version: "0.3"\n---\n', encoding="utf-8")
        self.assertSilent(self.edit(self.write_md(self.home / "notes" / "page.md", valid=False)))

    def test_bundle_under_the_home_folder_is_validated(self):
        bundle = self.home / "Projects" / "thing" / "knowledge"
        self.make_bundle(bundle)
        self.assertBlocks(self.edit(self.write_md(bundle / "a" / "b" / "deep.md", valid=False)), "deep.md")

    def test_relative_path_is_taken_from_the_working_directory(self):
        self.write_md(self.bundle / "revenue.md", valid=False)
        self.assertBlocks(self.edit("revenue.md", cwd=self.bundle), "revenue.md")

    def test_pi_payload(self):
        concept = self.write_md(self.bundle / "revenue.md", valid=False)
        result = self.run_python(HOOK, payload={"cwd": str(self.work), "tool_input": {"path": str(concept)}})
        self.assertBlocks(result, "revenue.md")

    def test_codex_payload(self):
        concept = self.write_md(self.bundle / "revenue.md", valid=False)
        patch = "*** Begin Patch\n*** Update File: %s\n@@\n+x\n*** End Patch\n" % concept
        result = self.run_python(
            HOOK, payload={"cwd": str(self.work), "tool_name": "apply_patch", "tool_input": {"command": patch}}
        )
        self.assertBlocks(result, "revenue.md")

    def test_malformed_input_is_silent(self):
        for payload in ("", "{ not json", "[]", '{"tool_input": "text"}', '{"tool_input": {"file_path": 3}}'):
            with self.subTest(payload=payload):
                self.assertSilent(self.run_python(HOOK, payload=payload))

    def test_missing_yaml_support_is_silent(self):
        self.use_yaml(present=False)
        self.assertSilent(self.edit(self.write_md(self.bundle / "revenue.md", valid=False)))

    def test_validator_that_reports_a_setup_problem_is_silent(self):
        self.shared.write_text("import sys\nprint('usage')\nsys.exit(2)\n", encoding="utf-8")
        self.assertSilent(self.edit(self.write_md(self.bundle / "revenue.md", valid=False)))


class ValidatorLookup(OkfValidateTestCase):
    def setUp(self):
        super().setUp()
        self.concept = self.write_md(self.bundle / "revenue.md", valid=False)
        self.elsewhere = self.work / "restricted" / "tools" / "validate.py"
        self.plugin = self.home.joinpath(".claude", "plugins", "cache", "market", "okf", "1.0.0", "skills", *SCRIPT)
        self.clone = self.home.joinpath("Projects", "okf", "open-knowledge-format", "skills", *SCRIPT)

    def test_no_validator_found_is_silent(self):
        self.assertSilent(self.edit(self.concept))

    def test_override_variable_is_honoured(self):
        self.extra_env[OVERRIDE] = str(self.write_validator(self.elsewhere, "override"))
        self.assertBlocks(self.edit(self.concept), "override found errors")

    def test_override_variable_wins_over_every_other_location(self):
        self.write_validator(self.shared, "shared")
        self.write_validator(self.plugin, "plugin")
        self.write_validator(self.clone, "clone")
        self.extra_env[OVERRIDE] = str(self.write_validator(self.elsewhere, "override"))
        self.assertBlocks(self.edit(self.concept), "override found errors")

    def test_override_variable_naming_a_missing_file_is_silent(self):
        self.write_validator(self.shared, "shared")
        self.extra_env[OVERRIDE] = str(self.elsewhere)
        self.assertSilent(self.edit(self.concept))

    def test_shared_skills_folder_wins_over_plugin_cache_and_clone(self):
        self.write_validator(self.shared, "shared")
        self.write_validator(self.plugin, "plugin")
        self.write_validator(self.clone, "clone")
        self.assertBlocks(self.edit(self.concept), "shared found errors")

    def test_plugin_cache_wins_over_the_clone(self):
        self.write_validator(self.plugin, "plugin")
        self.write_validator(self.clone, "clone")
        self.assertBlocks(self.edit(self.concept), "plugin found errors")

    def test_newest_copy_in_the_plugin_cache_is_used(self):
        old = self.write_validator(self.plugin, "old plugin")
        newer = self.home.joinpath(".claude", "plugins", "cache", "market", "okf", "1.1.0", *SCRIPT)
        self.write_validator(newer, "new plugin")
        past = time.time() - 3600
        os.utime(str(old), (past, past))
        self.assertBlocks(self.edit(self.concept), "new plugin found errors")

    def test_local_clone_is_the_last_resort(self):
        self.write_validator(self.clone, "clone")
        self.assertBlocks(self.edit(self.concept), "clone found errors")


class Status(OkfValidateTestCase):
    def status(self):
        result = self.run_python(HOOK, "--status")
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_status_names_the_validator_and_yaml_support(self):
        self.write_validator(self.shared)
        self.assertEqual(self.status(), {"validator": str(self.shared), "yaml": True})

    def test_status_when_nothing_is_available(self):
        self.use_yaml(present=False)
        self.assertEqual(self.status(), {"validator": None, "yaml": False})


if __name__ == "__main__":
    unittest.main()
