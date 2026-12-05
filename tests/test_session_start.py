"""Session start: the one program every agent runs when a session starts.
It is silent, time-bounded and always exits 0."""
import json
import shutil
import subprocess
import sys
import time

from support import REPO, TempHomeTestCase

SESSION_START = REPO / "hooks" / "session_start.py"

# What Claude Code sends on standard input when a session starts.
PAYLOAD = {"session_id": "abc", "hook_event_name": "SessionStart", "source": "startup"}


class SessionStartTestCase(TempHomeTestCase):
    def assertSilentSuccess(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout + result.stderr, "")

    def copied(self, linker_source=None):
        """A copy of session_start.py in a folder of its own, next to a
        stand-in for the skill linker when `linker_source` is given."""
        folder = self.work / "copied-hooks"
        folder.mkdir()
        shutil.copy(str(SESSION_START), str(folder / "session_start.py"))
        if linker_source is not None:
            (folder / "skills_link.py").write_text(linker_source, encoding="utf-8")
        return folder / "session_start.py"


class SessionStart(SessionStartTestCase):
    def test_a_shared_skill_shows_up_in_claude_code(self):
        (self.home / ".claude").mkdir()
        skill = self.home / ".agents" / "skills" / "research"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("research\n", encoding="utf-8")
        self.assertSilentSuccess(self.run_python(SESSION_START, payload=PAYLOAD))
        seen = self.home / ".claude" / "skills" / "research" / "SKILL.md"
        self.assertEqual(seen.read_text(encoding="utf-8"), "research\n")

    def test_nothing_to_do_is_a_silent_success(self):
        self.assertSilentSuccess(self.run_python(SESSION_START, payload=PAYLOAD))
        self.assertEqual(list(self.home.iterdir()), [])

    def test_input_it_cannot_read_is_a_silent_success(self):
        self.assertSilentSuccess(self.run_python(SESSION_START, payload="{ not json"))

    def test_a_failing_task_is_a_silent_success(self):
        program = self.copied(
            "import sys\nprint('noise')\nsys.stderr.write('more noise')\nsys.exit(3)\n"
        )
        self.assertSilentSuccess(self.run_python(program, payload=PAYLOAD))

    def test_a_missing_task_is_a_silent_success(self):
        self.assertSilentSuccess(self.run_python(self.copied(), payload=PAYLOAD))

    def test_a_task_that_hangs_is_cut_off(self):
        program = self.copied("import time\ntime.sleep(120)\n")
        started = time.time()
        result = subprocess.run(
            [sys.executable, str(program)], input=json.dumps(PAYLOAD), capture_output=True,
            text=True, cwd=str(self.home), timeout=60,
            env=self.env(AGENT_SETUP_SESSION_START_TIMEOUT="1"),
        )
        self.assertSilentSuccess(result)
        self.assertLess(time.time() - started, 30)
