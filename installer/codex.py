"""Codex adapter: entries in the user hooks file (~/.codex/hooks.json).

Steps call the helpers here; each helper touches only the entry it is asked
about and leaves everything else in the file alone. Codex's own
configuration (config.toml) is read, never edited: what this setup wants
there is reported for the owner to add.
"""
import json
import re

from installer import hook_entries

AGENT = "Codex"
REPORTED_AS = "Codex hooks"


def hooks_file(ctx):
    """The user hooks file, or None when Codex is not installed."""
    folder = ctx.agent_folder(AGENT, ".codex")
    if folder is None:
        return None
    config = folder / "config.toml"
    if not _hooks_turned_on(config):
        ctx.inactive(
            REPORTED_AS,
            "hooks are not turned on in %s; add `hooks = true` under [features] there" % ctx.show(config),
        )
    return folder / "hooks.json"


def set_hook(ctx, event, script, matcher=None, timeout=10, status_message=None, legacy=()):
    """Make Codex run hooks/<script> on `event`, exactly once.

    An entry of this setup that already runs this hook, or one of the
    `legacy` programs, is replaced in place, so a
    re-run changes nothing and an old setup is taken over, not doubled.
    """
    path = hooks_file(ctx)
    if path is None:
        return
    entry = {"type": "command", "command": ctx.hook_command(script), "timeout": timeout}
    if status_message:
        entry["statusMessage"] = status_message
    group = {"hooks": [entry]} if matcher is None else {"matcher": matcher, "hooks": [entry]}

    def mutate(data):
        groups = data.setdefault("hooks", {}).setdefault(event, [])
        return hook_entries.merge(ctx, groups, group, script, legacy)

    if ctx.edit_json(path, mutate, "%s %s hook %s" % (AGENT, event, script)):
        ctx.inactive(
            REPORTED_AS,
            "new or changed hooks do not run until they are trusted, once: "
            "start Codex and approve them when it asks (or review them with /hooks)",
        )


def remove_hook(ctx, event, script, legacy=()):
    """Stop Codex from running hooks/<script>, or one of the `legacy`
    programs, on `event`."""
    path = hooks_file(ctx)
    if path is None:
        return
    ctx.edit_json(
        path, lambda data: hook_entries.remove(ctx, data, event, script, legacy),
        "%s %s hook %s removed" % (AGENT, event, script),
    )


def _hooks_turned_on(config):
    """Whether config.toml has `hooks = true`, under [features] or at the
    top level. A small line reader, because the standard library reads TOML
    only from Python 3.11."""
    try:
        lines = config.read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError):
        return False
    on = re.compile(r"hooks\s*=\s*true\b")
    section = ""
    for line in lines:
        line = line.split("#", 1)[0].strip()
        if line.startswith("["):
            section = line.strip("[] \t")
            continue
        if section == "features" and on.match(line):
            return True
        if section == "" and (
            on.match(line)
            or re.match(r"features\.hooks\s*=\s*true\b", line)
            or re.match(r"features\s*=\s*\{.*\bhooks\s*=\s*true\b", line)
        ):
            return True
    return False


# Codex's status line is a list of built-in items under [tui] in
# config.toml, laid out like the Claude Code status line in this clone:
# where, context window, then model, effort and usage. Codex leaves out an
# item it has no value for.
STATUS_LINE = [
    "hostname",
    "project-name",
    "git-branch",
    "branch-changes",
    "used-tokens",
    "context-used",
    "context-window-size",
    "model-with-reasoning",
    "five-hour-limit",
    "weekly-limit",
    "estimated-thread-cost",
]


def status_line_setting():
    """The line to put under [tui] in config.toml."""
    return "status_line = " + json.dumps(STATUS_LINE)


def status_line(config):
    """The status_line list under [tui] in config.toml, None when it is not
    set or cannot be read. A small line reader, like _hooks_turned_on."""
    try:
        lines = config.read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError):
        return None
    section = ""
    value = None
    for line in lines:
        stripped = line.split("#", 1)[0].strip()
        if value is not None:
            value += " " + stripped
        elif stripped.startswith("["):
            section = stripped.strip("[] \t")
            continue
        else:
            match = re.match(r"(tui\.)?status_line\s*=\s*(.*)$", stripped)
            if not match or (section, bool(match.group(1))) not in (("tui", False), ("", True)):
                continue
            value = match.group(2)
        if value.count("[") <= value.count("]"):
            break
    if value is None:
        return None
    try:
        items = json.loads(re.sub(r",\s*\]", "]", value))
    except ValueError:
        return None
    return items if isinstance(items, list) else None
