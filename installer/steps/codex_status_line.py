"""Codex shows a status line laid out like the Claude Code one. Codex
builds it from items in config.toml, which this setup does not edit, so
the step reports the line to add when it is missing or different."""
from installer import codex

REPORTED_AS = "Codex status line"


def run(ctx):
    folder = ctx.agent_folder(codex.AGENT, ".codex")
    if folder is None:
        return
    config = folder / "config.toml"
    current = codex.status_line(config)
    if current == codex.STATUS_LINE:
        return
    ctx.inactive(
        REPORTED_AS,
        "%s %s; put this under [tui] there: %s"
        % ("not set in" if current is None else "is different in", ctx.show(config), codex.status_line_setting()),
    )
