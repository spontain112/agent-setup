"""Gemini CLI reads AGENTS.md as well as GEMINI.md.

Gemini CLI looks only for GEMINI.md unless its user settings
(~/.gemini/settings.json) name other context files in `context.fileName`.
This step makes that a list holding both names, so a project's AGENTS.md
reaches Gemini CLI as it reaches Codex and pi. Names already listed stay,
in their order; the missing ones are added at the end. Every other setting
is left alone.
"""
NAMES = ("AGENTS.md", "GEMINI.md")
WHAT = "Gemini CLI reads %s" % " and ".join(NAMES)


def run(ctx):
    folder = ctx.agent_folder("Gemini CLI", ".gemini")
    if folder is None:
        return

    def mutate(data):
        context = data.setdefault("context", {})
        if not isinstance(context, dict):
            raise ValueError("`context` is not an object")
        current = context.get("fileName")
        if current is None:
            names = []
        elif isinstance(current, str):
            names = [current]
        elif isinstance(current, list) and all(isinstance(n, str) for n in current):
            names = list(current)
        else:
            raise ValueError("`context.fileName` is neither a name nor a list of names")
        missing = [n for n in NAMES if n not in names]
        if not missing:
            return None
        context["fileName"] = names + missing
        return "adds %s to context.fileName" % ", ".join(missing)

    ctx.edit_json(folder / "settings.json", mutate, WHAT)
