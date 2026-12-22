"""omp runs the skills guard before every tool call that can create a file."""
from installer import omp


def run(ctx):
    omp.set_extension(ctx, "skills-guard.ts")
