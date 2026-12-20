"""Shared test support: a temporary home folder and subprocess helpers.

Every test runs a program the way an agent or the owner would: as a
subprocess, with HOME and USERPROFILE pointing at a temporary folder.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def link_dir(link, target):
    """Make `link` point at the directory `target`.

    A symbolic link where the platform allows it, a directory junction on
    Windows without the right to create symbolic links.
    """
    try:
        os.symlink(str(target), str(link), target_is_directory=True)
    except OSError:
        if os.name != "nt":
            raise
        import _winapi

        _winapi.CreateJunction(str(target), str(link))


def make_stub(folder, name, source):
    """Put a command called `name` into `folder` that runs the Python
    `source` with this interpreter: a file with a shebang on Unix, a .cmd
    file on Windows (found by shutil.which through PATHEXT)."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    script = folder / (name + "_stub.py")
    script.write_text(source, encoding="utf-8")
    if os.name == "nt":
        launcher = folder / (name + ".cmd")
        launcher.write_text('@"%s" "%s" %%*\r\n' % (sys.executable, script), encoding="utf-8")
    else:
        launcher = folder / name
        launcher.write_text("#!/bin/sh\nexec '%s' '%s' \"$@\"\n" % (sys.executable, script), encoding="utf-8")
        launcher.chmod(0o755)
    return launcher


def make_forward(folder, name):
    """Put a command called `name` into `folder` that runs the real
    program of that name, so a test can give a program a PATH of stubs
    only and still let it use, say, git."""
    target = shutil.which(name)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        launcher = folder / (name + ".cmd")
        launcher.write_text('@"%s" %%*\r\n' % target, encoding="utf-8")
    else:
        launcher = folder / name
        launcher.write_text("#!/bin/sh\nexec '%s' \"$@\"\n" % target, encoding="utf-8")
        launcher.chmod(0o755)
    return launcher


def git(*args, cwd=None):
    """Run git with a fixed identity and no user or system configuration."""
    env = dict(os.environ)
    env.update(
        GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com",
        GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com",
        GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
    )
    return subprocess.run(
        ["git", *[str(a) for a in args]], cwd=str(cwd) if cwd else None, env=env,
        check=True, capture_output=True, text=True,
    ).stdout


class TempHomeTestCase(unittest.TestCase):
    """Gives each test `self.home` (stands in for the home folder) and
    `self.work` (a folder outside the home folder)."""

    def setUp(self):
        root = Path(tempfile.mkdtemp(prefix="agent-setup-test-")).resolve()
        self.addCleanup(shutil.rmtree, str(root), ignore_errors=True)
        self.home = root / "home"
        self.work = root / "work"
        self.home.mkdir()
        self.work.mkdir()

    def env(self, **extra):
        env = dict(os.environ)
        env["HOME"] = str(self.home)
        env["USERPROFILE"] = str(self.home)
        env.pop("HOMEDRIVE", None)
        env.pop("HOMEPATH", None)
        # Tests behave the same inside and outside Herdr, and never prompt.
        for key in [k for k in env if k.startswith("HERDR_")]:
            del env[key]
        env["GIT_TERMINAL_PROMPT"] = "0"
        env["GH_PROMPT_DISABLED"] = "1"
        # Session start would otherwise update the clone under test.
        env["AGENT_SETUP_NO_UPDATE"] = "1"
        env.update(extra)
        return env

    def run_program(self, argv, payload=None, cwd=None):
        """Run a program with `payload` on standard input.

        `payload` is JSON-encoded unless it is already a string.
        """
        if payload is None:
            stdin = ""
        elif isinstance(payload, str):
            stdin = payload
        else:
            stdin = json.dumps(payload)
        return subprocess.run(
            [str(a) for a in argv],
            input=stdin,
            capture_output=True,
            text=True,
            encoding="utf-8",
            cwd=str(cwd or self.home),
            env=self.env(),
            timeout=60,
        )

    def run_python(self, script, *args, payload=None, cwd=None):
        return self.run_program([sys.executable, script, *args], payload, cwd)
