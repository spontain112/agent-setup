"""Claude Code adapter: entries in the user settings (~/.claude/settings.json).

Steps call the helpers here; each helper touches only the entry it is asked
about and leaves everything else in the settings alone.
"""

from installer import hook_entries

AGENT = "Claude Code"


def settings_file(ctx):
    """The user settings file, or None when Claude Code is not installed."""
    folder = ctx.agent_folder(AGENT, ".claude")
    return folder / "settings.json" if folder else None


def set_hook(ctx, event, script, matcher=None, timeout=10, legacy=()):
    """Make Claude Code run hooks/<script> on `event`, exactly once.

    An entry of this setup that already runs this hook, or one of the
    `legacy` programs, is replaced in place, so a
    re-run changes nothing and an old setup is taken over, not doubled.
    """
    path = settings_file(ctx)
    if path is None:
        return
    entry = {"type": "command", "command": ctx.hook_command(script), "timeout": timeout}
    group = {"hooks": [entry]} if matcher is None else {"matcher": matcher, "hooks": [entry]}

    def mutate(settings):
        groups = settings.setdefault("hooks", {}).setdefault(event, [])
        return hook_entries.merge(ctx, groups, group, script, legacy)

    ctx.edit_json(path, mutate, "%s %s hook %s" % (AGENT, event, script))


def remove_hook(ctx, event, script, legacy=()):
    """Stop Claude Code from running hooks/<script>, or one of the `legacy`
    programs, on `event`."""
    path = settings_file(ctx)
    if path is None:
        return
    ctx.edit_json(
        path, lambda settings: hook_entries.remove(ctx, settings, event, script, legacy),
        "%s %s hook %s removed" % (AGENT, event, script),
    )
