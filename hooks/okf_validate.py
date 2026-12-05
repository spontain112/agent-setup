#!/usr/bin/env python3
"""Agent hook: validate an OKF bundle after a Markdown file in it is edited.

Runs after a file write and reads the hook's JSON on standard input. The
written paths come from tool_input.file_path (Claude Code), tool_input.path
(pi) or the "*** Add File: / *** Update File:" lines of tool_input.command
(Codex).

Always exits 0. Prints nothing unless a written file is a .md file inside
an OKF bundle (nearest ancestor folder whose index.md frontmatter has
okf_version; hidden folders are ignored) and the validator's
`validate.py <bundle> --strict` fails on that bundle. Then it prints
{"decision": "block", "reason": ...}, which the agent feeds back to the
model.

The validator is not bundled. It is looked up in this order:

  1. the file named by the AGENT_SETUP_OKF_VALIDATOR environment variable
  2. the shared skills folder, ~/.agents/skills/okf-generate
  3. the Claude Code plugin cache (newest copy)
  4. a local clone of the OKF repo, ~/Projects/okf/open-knowledge-format

Every setup problem (no validator, no PyYAML, timeout, input that cannot be
read) is a silent exit 0, so the hook never gets in the way of editing.

    okf_validate.py --status

prints {"validator": <path or null>, "yaml": <true or false>}: what the hook
would use here. The installer reports from it.
"""
import glob
import json
import os
import re
import subprocess
import sys

OVERRIDE_VARIABLE = "AGENT_SETUP_OKF_VALIDATOR"
SCRIPT = ("okf-generate", "scripts", "validate.py")
PATCH_FILE = re.compile(r"^\*\*\* (?:Add File|Update File|Move to): (.+)$", re.M)
MAX_OUTPUT = 8000
TIMEOUT_S = 20


def home_folder():
    return os.path.normpath(os.path.expanduser("~"))


def same_folder(a, b):
    return os.path.normcase(a) == os.path.normcase(b)


def is_bundle_root(directory):
    """True if directory/index.md has YAML frontmatter with an okf_version key."""
    try:
        with open(os.path.join(directory, "index.md"), encoding="utf-8") as f:
            if f.readline().strip() != "---":
                return False
            for line in f:
                if line.strip() in ("---", "..."):
                    return False
                if line.startswith("okf_version") and ":" in line:
                    return True
    except (OSError, UnicodeDecodeError):
        pass
    return False


def find_bundle_root(directory):
    """Walk up from directory; stop at the home folder or the filesystem root."""
    home = home_folder()
    while True:
        if same_folder(directory, home) or os.path.dirname(directory) == directory:
            return None
        if is_bundle_root(directory):
            return directory
        directory = os.path.dirname(directory)


def find_validator():
    """The validator to run, or None. See the lookup order in the module text."""
    override = os.environ.get(OVERRIDE_VARIABLE)
    if override:
        override = os.path.expanduser(override)
        return override if os.path.isfile(override) else None
    home = home_folder()
    shared = os.path.join(home, ".agents", "skills", *SCRIPT)
    if os.path.isfile(shared):
        return shared
    cache = os.path.join(glob.escape(os.path.join(home, ".claude", "plugins", "cache")), "*", "okf", "*")
    found = glob.glob(os.path.join(cache, "skills", *SCRIPT)) + glob.glob(os.path.join(cache, *SCRIPT))
    if found:
        return max(found, key=os.path.getmtime)
    clone = os.path.join(home, "Projects", "okf", "open-knowledge-format", "skills", *SCRIPT)
    return clone if os.path.isfile(clone) else None


def has_yaml():
    """The validator needs PyYAML."""
    try:
        import yaml  # noqa: F401
    except ImportError:
        return False
    return True


def edited_paths(data):
    """Absolute paths of the files the tool call wrote, whichever agent sent it."""
    tool_input = data.get("tool_input") or {}
    if not isinstance(tool_input, dict):
        return []
    paths = [tool_input.get("file_path"), tool_input.get("path")]
    command = tool_input.get("command")
    if isinstance(command, str):
        paths.extend(m.strip() for m in PATCH_FILE.findall(command))
    cwd = data.get("cwd") or os.getcwd()
    result = []
    for path in paths:
        if not isinstance(path, str) or not path:
            continue
        path = os.path.expanduser(path)
        if not os.path.isabs(path):
            path = os.path.join(cwd, path)
        result.append(os.path.normpath(path))
    return result


def bundles_to_check(paths):
    """Bundle roots that contain an edited .md file (hidden folders skipped)."""
    roots = []
    for path in paths:
        if not path.lower().endswith(".md"):
            continue
        root = find_bundle_root(os.path.dirname(path))
        if root is None or root in roots:
            continue
        relative = os.path.relpath(path, root)
        if any(part.startswith(".") for part in relative.split(os.sep)):
            continue
        roots.append(root)
    return roots


def main():
    if sys.argv[1:] == ["--status"]:
        print(json.dumps({"validator": find_validator(), "yaml": has_yaml()}))
        return
    try:
        data = json.load(sys.stdin)
        roots = bundles_to_check(edited_paths(data))
    except (ValueError, AttributeError):
        return
    if not roots:
        return

    validator = find_validator()
    if validator is None or not has_yaml():
        return

    failures = []
    for root in roots:
        try:
            result = subprocess.run(
                [sys.executable, validator, root, "--strict"],
                capture_output=True,
                encoding="utf-8",
                errors="replace",  # whatever bytes the validator prints
                timeout=TIMEOUT_S,
            )
        except (OSError, ValueError, subprocess.SubprocessError):
            continue
        if result.returncode != 1:  # 0 = clean, 2 = usage or setup problem
            continue
        output = (result.stdout + result.stderr).strip()
        if len(output) > MAX_OUTPUT:
            output = output[:MAX_OUTPUT] + "\n[output truncated]"
        failures.append(
            "The OKF bundle at %s failed validation (validate.py --strict); "
            "fix it with the okf-generate skill.\n\n%s" % (root, output)
        )
    if failures:
        print(json.dumps({"decision": "block", "reason": "\n\n".join(failures)}))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
