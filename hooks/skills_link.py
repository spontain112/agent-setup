#!/usr/bin/env python3
"""Skill linker: keep skills shared across agents.

    skills_link.py            Link every skill in ~/.agents/skills into
                              ~/.claude/skills. Runs at session start
                              (see session_start.py).
    skills_link.py project    Run inside a project: creates .agents/skills
                              and points .claude/skills at it, so skills
                              added to the project work in every agent.
                              Needed once per project, run by hand.

pi and Codex read .agents/skills themselves (in the home folder and in
projects); Claude Code only reads .claude/skills, hence the links.

Without an argument it links what is missing, leaves everything that is
already there alone, removes its own links whose skill is gone, prints
only what it changed and always exits 0.

Links are symbolic links, and directory junctions on native Windows, which
need no elevated rights. Standard library only. Locates nothing relative to
its own path, so this file can be copied anywhere.
"""
import os
import subprocess
import sys

WINDOWS = os.name == "nt"


def make_link(target, link):
    """Make `link` point at the directory `target`."""
    if WINDOWS:
        import _winapi

        _winapi.CreateJunction(os.path.abspath(target), link)
    else:
        os.symlink(target, link)


def link_target(path):
    """Where the link `path` points (absolute), or None when `path` is not
    a symbolic link or junction."""
    try:
        target = os.readlink(path)
    except (OSError, ValueError):
        return None
    if target.startswith("\\\\?\\"):  # how Windows reports a junction
        target = target[4:]
    return os.path.normpath(os.path.join(os.path.dirname(path), target))


def remove_link(path):
    try:
        os.unlink(path)
    except OSError:
        os.rmdir(path)  # a junction, on Python versions that need it


def is_inside(path, folder):
    path, folder = os.path.normcase(path), os.path.normcase(os.path.normpath(folder))
    return path.startswith(folder + os.sep)


def link_home():
    home = os.path.expanduser("~")
    shared = os.path.join(home, ".agents", "skills")
    claude = os.path.join(home, ".claude")
    private = os.path.join(claude, "skills")
    if not os.path.isdir(claude):
        return  # Claude Code is not installed here

    # Link skills that are missing. Anything already there is left alone.
    try:
        names = sorted(os.listdir(shared))
    except OSError:
        names = []
    for name in names:
        skill, link = os.path.join(shared, name), os.path.join(private, name)
        if name.startswith(".") or not os.path.isdir(skill) or os.path.lexists(link):
            continue
        try:
            os.makedirs(private, exist_ok=True)
            make_link(skill, link)
            print("linked %s into ~/.claude/skills" % name)
        except OSError:
            pass

    # Remove links of ours whose skill was uninstalled.
    try:
        names = sorted(os.listdir(private))
    except OSError:
        names = []
    for name in names:
        link = os.path.join(private, name)
        target = link_target(link)
        if target is None or os.path.exists(link) or not is_inside(target, shared):
            continue
        try:
            remove_link(link)
            print("removed stale ~/.claude/skills/%s" % name)
        except OSError:
            pass


def project_root():
    """The root of the git repository the command runs in, or the working
    directory when it is not in one."""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            universal_newlines=True, timeout=10,
        )
        root = result.stdout.strip()
        if result.returncode == 0 and root and os.path.isdir(root):
            return os.path.normpath(root)
    except (OSError, subprocess.SubprocessError):
        pass
    return os.getcwd()


def link_project():
    root = project_root()
    try:
        in_home = os.path.samefile(root, os.path.expanduser("~"))
    except OSError:
        in_home = False
    if in_home:
        sys.stderr.write("Run this inside a project folder, not the home folder.\n")
        return 1

    shared = os.path.join(root, ".agents", "skills")
    private = os.path.join(root, ".claude", "skills")
    os.makedirs(shared, exist_ok=True)
    os.makedirs(os.path.dirname(private), exist_ok=True)

    target = link_target(private)
    if target is None and os.path.isdir(private):
        try:
            os.rmdir(private)  # succeeds only when the folder is empty
        except OSError:
            pass
    if target is not None:
        print("Already linked: .claude/skills -> %s" % target)
    elif os.path.lexists(private):
        sys.stderr.write(
            ".claude/skills already holds skills of its own. Move them into\n"
            ".agents/skills, delete the empty folder, and run this again.\n"
        )
        return 1
    else:
        # A relative link survives moving the project; a junction cannot
        # be relative.
        make_link(shared if WINDOWS else os.path.join("..", ".agents", "skills"), private)
        print("Linked .claude/skills -> .agents/skills in %s" % root)
    print("Put project skills in .agents/skills/<name>/SKILL.md")
    return 0


def main(argv):
    if not argv:
        try:
            link_home()
        except Exception:
            pass  # linking is a convenience; it never fails its caller
        return 0
    if argv == ["project"]:
        return link_project()
    sys.stderr.write("usage: skills_link.py [project]\n")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
