"""Records the owner's choice of session context (ADR 0002).

`--session-context` turns it on and `--no-session-context` off. The choice
is kept in the setup's settings file, so a later run without the flag, such
as the daily updater's, keeps it. hooks/session_start.py reads it at every
session start. Other settings in the file are left alone.
"""


def run(ctx):
    on = ctx.session_context_flag
    if on is None:
        return

    def mutate(data):
        data["session_context"] = on

    ctx.edit_json(ctx.settings_file, mutate, "session context turned %s" % ("on" if on else "off"))
