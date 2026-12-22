"""omp asks the owner before a command deletes recursively, pushes or merges."""
from installer import omp


def run(ctx):
    omp.set_extension(ctx, "command-guard.ts")
