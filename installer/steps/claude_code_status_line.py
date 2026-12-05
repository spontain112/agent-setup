"""Claude Code shows the status line from this clone."""
from installer import claude_code

PROGRAM = ("statusline", "status_line.py")


def run(ctx):
    path = claude_code.settings_file(ctx)
    if path is None:
        return
    command = ctx.program_command(*PROGRAM)

    def mutate(settings):
        current = settings.get("statusLine")
        if isinstance(current, dict) and ctx.runs_program(current.get("command"), *PROGRAM):
            # Ours, from another clone or interpreter: keep its other
            # options (such as padding) and point it here.
            current["type"] = "command"
            current["command"] = command
            return None
        settings["statusLine"] = {"type": "command", "command": command}
        if current:
            return "replaces the previous status line, which is kept in the backup"

    ctx.edit_json(path, mutate, "%s status line" % claude_code.AGENT)

