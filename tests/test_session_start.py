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


# What each agent sends when a session starts (the fields that matter).
CLAUDE = {"session_id": "s-1", "hook_event_name": "SessionStart", "source": "startup", "cwd": None}
CODEX = {"session_id": "s-1", "hook_event_name": "SessionStart", "source": "startup", "cwd": None,
         "model": "gpt", "transcript_path": None}
AGY = {"conversationId": "s-1", "cwd": None, "workspacePaths": []}


class Context(SessionStartTestCase):
    """Context tasks: with the owner's opt-in, what they print reaches the
    agent, wrapped in the shape that agent reads."""

    def setUp(self):
        super().setUp()
        self.settings = self.home / ".config" / "agent-setup" / "settings.json"
        self.opt_in(True)

    def opt_in(self, on):
        self.settings.parent.mkdir(parents=True, exist_ok=True)
        self.settings.write_text(json.dumps({"session_context": on}), encoding="utf-8")

    def copied_with(self, **tasks):
        """session_start.py copied next to stand-ins for its tasks; a task
        left out is missing."""
        folder = self.work / "copied-hooks"
        folder.mkdir(exist_ok=True)
        shutil.copy(str(SESSION_START), str(folder / "session_start.py"))
        for name, source in tasks.items():
            (folder / (name + ".py")).write_text(source, encoding="utf-8")
        return folder / "session_start.py"

    ECHO = (
        "import json, os, sys\n"
        "data = json.loads(sys.stdin.buffer.read().decode('utf-8'))\n"
        "sys.stdout.reconfigure(encoding='utf-8')\n"
        "print('session=%s cwd=%s prompt=%s' % (data['session_id'], data['cwd'],"
        " os.environ.get('GIT_TERMINAL_PROMPT')))\n"
    )

    def payload(self, shape):
        data = dict(shape, cwd=str(self.work))
        if "workspacePaths" in data:
            data["workspacePaths"] = [str(self.work)]
        return data

    def start(self, payload, program=None, **env):
        result = subprocess.run(
            [sys.executable, str(program or self.copied_with(context_agents=self.ECHO))],
            input=payload if isinstance(payload, str) else json.dumps(payload),
            capture_output=True, text=True, cwd=str(self.home), timeout=60, env=self.env(**env),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        return result.stdout

    def test_claude_code_and_codex_read_additional_context(self):
        for shape in (CLAUDE, CODEX):
            out = json.loads(self.start(self.payload(shape)))
            self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "SessionStart")
            self.assertEqual(out["hookSpecificOutput"]["additionalContext"],
                             "session=s-1 cwd=%s prompt=0" % self.work)

    def test_agy_reads_a_system_message(self):
        out = json.loads(self.start(self.payload(AGY)))
        self.assertEqual(list(out), ["injectSteps"])
        self.assertEqual(out["injectSteps"][0]["systemMessage"]["systemMessage"],
                         "session=s-1 cwd=%s prompt=0" % self.work)

    def test_agy_without_cwd_uses_its_first_workspace(self):
        payload = self.payload(AGY)
        del payload["cwd"]
        out = json.loads(self.start(payload))
        self.assertIn("cwd=%s" % self.work, out["injectSteps"][0]["systemMessage"]["systemMessage"])

    def test_tasks_are_joined_in_order(self):
        program = self.copied_with(context_agents="print('agents')\n", context_worktrees="print('trees')\n")
        out = json.loads(self.start(self.payload(CLAUDE), program))
        self.assertEqual(out["hookSpecificOutput"]["additionalContext"], "agents\n\ntrees")

    def test_no_context_prints_nothing(self):
        program = self.copied_with(context_agents="", context_worktrees="print('   ')\n")
        self.assertEqual(self.start(self.payload(CLAUDE), program), "")

    def test_off_without_the_owners_opt_in(self):
        self.opt_in(False)
        self.assertEqual(self.start(self.payload(CLAUDE)), "")
        self.settings.unlink()
        self.assertEqual(self.start(self.payload(CLAUDE)), "")
        self.settings.write_text("{ not json", encoding="utf-8")
        self.assertEqual(self.start(self.payload(CLAUDE)), "")

    def test_input_of_no_known_agent_gets_no_context(self):
        # pi gives no input at all; it discards the output anyway.
        for payload in ("", "{ not json", "[]", {"cwd": str(self.work)}):
            self.assertEqual(self.start(payload), "")

    def test_silent_task_output_is_not_context(self):
        program = self.copied_with(skills_link="print('linked research')\n", context_agents="print('agents')\n")
        out = json.loads(self.start(self.payload(CLAUDE), program))
        self.assertEqual(out["hookSpecificOutput"]["additionalContext"], "agents")

    def test_a_failing_context_task_is_left_out(self):
        program = self.copied_with(context_agents="import sys\nprint('half')\nsys.exit(1)\n",
                                   context_worktrees="print('trees')\n")
        out = json.loads(self.start(self.payload(CLAUDE), program))
        self.assertEqual(out["hookSpecificOutput"]["additionalContext"], "trees")

    def test_a_slow_context_task_is_cut_off_and_the_rest_kept(self):
        started_marker = self.work / "grandchild-started"
        survived_marker = self.work / "grandchild-survived"
        grandchild = (
            "import sys, time\n"
            "open(sys.argv[1], 'w').close()\n"
            "time.sleep(4)\n"
            "open(sys.argv[2], 'w').close()\n"
        )
        (self.work / "grandchild.py").write_text(grandchild, encoding="utf-8")
        slow = (
            "import subprocess, sys, time\n"
            "subprocess.Popen([sys.executable, %r, %r, %r])\n"
            "time.sleep(60)\nprint('late')\n"
            % (str(self.work / "grandchild.py"), str(started_marker), str(survived_marker))
        )
        program = self.copied_with(context_agents=slow, context_worktrees="print('trees')\n")
        started = time.time()
        out = json.loads(self.start(self.payload(CLAUDE), program, AGENT_SETUP_CONTEXT_TIMEOUT="2"))
        self.assertLess(time.time() - started, 10)
        self.assertEqual(out["hookSpecificOutput"]["additionalContext"], "trees")
        self.assertTrue(started_marker.exists(), "the task's child process never started")
        time.sleep(5)
        self.assertFalse(survived_marker.exists(), "the task's own child process was not stopped")

    def test_the_context_deadline_holds_while_silent_tasks_run_long(self):
        program = self.copied_with(
            skills_link="import time\ntime.sleep(4)\n",
            context_agents="import time\ntime.sleep(2)\nprint('late')\n",
            context_worktrees="print('trees')\n",
        )
        out = json.loads(self.start(self.payload(CLAUDE), program, AGENT_SETUP_CONTEXT_TIMEOUT="1"))
        self.assertEqual(out["hookSpecificOutput"]["additionalContext"], "trees")

    def held_open(self, program):
        """Run `program` with standard input left open, as a careless
        caller might; return its exit status and the seconds it took."""
        started = time.time()
        process = subprocess.Popen(
            [sys.executable, str(program)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, cwd=str(self.home),
            env=self.env(AGENT_SETUP_SESSION_START_TIMEOUT="6"),
        )
        try:
            process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
            self.fail("session start waited for its input to close")
        finally:
            process.stdin.close()
            process.stdout.close()
            process.stderr.close()
        return process.returncode, time.time() - started

    def test_input_left_open_does_not_stall_it(self):
        marker = self.work / "linked"
        program = self.copied_with(skills_link="open(%r, 'w').close()\n" % str(marker),
                                   context_agents=self.ECHO)
        for on in (False, True):
            self.opt_in(on)
            status, took = self.held_open(program)
            self.assertEqual(status, 0)
            self.assertLess(took, 15)
            self.assertTrue(marker.exists())
            marker.unlink()

    def test_input_is_read_as_utf8_whatever_the_console_uses(self):
        folder = self.work / "pro jekt \u00fc"
        folder.mkdir()
        payload = json.dumps(dict(CLAUDE, cwd=str(folder)), ensure_ascii=False).encode("utf-8")
        program = self.copied_with(context_agents=self.ECHO)
        result = subprocess.run(
            [sys.executable, str(program)], input=payload, capture_output=True, cwd=str(self.home),
            timeout=60, env=self.env(PYTHONIOENCODING="cp1252"),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        out = json.loads(result.stdout.decode("utf-8"))
        self.assertIn("cwd=%s " % folder, out["hookSpecificOutput"]["additionalContext"])

    def test_context_is_capped(self):
        program = self.copied_with(context_agents="print('x' * 100000)\n")
        out = json.loads(self.start(self.payload(CLAUDE), program))
        self.assertLess(len(out["hookSpecificOutput"]["additionalContext"]), 10000)
