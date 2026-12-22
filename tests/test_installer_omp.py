"""omp adapter: the installer puts files in omp's extensions folder that load
the extensions in the clone, and those hand omp's events to the hooks. omp
itself is replaced by tests/omp_driver.mjs, run with node; the tests that
need it are skipped where node cannot do that."""
import json
import sys
import time
import unittest

from support import REPO
from test_installer import InstallerTestCase
from test_installer_pi import node

DRIVER = REPO / "tests" / "omp_driver.mjs"
ADAPTERS = REPO / "adapters" / "omp"
GUARD = "agent-setup-skills-guard.ts"
SESSION_START = "agent-setup-session-start.ts"
CONTEXT_STATUS = "agent-setup-context-status.ts"
COMMAND_GUARD = "agent-setup-command-guard.ts"
PROMPT = ["before_agent_start", {"reason": "prompt"}]
ACCEPTED = ["agent_start", {}]
START = ["session_start", {}]


class OmpTestCase(InstallerTestCase):
    def setUp(self):
        super().setUp()
        self.omp = self.home / ".omp" / "agent"
        self.extensions = self.omp / "extensions"
        self.hooks = self.work / "hooks"  # stand-in hooks

    def fire(self, file, *events, **options):
        """What the handlers of `file` return, per event."""
        return self.drive(file, *events, **options)["results"]

    def drive(self, file, *events, config=None, kind="main"):
        if not node():
            self.skipTest("node is not available or cannot load .ts files")
        result = self.run_program(
            [node(), DRIVER, file, "-" if config is None else json.dumps(config),
             json.dumps(events), self.work, kind]
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return json.loads(result.stdout.strip().splitlines()[-1])

    def stand_in_hook(self, name, body):
        self.hooks.mkdir(exist_ok=True)
        (self.hooks / name).write_text(body, encoding="utf-8")

    def config(self, **extra):
        return dict({"python": sys.executable, "hooks": str(self.hooks)}, **extra)


class Install(OmpTestCase):
    def test_omp_present_gets_the_extensions(self):
        self.omp.mkdir(parents=True)
        self.run_install("--apply")
        self.assertEqual(
            sorted(p.name for p in self.extensions.iterdir()),
            sorted([GUARD, SESSION_START, CONTEXT_STATUS, COMMAND_GUARD]),
        )

    def test_omp_absent_gets_nothing_and_is_reported(self):
        result = self.run_install("--apply")
        self.assertFalse((self.home / ".omp").exists())
        self.assertIn("omp: not installed", result.stdout.partition("Inactive:")[2])

    def test_second_apply_is_a_no_op(self):
        self.omp.mkdir(parents=True)
        self.run_install("--apply")
        before = self.snapshot()
        self.assertIn("Nothing to change", self.run_install("--apply").stdout)
        self.assertEqual(self.snapshot(), before)

    def test_dry_run_changes_nothing(self):
        self.omp.mkdir(parents=True)
        result = self.run_install()
        self.assertFalse(self.extensions.exists())
        self.assertIn(GUARD, result.stdout)

    def test_other_extensions_are_left_alone(self):
        self.extensions.mkdir(parents=True)
        other = self.extensions / "skills-guard.ts"
        other.write_text("export default function (omp) {}\n", encoding="utf-8")
        self.run_install("--apply")
        self.assertEqual(other.read_text(encoding="utf-8"), "export default function (omp) {}\n")


class Guard(OmpTestCase):
    """The installed skills guard, with the real hook."""

    def setUp(self):
        super().setUp()
        self.omp.mkdir(parents=True)
        self.run_install("--apply")
        self.new_skill = str(self.omp / "skills" / "fresh" / "SKILL.md")

    def call(self, tool, tool_input):
        ((result,),) = self.fire(self.extensions / GUARD, ["tool_call", {"toolName": tool, "input": tool_input}])
        return result

    def patch(self, line, body="+x"):
        return {"input": "*** Begin Patch\n%s\n%s\n*** End Patch\n" % (line, body)}

    def test_every_way_to_create_a_file_is_checked(self):
        calls = {
            "write": ("write", {"path": self.new_skill, "content": "x"}),
            "edit, patch format": ("edit", {"path": self.new_skill, "edits": [{"op": "create", "diff": "x"}]}),
            "edit, apply_patch format": ("edit", self.patch("*** Add File: " + self.new_skill)),
            "apply_patch": ("apply_patch", self.patch("*** Add File: " + self.new_skill)),
        }
        for name, call in calls.items():
            with self.subTest(name):
                result = self.call(*call)
                self.assertIs(result["block"], True)
                self.assertIn("~/.agents/skills/fresh", result["reason"])

    def test_ordinary_calls_are_allowed(self):
        calls = {
            "write": ("write", {"path": "notes.md", "content": "x"}),
            "read": ("read", {"path": self.new_skill}),
            "bash": ("bash", {"command": "*** Add File: " + self.new_skill}),
            "patch": ("edit", self.patch("*** Add File: notes.md")),
            "no input": ("write", None),
        }
        for name, call in calls.items():
            with self.subTest(name):
                self.assertIsNone(self.call(*call))

    def test_text_about_a_patch_is_not_taken_for_one(self):
        # The default edit format carries raw source lines, this repo's tests included.
        text = "@@:open notes.md\n@@:find\nold\n@@:rep\n*** Add File: %s\n" % self.new_skill
        self.assertIsNone(self.call("edit", {"input": text}))


class CommandGuard(OmpTestCase):
    """The installed command guard, with the real hook."""

    PUSH = {"command": "git push"}

    def setUp(self):
        super().setUp()
        self.omp.mkdir(parents=True)
        self.run_install("--apply")

    def calls(self, *calls, file=None, config=None):
        """What omp gets back per call, and the questions the owner got.
        Each call is (tool, input, more fields of the event)."""
        events = [["tool_call", dict({"toolName": tool, "input": given}, **more)] for tool, given, more in calls]
        driven = self.drive(file or self.extensions / COMMAND_GUARD, *events, config=config)
        return [result for (result,) in driven["results"]], [title for title, _ in driven["questions"]]

    def test_a_yes_runs_the_call(self):
        (result,), (question,) = self.calls(("bash", self.PUSH, {"answer": "Yes"}))
        self.assertNotIn("block", result)
        self.assertIn("said yes", result["additionalContext"])
        self.assertIn("pushes to a remote: git push", question)

    def test_a_no_or_no_answer_blocks_it(self):
        for answer in ("No", "dismissed"):
            with self.subTest(answer):
                (result,), _ = self.calls(("bash", self.PUSH, {"answer": answer}))
                self.assertIs(result["block"], True)
                self.assertIn("said no", result["reason"])

    def test_no_is_the_first_choice(self):
        event = ["tool_call", {"toolName": "bash", "input": self.PUSH, "answer": "No"}]
        ((_, options),) = self.drive(self.extensions / COMMAND_GUARD, event)["questions"]
        self.assertTrue(options[0].startswith("No"))

    def test_with_nobody_to_ask_it_is_blocked(self):
        (result,), questions = self.calls(("bash", self.PUSH, {}))
        self.assertIs(result["block"], True)
        self.assertIn("nobody can be asked", result["reason"])
        self.assertEqual(questions, [])

    def test_eval_and_the_github_tool_are_checked(self):
        calls = [
            ("eval", {"language": "py", "code": "sh('git push')"}, {}),
            ("eval", {"language": "js", "code": "// it's\nawait sh`git push`"}, {}),
            ("github", {"op": "pr_push"}, {}),
        ]
        results, _ = self.calls(*calls)
        self.assertEqual([result["block"] for result in results], [True] * 3)

    def test_ordinary_calls_are_not_asked_about(self):
        calls = [
            ("bash", {"command": "git status"}, {}),
            ("bash", None, {}),
            ("eval", {"language": "py", "code": "print(1)"}, {}),
            ("write", {"path": "x.sh", "content": "git push"}, {}),
            ("github", {"op": "pr_create"}, {}),
        ]
        self.assertEqual(self.calls(*calls), ([None] * 5, []))

    def test_a_cell_the_owner_approved_is_not_asked_about_again(self):
        cell = ("eval", {"language": "py", "code": "await tool.bash({'command': 'git push'})"},
                {"toolCallId": "cell", "answer": "Yes"})
        inner = {"parentToolCallId": "cell", "answer": "No"}
        results, questions = self.calls(cell, ("bash", self.PUSH, inner), ("bash", {"command": "rm -rf x"}, inner))
        self.assertNotIn("block", results[0])
        self.assertIsNone(results[1])
        self.assertIs(results[2]["block"], True)  # the cell's code did not show this one
        self.assertEqual(len(questions), 2)

    def test_a_guard_that_cannot_run_lets_the_call_through(self):
        adapter = ADAPTERS / "command-guard.ts"
        for config in (self.config(), self.config(python=str(self.work / "no-such-python")), {"python": None}):
            with self.subTest(config=config):
                self.assertEqual(self.calls(("bash", self.PUSH, {}), file=adapter, config=config)[0], [None])
        self.stand_in_hook("command_guard.py", "import time\ntime.sleep(30)\n")
        slow = self.config(timeout=500)
        self.assertEqual(self.calls(("bash", self.PUSH, {}), file=adapter, config=slow)[0], [None])


class SessionStart(OmpTestCase):
    """The session-start adapter with a stand-in for session_start.py."""

    # Says what it was given, in the shape session_start.py prints.
    ECHO = (
        "import json, sys\n"
        "data = json.load(sys.stdin)\n"
        "text = 'session=%s cwd=%s' % (data['session_id'], data['cwd'])\n"
        "print(json.dumps({'hookSpecificOutput': {'additionalContext': text}}))\n"
    )

    def session(self, *events, config=None, **options):
        return self.fire(ADAPTERS / "session-start.ts", *events, config=config or self.config(), **options)

    def test_the_context_comes_with_the_first_prompt_only(self):
        self.stand_in_hook("session_start.py", self.ECHO)
        _, first, _, second = self.session(START, PROMPT, ACCEPTED, PROMPT)
        message = first[0]["message"]
        self.assertEqual(message["content"], "session=s-1 cwd=%s" % self.work)
        self.assertIs(message["display"], False)
        self.assertEqual(second, [None])

    def test_a_prompt_omp_prepares_again_still_gets_the_context(self):
        self.stand_in_hook("session_start.py", self.ECHO)
        _, first, again = self.session(START, PROMPT, PROMPT)
        self.assertIsNotNone(first[0])
        self.assertEqual(again, first)

    def test_a_switched_or_cleared_session_gets_it_again(self):
        self.stand_in_hook("session_start.py", self.ECHO)
        for event in ("session_switch", "session_clear"):
            with self.subTest(event):
                results = self.session(START, PROMPT, ACCEPTED, [event, {}], PROMPT)
                self.assertIn("session=s-1", results[-1][0]["message"]["content"])

    def test_a_subagent_runs_nothing(self):
        ran = self.work / "ran"
        self.stand_in_hook("session_start.py", "open(%r, 'w').close()\n" % str(ran) + self.ECHO)
        self.assertEqual(self.session(START, PROMPT, kind="sub"), [[None], [None]])
        self.assertFalse(ran.exists())

    def test_session_start_is_not_held_up(self):
        self.stand_in_hook("session_start.py", "import time\ntime.sleep(30)\n")
        started = time.time()
        # The program is cut off, and the prompt goes on without context.
        self.assertEqual(self.session(START, PROMPT, config=self.config(timeout=500)), [[None], [None]])
        self.assertLess(time.time() - started, 15)

    def test_a_program_that_gives_no_context_changes_nothing(self):
        for body in ("", "print('not json')\n", "print('[]')\n", "print('{\"hookSpecificOutput\": {\"additionalContext\": 1}}')\n",
                     "raise SystemExit(3)\n"):
            with self.subTest(body):
                self.stand_in_hook("session_start.py", body)
                self.assertEqual(self.session(START, PROMPT), [[None], [None]])

    def test_a_missing_interpreter_program_or_configuration_changes_nothing(self):
        missing = self.config(python=str(self.work / "no-such-python"))
        for config in (missing, self.config(), {"python": None}):
            with self.subTest(config=config):
                self.assertEqual(self.session(START, PROMPT, config=config), [[None], [None]])

    def test_the_installed_extension_runs_the_silent_tasks(self):
        self.omp.mkdir(parents=True)
        self.claude.mkdir()
        skill = self.home / ".agents" / "skills" / "shared-skill"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("shared\n", encoding="utf-8")
        self.run_install("--apply")
        self.assertEqual(self.fire(self.extensions / SESSION_START, START, PROMPT), [[None], [None]])
        self.assertTrue((self.claude / "skills" / "shared-skill" / "SKILL.md").is_file())


class ContextStatus(OmpTestCase):
    """The context window in numbers, as the installed extension sets it."""

    def setUp(self):
        super().setUp()
        self.omp.mkdir(parents=True)
        self.run_install("--apply")

    def shown(self, *events, **options):
        """The texts set for `events`, each (event name, tokens, window size)."""
        fired = [[name, {"usage": {"tokens": tokens, "contextWindow": size}}] for name, tokens, size in events]
        statuses = self.drive(self.extensions / CONTEXT_STATUS, *fired, **options)["statuses"]
        self.assertLessEqual({key for key, _ in statuses}, {"context"})
        return [text for _, text in statuses]

    def test_share_tokens_and_window_size(self):
        cases = {
            (0, 200000): "0% 0/200k",
            (950, 200000): "0% 950/200k",
            (84200, 200000): "42% 84k/200k",
            (321000, 1000000): "32% 321k/1M",
            (999700, 1000000): "100% 1M/1M",
            (1250000, 2000000): "63% 1.3M/2M",
        }
        self.assertEqual(self.shown(*[("turn_end", *case) for case in cases]), list(cases.values()))

    def test_it_follows_everything_that_changes_the_context(self):
        for event in ("session_start", "turn_end", "session_compact", "session_clear", "session_switch"):
            with self.subTest(event):
                self.assertEqual(self.shown((event, 84000, 200000)), ["42% 84k/200k"])

    def test_it_is_cleared_when_the_usage_is_not_known(self):
        self.assertEqual(self.shown(("session_compact", None, 200000), ("turn_end", 5, 0)), [None, None])
        unknown = self.drive(self.extensions / CONTEXT_STATUS, ["session_start", {}])
        self.assertEqual(unknown["statuses"], [["context", None]])

    def test_a_subagent_does_not_change_it(self):
        self.assertEqual(self.shown(("turn_end", 84000, 200000), kind="sub"), [])


if __name__ == "__main__":
    unittest.main()
