"""Status line: fixed input gives the expected text. The expected strings
were taken from the bash and jq status line this program replaces."""
import json
import subprocess
import sys
import unittest

from support import REPO, TempHomeTestCase

STATUS_LINE = REPO / "statusline" / "status_line.py"

SEP = " \x1b[2m│\x1b[0m "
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
            env=self.env(),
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
    def test_clean_repository_shows_folder_branch_model_percentage_and_tokens(self):
        folder = self.repository()
        line = self.render({
            "workspace": {"current_dir": str(folder)},
            "cwd": str(self.plain_folder("elsewhere")),
            "model": {"display_name": "Opus 4.1"},
            "context_window": FULL_CONTEXT,
        })
        self.assertEqual(
            line,
            "\x1b[36mproject\x1b[0m" + SEP + "\x1b[35mmain\x1b[0m" + SEP + "\x1b[34mOpus 4.1\x1b[0m"
            + SEP + "\x1b[32m42%\x1b[0m \x1b[2m84k/200k\x1b[0m",
        )

    def test_untracked_file_marks_the_branch_dirty(self):
        folder = self.repository()
        (folder / "new.txt").write_text("x", encoding="utf-8")
        self.assertEqual(self.render({"cwd": str(folder)}), "\x1b[36mproject\x1b[0m" + SEP + "\x1b[35mmain*\x1b[0m")

    def test_staged_change_marks_the_branch_dirty(self):
        folder = self.repository(branch="feature/x")
        (folder / "new.txt").write_text("x", encoding="utf-8")
        self.git(folder, "add", "new.txt")
        self.assertEqual(self.render({"cwd": str(folder)}), "\x1b[36mproject\x1b[0m" + SEP + "\x1b[35mfeature/x*\x1b[0m")

    def test_subfolder_shows_its_own_name_and_the_branch(self):
        folder = self.repository()
        sub = folder / "with space"
        sub.mkdir()
        self.assertEqual(self.render({"cwd": str(sub)}), "\x1b[36mwith space\x1b[0m" + SEP + "\x1b[35mmain\x1b[0m")

    def test_detached_head_shows_the_short_commit(self):
        folder = self.repository()
        self.git(folder, "checkout", "-q", "--detach")
        commit = self.git(folder, "rev-parse", "--short", "HEAD")
        self.assertEqual(self.render({"cwd": str(folder)}), "\x1b[36mproject\x1b[0m" + SEP + "\x1b[35m" + commit + "\x1b[0m")

    def test_repository_without_a_commit_shows_the_branch(self):
        folder = self.repository(branch="trunk", commit=False)
        self.assertEqual(self.render({"cwd": str(folder)}), "\x1b[36mproject\x1b[0m" + SEP + "\x1b[35mtrunk\x1b[0m")


class OutsideAGitRepository(StatusLineTestCase):
    def test_no_branch_is_shown(self):
        folder = self.plain_folder()
        line = self.render({"cwd": str(folder), "model": {"display_name": "Sonnet"}})
        self.assertEqual(line, "\x1b[36mplain\x1b[0m" + SEP + "\x1b[34mSonnet\x1b[0m")

    def test_home_folder_is_shown_as_tilde(self):
        self.assertEqual(self.render({"cwd": str(self.home)}), "\x1b[36m~\x1b[0m")

    def test_folder_that_does_not_exist_shows_its_name(self):
        self.assertEqual(self.render({"cwd": str(self.work / "gone")}), "\x1b[36mgone\x1b[0m")

    def test_output_has_no_trailing_newline(self):
        self.assertFalse(self.render({"cwd": str(self.plain_folder())}).endswith("\n"))


class MissingOptionalFields(StatusLineTestCase):
    def test_without_a_folder_the_one_it_runs_in_is_used(self):
        folder = self.plain_folder("started-here")
        self.assertEqual(self.render({}, cwd=folder), "\x1b[36mstarted-here\x1b[0m")

    def test_empty_input_still_gives_the_folder(self):
        folder = self.plain_folder("started-here")
        self.assertEqual(self.render("", cwd=folder), "\x1b[36mstarted-here\x1b[0m")

    def test_input_that_is_not_json_still_gives_the_folder(self):
        folder = self.plain_folder("started-here")
        self.assertEqual(self.render("{ not json", cwd=folder), "\x1b[36mstarted-here\x1b[0m")

    def test_cwd_is_used_when_the_workspace_has_no_folder(self):
        folder = self.plain_folder()
        self.assertEqual(self.render({"workspace": {}, "cwd": str(folder)}), "\x1b[36mplain\x1b[0m")

    def test_without_a_window_size_only_the_percentage_is_shown(self):
        line = self.render(self.context(self.plain_folder(), used_percentage=12))
        self.assertEqual(line, "\x1b[36mplain\x1b[0m" + SEP + "\x1b[32m12%\x1b[0m")

    def test_without_a_percentage_no_context_part_is_shown(self):
        line = self.render(self.context(self.plain_folder(), used_percentage=None, context_window_size=200000))
        self.assertEqual(line, "\x1b[36mplain\x1b[0m")

    def test_without_current_usage_tokens_come_from_the_percentage(self):
        line = self.render(self.context(self.plain_folder(), used_percentage=50.5, context_window_size=999))
        self.assertEqual(line, "\x1b[36mplain\x1b[0m" + SEP + "\x1b[33m50%\x1b[0m \x1b[2m504/999\x1b[0m")

    def test_usage_fields_that_are_missing_count_as_zero(self):
        line = self.render(self.context(
            self.plain_folder(), used_percentage=0, context_window_size=200000,
            current_usage={"input_tokens": 950, "cache_read_input_tokens": None},
        ))
        self.assertEqual(line, "\x1b[36mplain\x1b[0m" + SEP + "\x1b[32m0%\x1b[0m \x1b[2m950/200k\x1b[0m")


class ContextPercentage(StatusLineTestCase):
    def test_colour_by_threshold(self):
        expected = [
            (0.4, "\x1b[32m0%\x1b[0m"),
            (49.4, "\x1b[32m49%\x1b[0m"),
            (49.5, "\x1b[33m50%\x1b[0m"),  # a half goes to the even neighbour
            (50, "\x1b[33m50%\x1b[0m"),
            (80, "\x1b[33m80%\x1b[0m"),
            (80.5, "\x1b[33m80%\x1b[0m"),
            (80.51, "\x1b[31m81%\x1b[0m"),
            (81.5, "\x1b[31m82%\x1b[0m"),
            (100, "\x1b[31m100%\x1b[0m"),
        ]
        for index, (value, part) in enumerate(expected):
            with self.subTest(value=value):
                line = self.render(self.context(self.plain_folder("p%d" % index), used_percentage=value))
                self.assertEqual(line.split(SEP)[1], part)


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
                self.assertEqual(line.split(SEP)[1], "\x1b[32m10%\x1b[0m \x1b[2m" + shown + "/1M\x1b[0m")


if __name__ == "__main__":
    unittest.main()
