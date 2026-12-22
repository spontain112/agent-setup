#!/usr/bin/env python3
"""Skills guard: stop an agent from creating a NEW skill inside one agent's
private skills folder (~/.claude/skills, <project>/.codex/skills, ...).
Skills belong in the shared skills folder, .agents/skills, where every agent
sees them.

Reads the hook's JSON object from standard input. Exit status 0 allows the
tool call; exit status 2 blocks it, with the explanation on standard error.

It acts:
  - under the home folder: always;
  - inside a project: only when that project already has a shared skills
    folder (<project>/.agents/skills).

Allowed: editing a skill that already exists, folders the agents manage
themselves, anything that resolves through a link into the shared skills
folder, and every input the guard cannot make sense of.

Standard library only. Needs nothing relative to its own path, so this
file can be copied anywhere. (One block message names the skill linker's
command; the guard does not look for the linker.)
"""
import json
import os
import re
import sys

# <root>/<agent folder>/skills/<name>/<anything>, on a path with forward
# slashes. The match is case-insensitive so that it also holds on file
# systems that ignore case (Windows, macOS).
PRIVATE_SKILL = re.compile(
    r"^(?P<root>.*)/(?P<agent>\.claude|\.codex|\.pi/agent|\.omp(?:/agent)?|\.gemini/config|\.hermes)"
    r"/skills/(?P<name>[^/]+)/",
    re.IGNORECASE,
)
AGENT_MANAGED = ("synced", ".trash", ".system")
# Lines of a Codex patch that name a file the patch creates.
PATCH_NEW_FILE = re.compile(r"^\*\*\* (?:Add File|Move to): (.*)$", re.MULTILINE)
# Named in a block message; where the clone is, is not known here.
LINKER_COMMAND = "python3 <agent-setup clone>/hooks/skills_link.py project"


def written_paths(tool_input):
    """Paths the tool is about to write: Claude Code gives file_path, pi
    and omp give path, a Codex or omp patch command lists
    "*** Add File: <path>" and "*** Move to: <path>" lines."""
    paths = [tool_input.get("file_path") or tool_input.get("path")]
    command = tool_input.get("command")
    if isinstance(command, str):
        paths += [line.rstrip("\r") for line in PATCH_NEW_FILE.findall(command)]
    return [p for p in paths if isinstance(p, str) and p]


def resolve(path, cwd, home):
    """Absolute path with links resolved; the path need not exist."""
    if path == "~" or path.startswith(("~/", "~\\")):
        path = home + path[1:]
    return os.path.realpath(os.path.join(cwd, path))


def same_folder(a, b):
    if os.path.normcase(a) == os.path.normcase(b):
        return True
    try:
        return os.path.samefile(a, b)  # case-insensitive file systems
    except OSError:
        return False


def slashes(path):
    return path.replace(os.sep, "/")


def verdict(path, cwd, home):
    """The block message for one written path, or None to allow it."""
    real = resolve(path, cwd, home)
    match = PRIVATE_SKILL.match(slashes(real))  # same length as `real`
    if not match:
        return None
    name = match.group("name")
    if name.lower() in AGENT_MANAGED:
        return None
    root = real[: match.end("root")] or os.sep
    private = real[: match.start("name") - 1]
    if os.path.isdir(os.path.join(private, name)):
        return None

    hint = ""
    if same_folder(root, home):
        private_shown = "~" + slashes(private[len(root):])
        shared_shown = "~/.agents/skills/%s/" % name
    else:
        shared = os.path.join(root, ".agents", "skills")
        if not os.path.isdir(shared):
            return None
        private_shown = private
        shared_shown = os.path.join(shared, name) + os.sep
        if match.group("agent").lower() == ".claude":
            hint = (
                "Claude Code does not read .agents/skills in this project yet. "
                "After creating the skill, run in the project:\n  %s\n" % LINKER_COMMAND
            )
    return (
        "Blocked: new skills must not be created in %s.\n"
        "Skills live in .agents/skills so every agent can use them.\n"
        "Create it at %s instead.\n" % (private_shown, shared_shown)
    ) + hint


def main():
    data = json.loads(sys.stdin.read())
    cwd = data.get("cwd")
    if not isinstance(cwd, str) or not cwd:
        cwd = os.getcwd()
    home = os.path.realpath(os.path.expanduser("~"))
    for path in written_paths(data["tool_input"]):
        message = verdict(path, cwd, home)
        if message:
            sys.stderr.write(message)
            return 2
    return 0


if __name__ == "__main__":
    try:
        status = main()
    except Exception:
        status = 0  # a guard that cannot do its job never stops an edit
    sys.exit(status)
