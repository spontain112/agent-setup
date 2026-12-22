"""Installer: the global instructions file, against a temporary home folder."""
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from support import REPO, TempHomeTestCase


def _can_symlink():
    folder = tempfile.mkdtemp(prefix="agent-setup-probe-")
    try:
        os.symlink(os.path.join(folder, "target"), os.path.join(folder, "link"))
        return True
    except (OSError, NotImplementedError, AttributeError):
        return False
    finally:
        shutil.rmtree(folder, ignore_errors=True)


CAN_SYMLINK = _can_symlink()
needs_symlinks = unittest.skipUnless(CAN_SYMLINK, "this platform or account cannot create symbolic links")


def text(path):
    """File content with line endings normalised (a Windows checkout may
    have converted them)."""
    return Path(path).read_bytes().replace(b"\r\n", b"\n")


class InstructionsTestCase(TempHomeTestCase):
    no_links = False

    def setUp(self):
        super().setUp()
        self.instructions = REPO / "instructions.md"
        self.claude_md = self.home / ".claude" / "CLAUDE.md"
        self.codex_md = self.home / ".codex" / "AGENTS.md"
        self.pi_md = self.home / ".pi" / "agent" / "AGENTS.md"
        self.omp_md = self.home / ".omp" / "agent" / "AGENTS.md"
        self.shared_md = self.home / ".agents" / "AGENTS.md"

    def env(self, **extra):
        if self.no_links:
            extra.setdefault("AGENT_SETUP_NO_LINKS", "1")
        return super().env(**extra)

    def run_install(self, *args):
        result = self.run_python(REPO / "install.py", *args)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def install_agents(self, *folders):
        for folder in folders:
            self.home.joinpath(*folder.split("/")).mkdir(parents=True, exist_ok=True)

    def write(self, path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))

    def snapshot(self):
        """Everything under the home folder: files with their content,
        links with where they point, folders by name."""
        found = {}
        for folder, dirs, files in os.walk(str(self.home)):
            for name in dirs + files:
                path = os.path.join(folder, name)
                key = os.path.relpath(path, str(self.home))
                if os.path.islink(path):
                    found[key] = ("link", os.readlink(path))
                elif os.path.isdir(path):
                    found[key] = ("dir",)
                else:
                    found[key] = ("file", Path(path).read_bytes())
        return found

    def backups(self, path):
        return sorted(path.parent.glob(path.name + ".bak.*"))

    def assertLinkTo(self, link, target):
        self.assertTrue(os.path.islink(str(link)), "%s is not a link" % link)
        self.assertEqual(os.path.realpath(str(link)), os.path.realpath(str(target)))


class RepoContent(unittest.TestCase):
    def test_the_instructions_file_leaves_okf_to_its_own_project(self):
        # The OKF skills live only in the OKF repo, so no global rule names them.
        self.assertNotIn(b"okf", text(REPO / "instructions.md").lower())

    def test_the_instructions_file_is_never_blank(self):
        # omarchy-agent-instructions writes its header into a blank shared
        # file, through the ~/.agents/AGENTS.md link, dirtying the clone.
        self.assertTrue(text(REPO / "instructions.md").strip())


@needs_symlinks
class FreshHome(InstructionsTestCase):
    def test_dry_run_changes_nothing_and_names_what_it_would_link(self):
        self.install_agents(".claude", ".codex", ".pi/agent")
        before = self.snapshot()
        result = self.run_install()
        self.assertEqual(self.snapshot(), before)
        self.assertIn("~/.claude/CLAUDE.md", result.stdout)

    def test_instructions_are_linked_into_every_detected_agent(self):
        self.install_agents(".claude", ".codex", ".pi/agent", ".omp/agent")
        self.run_install("--apply")
        for path in (self.claude_md, self.codex_md, self.pi_md, self.omp_md):
            self.assertLinkTo(path, self.instructions)
            self.assertEqual(self.backups(path), [])

    def test_only_detected_agents_get_instructions(self):
        self.install_agents(".codex")
        result = self.run_install("--apply")
        self.assertLinkTo(self.codex_md, self.instructions)
        self.assertFalse((self.home / ".claude").exists())
        self.assertFalse((self.home / ".pi").exists())
        self.assertIn("Inactive", result.stdout)
        self.assertIn("pi", result.stdout)

    def test_the_shared_instructions_file_is_not_created(self):
        self.install_agents(".claude")
        self.run_install("--apply")
        self.assertFalse(os.path.lexists(str(self.shared_md)))

    def test_second_apply_is_a_no_op(self):
        self.install_agents(".claude", ".codex", ".pi/agent")
        self.run_install("--apply")
        before = self.snapshot()
        result = self.run_install("--apply")
        self.assertEqual(self.snapshot(), before)
        self.assertNotIn("AGENTS.md", result.stdout)
        self.assertNotIn("CLAUDE.md", result.stdout)


@needs_symlinks
class ExistingInstructions(InstructionsTestCase):
    def test_identical_file_is_replaced_by_a_link_without_a_backup(self):
        self.write(self.claude_md, self.instructions.read_bytes())
        result = self.run_install("--apply")
        self.assertLinkTo(self.claude_md, self.instructions)
        self.assertEqual(self.backups(self.claude_md), [])
        self.assertNotIn("backup", result.stdout)

    def test_differing_file_is_backed_up_before_it_is_replaced_and_reported(self):
        mine = "# Rules I wrote on this target\n"
        self.write(self.claude_md, mine)
        result = self.run_install("--apply")
        self.assertLinkTo(self.claude_md, self.instructions)
        (backup,) = self.backups(self.claude_md)
        self.assertEqual(backup.read_text(encoding="utf-8"), mine)
        self.assertIn("differs", result.stdout)
        self.assertIn(str(backup), result.stdout)

    def test_dry_run_announces_the_backup_of_a_differing_file(self):
        self.write(self.claude_md, "# Rules I wrote on this target\n")
        before = self.snapshot()
        result = self.run_install()
        self.assertEqual(self.snapshot(), before)
        self.assertIn("differs", result.stdout)
        self.assertIn("back", result.stdout)

    def test_link_to_another_place_is_repointed_and_its_target_kept(self):
        elsewhere = self.work / "old-instructions.md"
        self.write(elsewhere, "old\n")
        self.install_agents(".codex")
        os.symlink(str(elsewhere), str(self.codex_md))
        result = self.run_install("--apply")
        self.assertLinkTo(self.codex_md, self.instructions)
        self.assertEqual(elsewhere.read_text(encoding="utf-8"), "old\n")
        (line,) = [l for l in result.stdout.splitlines() if "global instructions for Codex" in l]
        self.assertIn("differs", line)
        self.assertIn("%s is left in place" % elsewhere, line)

    @needs_symlinks
    def test_link_to_an_identical_file_elsewhere_is_repointed_without_a_warning(self):
        elsewhere = self.work / "old-clone" / "instructions.md"
        self.write(elsewhere, self.instructions.read_bytes())
        self.install_agents(".codex")
        os.symlink(str(elsewhere), str(self.codex_md))
        result = self.run_install("--apply")
        self.assertLinkTo(self.codex_md, self.instructions)
        self.assertNotIn("differs", result.stdout)

    def test_existing_shared_instructions_file_is_taken_over(self):
        self.write(self.shared_md, "# Global instructions for Codex and pi\n")
        self.run_install("--apply")
        self.assertLinkTo(self.shared_md, self.instructions)
        self.assertEqual(len(self.backups(self.shared_md)), 1)

    def test_home_as_found_on_the_first_target(self):
        """Claude Code has an identical file, the shared file differs, and
        Codex and pi link to the shared file."""
        self.write(self.claude_md, self.instructions.read_bytes())
        shared = b"# Global instructions for Codex and pi\n\nAn intro.\n\n" + self.instructions.read_bytes()
        self.write(self.shared_md, shared)
        self.install_agents(".codex", ".pi/agent")
        os.symlink(str(self.shared_md), str(self.codex_md))
        os.symlink(str(self.shared_md), str(self.pi_md))

        before = self.snapshot()
        self.run_install()
        self.assertEqual(self.snapshot(), before)

        result = self.run_install("--apply")
        for path in (self.claude_md, self.shared_md, self.codex_md, self.pi_md):
            self.assertLinkTo(path, self.instructions)
        for path in (self.claude_md, self.codex_md, self.pi_md):
            self.assertEqual(self.backups(path), [])
        (backup,) = self.backups(self.shared_md)
        self.assertEqual(backup.read_bytes(), shared)
        self.assertIn(str(backup), result.stdout)

        after = self.snapshot()
        again = self.run_install("--apply")
        self.assertEqual(self.snapshot(), after)
        self.assertNotIn("AGENTS.md", again.stdout)


class WhereLinksAreNotPossible(InstructionsTestCase):
    """AGENT_SETUP_NO_LINKS=1 makes the installer behave as on a target
    where it cannot create links."""

    no_links = True

    def test_instructions_are_copied(self):
        self.install_agents(".claude")
        result = self.run_install("--apply")
        self.assertFalse(os.path.islink(str(self.claude_md)))
        self.assertEqual(text(self.claude_md), text(self.instructions))
        self.assertIn("copy", result.stdout)

    def test_second_apply_is_a_no_op(self):
        self.install_agents(".claude")
        self.run_install("--apply")
        before = self.snapshot()
        result = self.run_install("--apply")
        self.assertEqual(self.snapshot(), before)
        self.assertNotIn("CLAUDE.md", result.stdout)

    def test_stale_copy_is_refreshed_on_the_next_install(self):
        self.install_agents(".claude")
        self.run_install("--apply")
        self.write(self.claude_md, "an older version of the instructions\n")
        self.run_install("--apply")
        self.assertEqual(text(self.claude_md), text(self.instructions))
        self.assertEqual(len(self.backups(self.claude_md)), 1)


if __name__ == "__main__":
    unittest.main()
