"""Skill linker: links every skill in the shared skills folder into Claude
Code's skills folder, and in project mode points a project's Claude Code
skills folder at the project's shared skills folder."""
import os
import shutil
import subprocess
import unittest

from support import REPO, TempHomeTestCase, link_dir

LINKER = REPO / "hooks" / "skills_link.py"


def is_link(path):
    """True for a symbolic link and for a Windows directory junction."""
    try:
        os.readlink(str(path))
        return True
    except (OSError, ValueError):
        return False


class LinkerTestCase(TempHomeTestCase):
    def setUp(self):
        super().setUp()
        self.shared = self.home / ".agents" / "skills"
        self.private = self.home / ".claude" / "skills"
        (self.home / ".claude").mkdir()

    def shared_skill(self, name):
        skill = self.shared / name
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("# %s\n" % name, encoding="utf-8")
        return skill

    def link(self, *args, cwd=None):
        return self.run_python(LINKER, *args, cwd=cwd)

    def assertSilentSuccess(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout + result.stderr, "")


class HomeMode(LinkerTestCase):
    def test_every_shared_skill_is_linked_into_claude_code(self):
        self.shared_skill("research")
        self.shared_skill("omarchy")
        result = self.link()
        self.assertEqual(result.returncode, 0, result.stderr)
        for name in ("research", "omarchy"):
            self.assertTrue(is_link(self.private / name))
            self.assertEqual(
                (self.private / name / "SKILL.md").read_text(encoding="utf-8"), "# %s\n" % name
            )
            self.assertIn(name, result.stdout)

    def test_a_skill_that_is_itself_a_link_is_linked(self):
        source = self.work / "own-skill"
        source.mkdir()
        (source / "SKILL.md").write_text("own\n", encoding="utf-8")
        self.shared.mkdir(parents=True)
        link_dir(self.shared / "own-skill", source)
        self.link()
        self.assertEqual(
            (self.private / "own-skill" / "SKILL.md").read_text(encoding="utf-8"), "own\n"
        )

    def test_files_and_hidden_entries_in_the_shared_folder_are_not_linked(self):
        self.shared_skill(".hidden")
        (self.shared / "notes.txt").write_text("x", encoding="utf-8")
        self.assertSilentSuccess(self.link())
        self.assertFalse(self.private.exists() and os.listdir(str(self.private)))

    def test_existing_entries_are_left_alone(self):
        self.shared_skill("folder")
        self.shared_skill("file")
        self.shared_skill("elsewhere")
        self.private.mkdir()
        (self.private / "folder").mkdir()
        (self.private / "folder" / "SKILL.md").write_text("mine\n", encoding="utf-8")
        (self.private / "file").write_text("a file\n", encoding="utf-8")
        other = self.work / "other"
        other.mkdir()
        link_dir(self.private / "elsewhere", other)

        self.assertSilentSuccess(self.link())

        self.assertFalse(is_link(self.private / "folder"))
        self.assertEqual(
            (self.private / "folder" / "SKILL.md").read_text(encoding="utf-8"), "mine\n"
        )
        self.assertEqual((self.private / "file").read_text(encoding="utf-8"), "a file\n")
        self.assertTrue(os.path.samefile(str(self.private / "elsewhere"), str(other)))

    def test_second_run_has_nothing_to_do_and_is_silent(self):
        self.shared_skill("research")
        self.link()
        before = sorted(os.listdir(str(self.private)))
        self.assertSilentSuccess(self.link())
        self.assertEqual(sorted(os.listdir(str(self.private))), before)

    def test_own_link_whose_skill_is_gone_is_removed(self):
        self.shared_skill("keep")
        gone = self.shared_skill("gone")
        self.link()
        shutil.rmtree(str(gone))
        result = self.link()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(os.listdir(str(self.private)), ["keep"])
        self.assertIn("gone", result.stdout)

    def test_dead_link_that_is_not_ours_is_kept(self):
        self.shared.mkdir(parents=True)
        self.private.mkdir()
        other = self.work / "other"
        other.mkdir()
        link_dir(self.private / "foreign", other)
        other.rmdir()
        self.assertSilentSuccess(self.link())
        self.assertTrue(is_link(self.private / "foreign"))

    def test_nothing_is_created_when_claude_code_is_not_installed(self):
        (self.home / ".claude").rmdir()
        self.shared_skill("research")
        self.assertSilentSuccess(self.link())
        self.assertFalse((self.home / ".claude").exists())

    def test_no_shared_skills_folder_is_a_silent_success(self):
        self.assertSilentSuccess(self.link())
        self.assertFalse((self.home / ".agents").exists())
        self.assertFalse(self.private.exists())

    def test_unknown_argument_is_a_usage_error(self):
        result = self.link("everything")
        self.assertEqual(result.returncode, 2)
        self.assertIn("usage", result.stderr)

    @unittest.skipUnless(os.name == "nt", "directory junctions exist on Windows only")
    def test_windows_links_are_directory_junctions(self):
        self.shared_skill("research")
        self.link()
        link = self.private / "research"
        self.assertTrue(is_link(link))
        self.assertFalse(os.path.islink(str(link)))  # not a symbolic link
        if hasattr(os.path, "isjunction"):
            self.assertTrue(os.path.isjunction(str(link)))
        self.assertTrue((link / "SKILL.md").is_file())


class ProjectMode(LinkerTestCase):
    def setUp(self):
        super().setUp()
        self.project = self.work / "app"
        self.project.mkdir()

    def assertPointsAtShared(self, project):
        self.assertTrue(is_link(project / ".claude" / "skills"))
        self.assertTrue(
            os.path.samefile(
                str(project / ".claude" / "skills"), str(project / ".agents" / "skills")
            )
        )

    def test_project_gets_a_shared_skills_folder_that_claude_code_reads(self):
        result = self.link("project", cwd=self.project)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.project / ".agents" / "skills").is_dir())
        self.assertPointsAtShared(self.project)
        skill = self.project / ".agents" / "skills" / "fresh"
        skill.mkdir()
        (skill / "SKILL.md").write_text("fresh\n", encoding="utf-8")
        seen = self.project / ".claude" / "skills" / "fresh" / "SKILL.md"
        self.assertEqual(seen.read_text(encoding="utf-8"), "fresh\n")

    def test_existing_shared_skills_are_kept(self):
        skill = self.project / ".agents" / "skills" / "present"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("present\n", encoding="utf-8")
        self.link("project", cwd=self.project)
        seen = self.project / ".claude" / "skills" / "present" / "SKILL.md"
        self.assertEqual(seen.read_text(encoding="utf-8"), "present\n")

    def test_running_it_again_changes_nothing(self):
        self.link("project", cwd=self.project)
        result = self.link("project", cwd=self.project)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Already linked", result.stdout)
        self.assertPointsAtShared(self.project)

    def test_project_with_private_skills_of_its_own_is_refused_and_untouched(self):
        skill = self.project / ".claude" / "skills" / "mine"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("mine\n", encoding="utf-8")
        result = self.link("project", cwd=self.project)
        self.assertEqual(result.returncode, 1)
        self.assertIn(".agents", result.stderr)
        self.assertFalse(is_link(self.project / ".claude" / "skills"))
        self.assertEqual((skill / "SKILL.md").read_text(encoding="utf-8"), "mine\n")

    def test_empty_private_skills_folder_is_replaced_by_the_link(self):
        (self.project / ".claude" / "skills").mkdir(parents=True)
        result = self.link("project", cwd=self.project)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertPointsAtShared(self.project)

    def test_home_folder_is_refused(self):
        result = self.link("project", cwd=self.home)
        self.assertEqual(result.returncode, 1)
        self.assertFalse((self.home / ".agents").exists())
        self.assertFalse(self.private.exists())

    @unittest.skipUnless(shutil.which("git"), "git is not installed")
    def test_inside_a_git_repository_the_repository_root_is_used(self):
        subprocess.run(
            ["git", "init", "-q", str(self.project)], check=True, capture_output=True, env=self.env()
        )
        inner = self.project / "src" / "deep"
        inner.mkdir(parents=True)
        result = self.link("project", cwd=inner)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertPointsAtShared(self.project)
        self.assertFalse((inner / ".agents").exists())


if __name__ == "__main__":
    unittest.main()
