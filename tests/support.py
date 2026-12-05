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
            cwd=str(cwd or self.home),
            env=self.env(),
            timeout=60,
        )

    def run_python(self, script, *args, payload=None, cwd=None):
        return self.run_program([sys.executable, script, *args], payload, cwd)
