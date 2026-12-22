"""omp shows how full the context window is, in numbers."""
from installer import omp


def run(ctx):
    omp.set_extension(ctx, "context-status.ts")
