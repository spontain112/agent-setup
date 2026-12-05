"""The owner's own skills are in the shared skills folder.

Every folder in skills/ that has a SKILL.md is linked (copied where a link
is not possible) into ~/.agents/skills. A skill of the same name that is
already there with other content is never replaced.
"""
from installer import links

SHARED = (".agents", "skills")

# Claude Code does not read the shared skills folder; it sees a shared skill
# through a link in its own skills folder. A real folder there hides the
# shared skill, so an identical one is replaced by that link.
CLAUDE_CODE = (".claude", "skills")


def run(ctx):
    skills = ctx.repo / "skills"
    if not skills.is_dir():  # the hooks were copied somewhere without the skills part
        return
    for source in sorted(skills.iterdir()):
        if (source / "SKILL.md").is_file():
            shared = ctx.home.joinpath(*SHARED) / source.name
            if _share(ctx, source, shared):
                _retire_private_copy(ctx, source, shared, ctx.home.joinpath(*CLAUDE_CODE) / source.name)


def _share(ctx, source, shared):
    """Returns True when the shared skills folder has (or will have) this
    skill from the clone."""
    what = "skill %s" % source.name
    can_link = links.folder_links_possible()
    how = "link to" if can_link else "copy of"

    if links.points_at(shared, source):
        if can_link:
            return True
        note = "was a link"
    elif links.link_target(shared) is not None:
        note = "was a link to %s" % links.link_target(shared)
    elif not links.exists(shared):
        note = None
    elif not shared.is_dir():
        ctx.inactive(what, "%s is a file; left alone" % ctx.show(shared))
        return False
    else:
        identical = links.same_tree(shared, source)
        ours = (shared / links.COPY_MARKER).is_file()
        if ours and identical and not can_link:
            return True  # an up-to-date copy
        if not ours and not identical:
            ctx.inactive(
                what,
                "%s holds a different skill of the same name; left alone. "
                "Merge what you want to keep into the clone, delete it and install again" % ctx.show(shared),
            )
            return False
        note = "replaces an identical folder" if identical else "refreshes the copy"

    ctx.change("%s: %s, %s skills/%s%s" % (ctx.show(shared), what, how, source.name, " (%s)" % note if note else ""))
    if ctx.apply:
        links.place_folder(source, shared)
    return True


def _retire_private_copy(ctx, source, shared, private):
    if not links.folder_links_possible():
        return
    if links.link_target(private) is not None or not private.is_dir():
        return  # nothing there, or already a link: the skill linker's business
    if links.same_tree(private, source):
        ctx.change(
            "%s: link to %s (replaces an identical private copy of skill %s)"
            % (ctx.show(private), ctx.show(shared), source.name)
        )
        if ctx.apply:
            links.place_folder(shared, private)
    else:
        ctx.inactive(
            "skill %s in Claude Code" % source.name,
            "%s is a private copy with other content, which Claude Code uses instead of the shared skill; left alone. "
            "Merge what you want to keep into the clone, delete it and install again" % ctx.show(private),
        )
