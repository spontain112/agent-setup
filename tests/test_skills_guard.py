"""Skills guard: exit 0 allows the call, exit 2 blocks it with the
explanation on standard error."""
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from support import REPO, TempHomeTestCase, link_dir

GUARD = REPO / "hooks" / "skills_guard.py"

# The private skills folder of each agent, relative to the home folder.
PRIVATE_FOLDERS = {
    "Claude Code": (".claude", "skills"),
    "Codex": (".codex", "skills"),
    "pi": (".pi", "agent", "skills"),
    "omp": (".omp", "agent", "skills"),
    "omp, in a project": (".omp", "skills"),
    "Gemini": (".gemini", "config", "skills"),
    "Hermes": (".hermes", "skills"),
}


class GuardTestCase(TempHomeTestCase):
    guard = GUARD

    def claude_code(self, path, cwd=None):
        """A Claude Code Write call."""
        return self.guard_run(
            {"cwd": str(cwd or self.home), "tool_name": "Write",
             "tool_input": {"file_path": str(path), "content": "x"}}
        )

    def pi(self, path, cwd=None):
        """A pi write call."""
        return self.guard_run(
            {"cwd": str(cwd or self.home), "tool_input": {"path": str(path), "content": "x"}}
        )

    def codex(self, path, cwd=None):
        """A Codex apply_patch call that adds one file."""
        patch = "*** Begin Patch\n*** Add File: %s\n+x\n*** End Patch\n" % path
        return self.guard_run(
            {"cwd": str(cwd or self.home), "tool_name": "apply_patch",
             "tool_input": {"command": patch}}
        )

    def guard_run(self, payload, cwd=None):
        return self.run_python(self.guard, payload=payload, cwd=cwd)

    def assertAllowed(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")

    def assertBlocked(self, result, shared_folder=None):
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("Blocked", result.stderr)
        if shared_folder is not None:
            self.assertIn(shared_folder, result.stderr)


class PinnedBehaviour(GuardTestCase):
    """What the guard did before it was rewritten in Python."""

    def test_new_skill_in_home_private_folder_is_blocked_for_every_agent_folder(self):
        for agent, parts in PRIVATE_FOLDERS.items():
            with self.subTest(agent=agent):
                target = self.home.joinpath(*parts, "fresh", "SKILL.md")
                self.assertBlocked(self.claude_code(target))

    def test_claude_code_shape_is_recognised(self):
        target = self.home / ".claude" / "skills" / "fresh" / "SKILL.md"
        self.assertBlocked(self.claude_code(target))

    def test_pi_shape_is_recognised(self):
        target = self.home / ".claude" / "skills" / "fresh" / "SKILL.md"
        self.assertBlocked(self.pi(target))

    def test_codex_shape_is_recognised(self):
        target = self.home / ".claude" / "skills" / "fresh" / "SKILL.md"
        self.assertBlocked(self.codex(target))

    def test_codex_patch_that_only_updates_files_is_allowed(self):
        target = self.home / ".claude" / "skills" / "fresh" / "SKILL.md"
        patch = "*** Begin Patch\n*** Update File: %s\n@@\n-a\n+b\n*** End Patch\n" % target
        self.assertAllowed(
            self.guard_run({"cwd": str(self.home), "tool_input": {"command": patch}})
        )

    def test_block_message_names_the_shared_folder_to_use(self):
        target = self.home / ".claude" / "skills" / "fresh" / "SKILL.md"
        result = self.claude_code(target)
        self.assertBlocked(result, shared_folder="~/.agents/skills/fresh")

    def test_relative_path_is_resolved_against_the_working_directory(self):
        result = self.claude_code(
            os.path.join(".claude", "skills", "fresh", "SKILL.md"), cwd=self.home
        )
        self.assertBlocked(result)

    def test_tilde_path_is_resolved_against_the_home_folder(self):
        self.assertBlocked(self.claude_code("~/.claude/skills/fresh/SKILL.md", cwd=self.work))

    def test_working_directory_defaults_to_the_process_working_directory(self):
        payload = {"tool_input": {"file_path": os.path.join(".claude", "skills", "fresh", "SKILL.md")}}
        self.assertBlocked(self.guard_run(payload, cwd=self.home))

    def test_existing_skill_may_be_edited(self):
        skill = self.home / ".claude" / "skills" / "present"
        skill.mkdir(parents=True)
        self.assertAllowed(self.claude_code(skill / "SKILL.md"))
        self.assertAllowed(self.claude_code(skill / "references" / "new.md"))

    def test_agent_managed_folders_are_exempt(self):
        for name in ("synced", ".trash", ".system"):
            with self.subTest(folder=name):
                target = self.home / ".codex" / "skills" / name / "thing" / "SKILL.md"
                self.assertAllowed(self.claude_code(target))

    def test_file_directly_in_the_private_folder_is_allowed(self):
        self.assertAllowed(self.claude_code(self.home / ".claude" / "skills" / "README.md"))

    def test_shared_skills_folder_is_allowed(self):
        self.assertAllowed(self.claude_code(self.home / ".agents" / "skills" / "fresh" / "SKILL.md"))

    def test_unrelated_file_is_allowed(self):
        self.assertAllowed(self.claude_code(self.home / "notes" / "skills" / "fresh" / "a.md"))

    def test_private_folder_linked_to_the_shared_folder_is_allowed(self):
        shared = self.home / ".agents" / "skills"
        shared.mkdir(parents=True)
        (self.home / ".claude").mkdir()
        link_dir(self.home / ".claude" / "skills", shared)
        self.assertAllowed(self.claude_code(self.home / ".claude" / "skills" / "fresh" / "SKILL.md"))

    def test_malformed_input_is_allowed(self):
        inputs = {
            "empty": "",
            "not JSON": "{not json",
            "not an object": "[1, 2]",
            "no tool input": "{}",
            "tool input not an object": '{"tool_input": "x"}',
            "path not a string": '{"tool_input": {"file_path": 7}}',
            "null fields": '{"cwd": null, "tool_input": {"file_path": null, "command": null}}',
        }
        for label, text in inputs.items():
            with self.subTest(input=label):
                self.assertAllowed(self.guard_run(text))


class ProjectRule(GuardTestCase):
    """In a project the guard acts only when that project already has a
    shared skills folder."""

    def project(self, under, shared):
        project = under / "projects" / "app"
        project.mkdir(parents=True)
        if shared:
            (project / ".agents" / "skills").mkdir(parents=True)
        return project

    def test_project_with_a_shared_skills_folder_is_guarded(self):
        for label, under in (("outside home", self.work), ("under home", self.home)):
            with self.subTest(project=label):
                project = self.project(under, shared=True)
                result = self.claude_code(
                    project / ".claude" / "skills" / "fresh" / "SKILL.md", cwd=project
                )
                self.assertBlocked(
                    result, shared_folder=str(project / ".agents" / "skills" / "fresh")
                )

    def test_block_in_a_project_names_the_command_that_shares_skills_with_claude_code(self):
        project = self.project(self.work, shared=True)
        result = self.claude_code(
            project / ".claude" / "skills" / "fresh" / "SKILL.md", cwd=project
        )
        self.assertBlocked(result)
        self.assertIn("skills_link.py project", result.stderr)

    def test_block_message_names_nothing_found_from_the_guards_own_location(self):
        project = self.project(self.work, shared=True)
        result = self.claude_code(
            project / ".claude" / "skills" / "fresh" / "SKILL.md", cwd=project
        )
        self.assertBlocked(result)
        self.assertNotIn(str(REPO), result.stderr)

    def test_codex_patch_that_moves_a_file_into_a_new_private_skill_is_blocked(self):
        patch = (
            "*** Begin Patch\n*** Update File: notes.md\n*** Move to: %s\n@@\n-a\n+b\n*** End Patch\n"
            % (self.home / ".codex" / "skills" / "fresh" / "SKILL.md")
        )
        result = self.guard_run(
            {"cwd": str(self.home), "tool_name": "apply_patch", "tool_input": {"command": patch}}
        )
        self.assertBlocked(result)

    def test_block_under_the_home_folder_does_not_name_that_command(self):
        result = self.claude_code(self.home / ".claude" / "skills" / "fresh" / "SKILL.md")
        self.assertBlocked(result)
        self.assertNotIn("skills_link.py", result.stderr)

    def test_project_without_a_shared_skills_folder_is_left_alone(self):
        for label, under in (("outside home", self.work), ("under home", self.home)):
            with self.subTest(project=label):
                project = self.project(under, shared=False)
                self.assertAllowed(
                    self.claude_code(project / ".claude" / "skills" / "fresh" / "SKILL.md", cwd=project)
                )

    def test_every_agent_shape_and_folder_is_guarded_in_a_project(self):
        project = self.project(self.work, shared=True)
        self.assertBlocked(self.pi(project / ".pi" / "agent" / "skills" / "fresh" / "SKILL.md", cwd=project))
        self.assertBlocked(self.codex(os.path.join(".codex", "skills", "fresh", "SKILL.md"), cwd=project))

    def test_existing_project_skill_may_be_edited(self):
        project = self.project(self.work, shared=True)
        skill = project / ".claude" / "skills" / "present"
        skill.mkdir(parents=True)
        self.assertAllowed(self.claude_code(skill / "SKILL.md", cwd=project))

    def test_project_private_folder_linked_to_the_shared_folder_is_allowed(self):
        project = self.project(self.work, shared=True)
        (project / ".claude").mkdir()
        link_dir(project / ".claude" / "skills", project / ".agents" / "skills")
        self.assertAllowed(
            self.claude_code(project / ".claude" / "skills" / "fresh" / "SKILL.md", cwd=project)
        )

    def test_home_is_always_guarded_even_without_a_shared_skills_folder(self):
        self.assertFalse((self.home / ".agents").exists())
        target = self.home / ".pi" / "agent" / "skills" / "fresh" / "SKILL.md"
        self.assertBlocked(self.pi(target), shared_folder="~/.agents/skills/fresh")


class PathComparison(GuardTestCase):
    """The guard is not bypassed by separators or letter case."""

    def test_private_folder_in_different_letter_case_is_blocked(self):
        target = self.home / ".Claude" / "Skills" / "fresh" / "SKILL.md"
        self.assertBlocked(self.claude_code(target))

    def test_path_with_dot_segments_is_blocked(self):
        target = os.path.join(str(self.home), "notes", "..", ".claude", "skills", "fresh", "SKILL.md")
        self.assertBlocked(self.claude_code(target))

    @unittest.skipUnless(os.name == "nt", "separators are only interchangeable on Windows")
    def test_windows_forward_slashes_and_drive_letter_case_are_blocked(self):
        target = str(self.home / ".claude" / "skills" / "fresh" / "SKILL.md")
        self.assertBlocked(self.claude_code(target.replace("\\", "/")))
        self.assertBlocked(self.claude_code(target.swapcase()))
        self.assertBlocked(self.pi("~/.claude/skills/fresh/SKILL.md", cwd=self.work))


class Relocatable(GuardTestCase):
    """The guard is one file that runs from any folder it is copied to."""

    def setUp(self):
        super().setUp()
        elsewhere = Path(tempfile.mkdtemp(prefix="agent-setup-copy-"))
        self.addCleanup(shutil.rmtree, str(elsewhere), ignore_errors=True)
        self.guard = Path(shutil.copy(str(GUARD), str(elsewhere / "guard-copy.py")))

    def test_copied_guard_without_the_linker_next_to_it_still_names_the_command(self):
        project = self.work / "app"
        (project / ".agents" / "skills").mkdir(parents=True)
        result = self.claude_code(
            project / ".claude" / "skills" / "fresh" / "SKILL.md", cwd=project
        )
        self.assertBlocked(result)
        self.assertIn("skills_link.py project", result.stderr)

    def test_copied_guard_blocks_and_allows(self):
        self.assertBlocked(self.claude_code(self.home / ".claude" / "skills" / "fresh" / "SKILL.md"))
        self.assertAllowed(self.claude_code(self.home / "notes.md"))

    def test_copied_guard_runs_without_site_packages(self):
        target = self.home / ".claude" / "skills" / "fresh" / "SKILL.md"
        payload = {"cwd": str(self.home), "tool_input": {"file_path": str(target)}}
        import sys

        result = self.run_program([sys.executable, "-S", "-E", self.guard], payload)
        self.assertBlocked(result)


if __name__ == "__main__":
    unittest.main()
