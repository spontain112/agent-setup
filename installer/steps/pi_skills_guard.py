"""pi runs the skills guard before every write and edit."""
from installer import pi


def run(ctx):
    # Same name as the extension of the earlier setup, which it replaces.
    pi.set_extension(ctx, "skills-guard.ts")
