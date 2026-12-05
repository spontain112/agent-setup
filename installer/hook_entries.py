"""Merging one hook entry into the hook groups of an agent's configuration.

Claude Code and Codex keep hooks in the same shape: per event a list of
groups, each with an optional matcher and a list of hooks.
"""


def merge(ctx, groups, group, script, legacy=()):
    """Put `group` (one matcher, one hook that runs hooks/<script>) into
    `groups` so that the hook runs exactly once.

    Every entry that already runs this hook, or one of the `legacy`
    programs, is removed and the group takes the place of the first one,
    so a re-run changes nothing and an earlier setup is taken over, not
    doubled. Other entries are left alone. Returns a note for the report
    when a different command was replaced, else None.
    """
    position, replaced = None, set()
    for index in reversed(range(len(groups))):
        hooks = groups[index].get("hooks", [])
        ours = [h for h in hooks if ctx.runs_hook(h.get("command"), script, legacy)]
        if not ours:
            continue
        replaced.update(h.get("command") for h in ours)
        groups[index]["hooks"] = [h for h in hooks if h not in ours]
        position = index
        if not groups[index]["hooks"]:
            del groups[index]
        else:
            position = index + 1
    groups.insert(len(groups) if position is None else position, group)
    replaced.discard(group["hooks"][0]["command"])
    if replaced:
        return "replaces %s" % ", ".join(sorted(replaced))
    return None
