"""pi runs the session-start program when a session starts or is resumed.
What that program does is decided in hooks/session_start.py, not here."""
from installer import pi


def run(ctx):
    pi.set_extension(ctx, "session-start.ts", name="agent-setup-session-start.ts")
