"""Status line: fixed input gives the expected two rows of text."""
import json
import socket
import subprocess
import sys
import unittest

from support import REPO, TempHomeTestCase

STATUS_LINE = REPO / "statusline" / "status_line.py"

SEP = " \x1b[2m│\x1b[0m "
USER = "tester"
WHO = "\x1b[32m" + USER + "@" + socket.gethostname().split(".")[0] + "\x1b[0m:"


def where(folder, branch=None):
    """The location part of row one."""
    part = WHO + "\x1b[34m" + folder + "\x1b[0m"
    if branch:
        part += " \x1b[38;5;146m(" + branch + ")\x1b[0m"
    return part


def bar(filled, colour="32"):
    return ("\x1b[2m[\x1b[0m\x1b[" + colour + "m" + "█" * filled + "\x1b[0m\x1b[2m"
            + "░" * (20 - filled) + "]\x1b[0m")


def label(name, value):
    return "\x1b[38;5;108m" + name + "\x1b[0m \x1b[38;5;117m" + value + "\x1b[0m"
FULL_CONTEXT = {
    "used_percentage": 42.2,
    "context_window_size": 200000,
    "current_usage": {
        "input_tokens": 80000,
        "cache_creation_input_tokens": 4000,
        "cache_read_input_tokens": 400,
        "output_tokens": 9999,
    },
}


class StatusLineTestCase(TempHomeTestCase):
    def render(self, payload, cwd=None):
        """The status line for `payload`, as text."""
        stdin = payload if isinstance(payload, str) else json.dumps(payload)
        result = subprocess.run(
            [sys.executable, str(STATUS_LINE)],
            input=stdin.encode("utf-8"),
            capture_output=True,
            cwd=str(cwd or self.work),
            env=self.env(USER=USER, LOGNAME=USER, LNAME=USER, USERNAME=USER),
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        return result.stdout.decode("utf-8")

    def git(self, folder, *args):
        result = subprocess.run(
            ["git", "-C", str(folder), "-c", "user.name=Test", "-c", "user.email=test@example.com",
             "-c", "commit.gpgsign=false", *args],
            capture_output=True, text=True, env=self.env(), timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def repository(self, name="project", branch="main", commit=True):
        folder = self.work / name
        folder.mkdir()
        self.git(folder, "init", "-q")
        self.git(folder, "symbolic-ref", "HEAD", "refs/heads/" + branch)
        if commit:
            self.git(folder, "commit", "-q", "--allow-empty", "-m", "first")
        return folder

    def plain_folder(self, name="plain"):
        folder = self.work / name
        folder.mkdir()
        return folder

    def context(self, folder, **context_window):
        return {"cwd": str(folder), "context_window": context_window}


class InsideAGitRepository(StatusLineTestCase):
    def test_full_input_gives_two_rows(self):
        folder = self.repository()
        line = self.render({
            "workspace": {"current_dir": str(folder)},
            "cwd": str(self.plain_folder("elsewhere")),
            "model": {"display_name": "Opus 4.1"},
            "context_window": FULL_CONTEXT,
            "cost": {"total_cost_usd": 0.2849},
            "effort": {"level": "high"},
            "rate_limits": {"five_hour": {"used_percentage": 23.5}, "seven_day": {"used_percentage": 41.2}},
        })
        self.assertEqual(
            line,
            where("project", "main") + SEP + "\x1b[32mTokens:84k\x1b[0m " + bar(8) + " \x1b[32m42%/200k\x1b[0m\n"
            + "\x1b[38;5;208mOpus 4.1\x1b[0m" + SEP + label("5h", "24%") + SEP + label("7d", "41%")
            + SEP + label("session", "$0.28") + SEP + label("effort", "high"),
        )

    def test_untracked_file_marks_the_branch_dirty(self):
        folder = self.repository()
        (folder / "new.txt").write_text("x", encoding="utf-8")
        self.assertEqual(self.render({"cwd": str(folder)}), where("project", "main*"))

    def test_staged_change_marks_the_branch_dirty(self):
        folder = self.repository(branch="feature/x")
        (folder / "new.txt").write_text("x", encoding="utf-8")
        self.git(folder, "add", "new.txt")
        self.assertEqual(self.render({"cwd": str(folder)}), where("project", "feature/x*"))

    def test_subfolder_shows_its_own_name_and_the_branch(self):
        folder = self.repository()
        sub = folder / "with space"
        sub.mkdir()
        self.assertEqual(self.render({"cwd": str(sub)}), where("with space", "main"))

    def test_detached_head_shows_the_short_commit(self):
        folder = self.repository()
        self.git(folder, "checkout", "-q", "--detach")
        commit = self.git(folder, "rev-parse", "--short", "HEAD")
        self.assertEqual(self.render({"cwd": str(folder)}), where("project", commit))

    def test_repository_without_a_commit_shows_the_branch(self):
        folder = self.repository(branch="trunk", commit=False)
        self.assertEqual(self.render({"cwd": str(folder)}), where("project", "trunk"))

    def test_commits_ahead_and_behind_the_upstream_are_shown(self):
        upstream = self.repository("upstream")
        self.git(self.work, "clone", "-q", str(upstream), "project")
        folder = self.work / "project"
        self.git(upstream, "commit", "-q", "--allow-empty", "-m", "theirs")
        self.git(folder, "fetch", "-q")
        self.assertEqual(self.render({"cwd": str(folder)}), where("project", "main ↓1"))
        self.git(folder, "commit", "-q", "--allow-empty", "-m", "one")
        self.git(folder, "commit", "-q", "--allow-empty", "-m", "two")
        self.assertEqual(self.render({"cwd": str(folder)}), where("project", "main ↑2 ↓1"))


class OutsideAGitRepository(StatusLineTestCase):
    def test_no_branch_is_shown(self):
        folder = self.plain_folder()
        line = self.render({"cwd": str(folder), "model": {"display_name": "Sonnet"}})
        self.assertEqual(line, where("plain") + "\n\x1b[38;5;208mSonnet\x1b[0m")

    def test_home_folder_is_shown_as_tilde(self):
        self.assertEqual(self.render({"cwd": str(self.home)}), where("~"))

    def test_folder_that_does_not_exist_shows_its_name(self):
        self.assertEqual(self.render({"cwd": str(self.work / "gone")}), where("gone"))

    def test_output_has_no_trailing_newline(self):
        line = self.render({"cwd": str(self.plain_folder()), "model": {"display_name": "Sonnet"}})
        self.assertFalse(line.endswith("\n"))


class SecondRow(StatusLineTestCase):
    def row(self, **payload):
        payload["cwd"] = str(self.plain_folder())
        return self.render(payload).split("\n")[1]

    def test_a_million_token_window_is_named_after_the_model(self):
        self.assertEqual(
            self.row(model={"display_name": "Sonnet 4.6"}, context_window={"context_window_size": 1000000}),
            "\x1b[38;5;208mSonnet 4.6 (1M)\x1b[0m",
        )

    def test_a_model_name_that_says_1m_is_kept(self):
        self.assertEqual(
            self.row(model={"display_name": "Opus (1M context)"}, context_window={"context_window_size": 1000000}),
            "\x1b[38;5;208mOpus (1M context)\x1b[0m",
        )

    def test_spend_limit_in_dollars_comes_before_usage(self):
        self.assertEqual(
            self.row(rate_limits={
                "spend_limit": {"used_percentage": 62.8, "used_usd": 314.12, "limit_usd": 500},
                "five_hour": {"used_percentage": 5},
            }),
            label("spend", "$314/$500") + SEP + label("5h", "5%"),
        )

    def test_spend_limit_without_dollars_shows_its_share(self):
        self.assertEqual(self.row(rate_limits={"spend_limit": {"used_percentage": 62.8}}), label("spend", "63%"))

    def test_session_cost_and_effort_alone(self):
        self.assertEqual(
            self.row(cost={"total_cost_usd": 1081}, effort={"level": "xhigh"}),
            label("session", "$1081.00") + SEP + label("effort", "xhigh"),
        )


class MissingOptionalFields(StatusLineTestCase):
    def test_without_a_folder_the_one_it_runs_in_is_used(self):
        folder = self.plain_folder("started-here")
        self.assertEqual(self.render({}, cwd=folder), where("started-here"))

    def test_empty_input_still_gives_the_folder(self):
        folder = self.plain_folder("started-here")
        self.assertEqual(self.render("", cwd=folder), where("started-here"))

    def test_input_that_is_not_json_still_gives_the_folder(self):
        folder = self.plain_folder("started-here")
        self.assertEqual(self.render("{ not json", cwd=folder), where("started-here"))

    def test_cwd_is_used_when_the_workspace_has_no_folder(self):
        folder = self.plain_folder()
        self.assertEqual(self.render({"workspace": {}, "cwd": str(folder)}), where("plain"))

    def test_without_a_window_size_the_bar_and_percentage_are_shown(self):
        line = self.render(self.context(self.plain_folder(), used_percentage=12))
        self.assertEqual(line, where("plain") + SEP + bar(2) + " \x1b[32m12%\x1b[0m")

    def test_without_a_percentage_no_context_part_is_shown(self):
        line = self.render(self.context(self.plain_folder(), used_percentage=None, context_window_size=200000))
        self.assertEqual(line, where("plain"))

    def test_without_current_usage_tokens_come_from_the_percentage(self):
        line = self.render(self.context(self.plain_folder(), used_percentage=50.5, context_window_size=999))
        self.assertEqual(line, where("plain") + SEP + "\x1b[33mTokens:504\x1b[0m " + bar(10, "33") + " \x1b[33m50%/999\x1b[0m")

    def test_usage_fields_that_are_missing_count_as_zero(self):
        line = self.render(self.context(
            self.plain_folder(), used_percentage=0, context_window_size=200000,
            current_usage={"input_tokens": 950, "cache_read_input_tokens": None},
        ))
        self.assertEqual(line, where("plain") + SEP + "\x1b[32mTokens:950\x1b[0m " + bar(0) + " \x1b[32m0%/200k\x1b[0m")


class ContextPercentage(StatusLineTestCase):
    def test_colour_and_bar_by_threshold(self):
        expected = [
            (0.4, "32", 0, "0%"),
            (1, "32", 1, "1%"),  # any use shows at least one cell
            (49.4, "32", 10, "49%"),
            (49.5, "33", 10, "50%"),  # a half goes to the even neighbour
            (80, "33", 16, "80%"),
            (80.5, "33", 16, "80%"),
            (80.51, "31", 16, "81%"),
            (100, "31", 20, "100%"),
            (130, "31", 20, "130%"),
        ]
        for index, (value, colour, filled, shown) in enumerate(expected):
            with self.subTest(value=value):
                line = self.render(self.context(self.plain_folder("p%d" % index), used_percentage=value))
                self.assertEqual(line.split(SEP)[1], bar(filled, colour) + " \x1b[" + colour + "m" + shown + "\x1b[0m")


class TokenCounts(StatusLineTestCase):
    def test_thousands_and_millions_are_shortened(self):
        expected = [
            (0, "0"), (999, "999"), (1000, "1k"), (1499, "1k"), (1500, "2k"), (2500, "3k"),
            (84400, "84k"), (999499, "999k"), (999500, "1000k"), (1000000, "1M"),
            (1049999, "1M"), (1050000, "1.1M"), (1250000, "1.3M"), (123456789, "123.5M"),
        ]
        for index, (used, shown) in enumerate(expected):
            with self.subTest(used=used):
                line = self.render(self.context(
                    self.plain_folder("p%d" % index), used_percentage=10, context_window_size=1000000,
                    current_usage={"input_tokens": used},
                ))
                self.assertEqual(line.split(SEP)[1], "\x1b[32mTokens:" + shown + "\x1b[0m " + bar(2) + " \x1b[32m10%/1M\x1b[0m")


if __name__ == "__main__":
    unittest.main()
