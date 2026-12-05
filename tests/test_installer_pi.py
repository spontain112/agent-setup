"""pi adapter: the installer puts files in pi's extensions folder that
load the extensions in the clone, and those extensions hand pi's write and
edit calls to the hooks. pi itself is replaced by tests/pi_driver.mjs, run
with node; the tests that need it are skipped where node cannot do that."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from support import REPO
from test_installer import InstallerTestCase

DRIVER = REPO / "tests" / "pi_driver.mjs"
ADAPTERS = REPO / "adapters" / "pi"
INSTALLED = ("skills-guard.ts", "okf-validate.ts", "agent-setup-session-start.ts")
LEGACY = "// the earlier extension\nexport default function (pi) {}\n"

_node = None


def node():
    """The node program, or "" when it is absent or cannot load a .ts file."""
    global _node
    if _node is None:
        _node = ""
        program = shutil.which("node")
        if program:
            folder = tempfile.mkdtemp(prefix="agent-setup-test-")
            try:
                probe = Path(folder) / "probe.ts"
                probe.write_text("export default function (pi) {}\n", encoding="utf-8")
                loaded = subprocess.run(
                    [program, "--input-type=module", "-e",
                     "import { pathToFileURL } from 'node:url';"
                     "await import(pathToFileURL(process.argv[1]).href)",
                     str(probe)],
                    capture_output=True, text=True, timeout=60,
                )
                if loaded.returncode == 0:
                    _node = program
            except (OSError, subprocess.SubprocessError):
                pass
            finally:
                shutil.rmtree(folder, ignore_errors=True)
    return _node


class PiTestCase(InstallerTestCase):
    def setUp(self):
        super().setUp()
        self.pi = self.home / ".pi" / "agent"
        self.extensions = self.pi / "extensions"
        self.hooks = self.work / "hooks"  # stand-in hooks for the failure cases

    def fire(self, file, event, payload, config=None):
        """What the handlers of `file` return for one pi event."""
        if not node():
            self.skipTest("node is not available or cannot load .ts files")
        result = self.run_program(
            [node(), DRIVER, file, "-" if config is None else json.dumps(config),
             event, json.dumps(payload), self.work]
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return json.loads(result.stdout.strip().splitlines()[-1])["results"]

    def write_call(self, path, tool="write"):
        return {"toolName": tool, "input": {"path": str(path)}}

    def write_result(self, path, tool="write"):
        return dict(self.write_call(path, tool), isError=False, content=[{"type": "text", "text": "written"}])

    def new_private_skill(self):
        return self.home / ".pi" / "agent" / "skills" / "new-skill" / "SKILL.md"

    def invalid_bundle_file(self):
        validator = self.home.joinpath(".agents", "skills", "okf-generate", "scripts", "validate.py")
        validator.parent.mkdir(parents=True, exist_ok=True)
        validator.write_text("import sys\nprint('stand-in found errors')\nsys.exit(1)\n", encoding="utf-8")
        bundle = self.work / "knowledge"
        bundle.mkdir()
        index = bundle / "index.md"
        index.write_text('---\nokf_version: "0.3"\n---\n', encoding="utf-8")
        return index

    def env(self, **extra):
        yaml = self.work / "yaml-present"  # `import yaml` works whatever is installed
        yaml.mkdir(exist_ok=True)
        (yaml / "yaml.py").write_text("", encoding="utf-8")
        return super().env(**dict({"PYTHONPATH": str(yaml)}, **extra))

    def stand_in_hook(self, name, body):
        self.hooks.mkdir(exist_ok=True)
        (self.hooks / name).write_text(body, encoding="utf-8")

    def config(self, **extra):
        return dict({"python": sys.executable, "hooks": str(self.hooks)}, **extra)


class Install(PiTestCase):
    def test_pi_present_gets_the_extensions(self):
        self.pi.mkdir(parents=True)
        result = self.run_install("--apply")
        self.assertEqual(sorted(p.name for p in self.extensions.iterdir()), sorted(INSTALLED))
        self.assertIn("skills-guard.ts", result.stdout)

    def test_pi_absent_gets_nothing_and_is_reported(self):
        result = self.run_install("--apply")
        self.assertFalse((self.home / ".pi").exists())
        self.assertIn("pi: not installed", result.stdout.partition("Inactive:")[2])

    def test_second_apply_is_a_no_op(self):
        self.pi.mkdir(parents=True)
        self.run_install("--apply")
        before = self.snapshot()
        result = self.run_install("--apply")
        self.assertEqual(self.snapshot(), before)
        self.assertIn("Nothing to change", result.stdout)

    def test_dry_run_changes_nothing(self):
        self.pi.mkdir(parents=True)
        before = self.snapshot()
        result = self.run_install()
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(self.extensions.exists())
        self.assertIn("okf-validate.ts", result.stdout)

    def test_earlier_extensions_are_replaced_with_a_backup_pi_does_not_load(self):
        self.extensions.mkdir(parents=True)
        for name in ("skills-guard.ts", "okf-validate.ts"):
            (self.extensions / name).write_text(LEGACY, encoding="utf-8")
        self.run_install("--apply")
        for name in ("skills-guard.ts", "okf-validate.ts"):
            self.assertNotEqual((self.extensions / name).read_text(encoding="utf-8"), LEGACY)
            (backup,) = self.extensions.glob(name + ".bak.*")
            self.assertEqual(backup.read_text(encoding="utf-8"), LEGACY)
        # pi loads *.ts, *.js and folders with an index file from here.
        loadable = [p.name for p in self.extensions.iterdir() if p.is_dir() or p.suffix in (".ts", ".js")]
        self.assertEqual(sorted(loadable), sorted(INSTALLED))

    def test_unrelated_extensions_are_left_alone(self):
        self.extensions.mkdir(parents=True)
        other = self.extensions / "herdr-agent-state.ts"
        other.write_text(LEGACY, encoding="utf-8")
        self.run_install("--apply")
        self.assertEqual(other.read_text(encoding="utf-8"), LEGACY)
        self.assertEqual(list(self.extensions.glob("herdr-agent-state.ts.bak.*")), [])

    def test_a_moved_clone_is_repaired_by_installing_again(self):
        self.pi.mkdir(parents=True)
        moved = self.work / "moved-clone"
        shutil.copytree(
            str(REPO), str(moved),
            ignore=shutil.ignore_patterns(".git", "__pycache__", "tests"),
        )
        self.install = moved / "install.py"
        self.run_install("--apply")
        self.assertIn("moved-clone", (self.extensions / "skills-guard.ts").read_text(encoding="utf-8"))
        self.install = REPO / "install.py"
        self.run_install("--apply")
        for name in INSTALLED:
            self.assertNotIn("moved-clone", (self.extensions / name).read_text(encoding="utf-8"))

    def test_missing_validator_is_reported_when_only_pi_is_installed(self):
        self.pi.mkdir(parents=True)
        report = self.run_install().stdout.partition("Inactive:")[2]
        self.assertIn("OKF validate: no validator found", report)


class InstalledExtensions(PiTestCase):
    """The files the installer wrote, loaded the way pi loads them."""

    def setUp(self):
        super().setUp()
        self.pi.mkdir(parents=True)
        self.run_install("--apply")

    def test_new_private_skill_is_blocked_with_the_hooks_explanation(self):
        (result,) = self.fire(self.extensions / "skills-guard.ts", "tool_call", self.write_call(self.new_private_skill()))
        self.assertIs(result["block"], True)
        self.assertIn(".agents/skills", result["reason"])

    def test_edit_of_a_new_private_skill_is_blocked_too(self):
        call = self.write_call(self.new_private_skill(), tool="edit")
        (result,) = self.fire(self.extensions / "skills-guard.ts", "tool_call", call)
        self.assertIs(result["block"], True)

    def test_ordinary_write_is_allowed(self):
        call = self.write_call(self.work / "notes.md")
        self.assertEqual(self.fire(self.extensions / "skills-guard.ts", "tool_call", call), [None])

    def test_other_tools_are_not_checked(self):
        call = self.write_call(self.new_private_skill(), tool="read")
        self.assertEqual(self.fire(self.extensions / "skills-guard.ts", "tool_call", call), [None])

    def test_invalid_bundle_is_reported_in_the_tool_result(self):
        index = self.invalid_bundle_file()
        (result,) = self.fire(self.extensions / "okf-validate.ts", "tool_result", self.write_result(index))
        self.assertIs(result["isError"], True)
        self.assertEqual(result["content"][0], {"type": "text", "text": "written"})
        self.assertIn("stand-in found errors", result["content"][-1]["text"])

    def test_write_outside_a_bundle_leaves_the_result_alone(self):
        result = self.write_result(self.work / "notes.md")
        self.assertEqual(self.fire(self.extensions / "okf-validate.ts", "tool_result", result), [None])

    def test_failed_write_is_not_validated(self):
        result = dict(self.write_result(self.invalid_bundle_file()), isError=True)
        self.assertEqual(self.fire(self.extensions / "okf-validate.ts", "tool_result", result), [None])

    def test_session_start_links_shared_skills_into_claude_code(self):
        skill = self.home / ".agents" / "skills" / "shared-skill"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("shared\n", encoding="utf-8")
        self.claude.mkdir()
        extension = self.extensions / "agent-setup-session-start.ts"
        self.assertEqual(self.fire(extension, "session_start", {"reason": "startup"}), [None])
        self.assertTrue((self.claude / "skills" / "shared-skill" / "SKILL.md").is_file())


class FailingHooks(PiTestCase):
    """A hook that is missing or misbehaves never blocks a pi tool call."""

    def guard(self, config):
        call = self.write_call(self.new_private_skill())
        return self.fire(ADAPTERS / "skills-guard.ts", "tool_call", call, config)

    def validate(self, config):
        result = self.write_result(self.work / "notes.md")
        return self.fire(ADAPTERS / "okf-validate.ts", "tool_result", result, config)

    def test_stand_in_hooks_are_what_the_adapters_run(self):
        # Shows the failure cases below would notice a block.
        self.stand_in_hook("skills_guard.py", "import sys\nsys.stderr.write('no\\n')\nsys.exit(2)\n")
        self.stand_in_hook("okf_validate.py", "print('{\"decision\": \"block\", \"reason\": \"bad\"}')\n")
        self.assertEqual(self.guard(self.config()), [{"block": True, "reason": "no"}])
        self.assertEqual(self.validate(self.config())[0]["content"][-1], {"type": "text", "text": "bad"})

    def test_missing_interpreter(self):
        self.stand_in_hook("skills_guard.py", "import sys\nsys.exit(2)\n")
        self.stand_in_hook("okf_validate.py", "print('{\"decision\": \"block\", \"reason\": \"bad\"}')\n")
        config = self.config(python=str(self.work / "no-such-python"))
        self.assertEqual(self.guard(config), [None])
        self.assertEqual(self.validate(config), [None])

    def test_missing_hook(self):
        self.hooks.mkdir()
        self.assertEqual(self.guard(self.config()), [None])
        self.assertEqual(self.validate(self.config()), [None])

    def test_hook_that_fails(self):
        self.stand_in_hook("skills_guard.py", "raise SystemExit(1)\n")
        self.stand_in_hook("okf_validate.py", "print('{\"decision\": \"block\", \"reason\": \"bad\"}')\nraise SystemExit(3)\n")
        self.assertEqual(self.guard(self.config()), [None])
        self.assertEqual(self.validate(self.config()), [None])

    def test_hook_that_takes_too_long(self):
        slow = "import sys, time\ntime.sleep(20)\nsys.exit(2)\n"
        self.stand_in_hook("skills_guard.py", slow)
        self.stand_in_hook("okf_validate.py", slow)
        config = self.config(timeout=500)
        self.assertEqual(self.guard(config), [None])
        self.assertEqual(self.validate(config), [None])

    def test_output_that_is_not_a_decision(self):
        for output in ("not json", "[1, 2]", '{"decision": "block"}', '{"decision": "allow", "reason": "x"}', ""):
            self.stand_in_hook("okf_validate.py", "print(%r)\n" % output)
            self.assertEqual(self.validate(self.config()), [None], output)

    def test_missing_configuration(self):
        self.assertEqual(self.guard({}), [None])
        self.assertEqual(self.validate({}), [None])

    def test_session_start_survives_a_missing_interpreter(self):
        config = self.config(python=str(self.work / "no-such-python"))
        start = self.fire(ADAPTERS / "session-start.ts", "session_start", {"reason": "startup"}, config)
        self.assertEqual(start, [None])


if __name__ == "__main__":
    unittest.main()
