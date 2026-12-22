"""Every detected agent reads the one global instructions file.

instructions.md in the clone is linked (copied where a link is not
possible) to the place each agent reads its global instructions from. A
file with other content is backed up before it is replaced.
"""
from pathlib import Path

from installer import links

SOURCE = "instructions.md"

# agent, its configuration folder, its instructions file inside that folder
AGENTS = (
    ("Claude Code", (".claude",), "CLAUDE.md"),
    ("Codex", (".codex",), "AGENTS.md"),
    ("pi", (".pi", "agent"), "AGENTS.md"),
    ("omp", (".omp", "agent"), "AGENTS.md"),
    ("Gemini CLI", (".gemini",), "GEMINI.md"),
)

# No agent here needs this file, so it is never created. Earlier setups kept the
# shared text here; where it exists it is taken over, so no second version
# of the instructions stays behind and links to it keep working.
SHARED = (".agents", "AGENTS.md")


def run(ctx):
    source = ctx.repo / SOURCE
    if not source.is_file():
        ctx.inactive("global instructions", "%s is missing from the clone" % SOURCE)
        return
    for agent, folder_parts, name in AGENTS:
        folder = ctx.agent_folder(agent, *folder_parts)
        if folder is not None:
            _place(ctx, source, folder / name, "global instructions for %s" % agent)
    shared = ctx.home.joinpath(*SHARED)
    if links.exists(shared):
        _place(ctx, source, shared, "global instructions (earlier shared file)")


def _place(ctx, source, destination, what):
    how = "link to" if links.file_links_possible() else "copy of"
    shown = ctx.show(destination)
    backup = False

    if links.points_at(destination, source):
        if links.file_links_possible():
            return
        note = "was a link"
    elif links.link_target(destination) is not None:
        target = links.link_target(destination)
        note = "was a link to %s" % target
        if Path(target).is_file() and not links.same_file(target, source):
            # Not backed up: the link is replaced, the file it named stays.
            note += ", whose content differs from %s; %s is left in place" % (SOURCE, target)
    elif not links.exists(destination):
        note = None
    elif destination.is_dir():
        ctx.inactive(what, "%s is a folder; left alone" % shown)
        return
    elif links.same_file(destination, source):
        if not links.file_links_possible():
            return  # an up-to-date copy
        note = "replaces an identical file"
    else:
        backup = True
        note = "the existing content differs: it %s backed up first" % ("is" if ctx.apply else "would be")

    ctx.change("%s: %s, %s %s%s" % (shown, what, how, SOURCE, " (%s)" % note if note else ""))
    if ctx.apply:
        if backup:
            ctx.backup(destination)
        links.place_file(source, destination)
