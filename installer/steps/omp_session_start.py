"""omp runs the session-start program when a session starts, and gets the
session context (ADR 0002) when the owner turned it on. What that program
does is decided in hooks/session_start.py, not here."""
from installer import omp


def run(ctx):
    omp.set_extension(ctx, "session-start.ts")
