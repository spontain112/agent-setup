"""The Antigravity CLI (agy) runs the session-start program when a session
starts, so it gets the session context (ADR 0002). Only when the owner
turned session context on.

agy reads hooks from ~/.gemini/config/hooks.json, a file it shares with the
Antigravity app, its IDE and Herdr: an object of named groups, each mapping
an event to a list of commands. This setup owns the `agent-setup` group and
leaves every other group alone. Turning session context off removes the
group.
"""
GROUP = "agent-setup"
AGENT = "Antigravity CLI"


def run(ctx):
    what = "%s SessionStart hook session_start.py" % AGENT
    if ctx.session_context:
        folder = ctx.agent_folder(AGENT, ".gemini", "config")
        if folder is None:
            return
        group = {"SessionStart": [{
            "type": "command",
            "command": ctx.hook_command("session_start.py"),
            "timeout": 30,  # session_start.py stops its own tasks before this
        }]}
        ctx.edit_json(folder / "hooks.json", lambda data: data.update({GROUP: group}), what)
    elif ctx.session_context_flag is False:
        path = ctx.home / ".gemini" / "config" / "hooks.json"
        if path.exists():
            ctx.edit_json(path, lambda data: data.pop(GROUP, None) and None, what + " removed")
