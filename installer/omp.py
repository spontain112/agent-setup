"""omp adapter: files in omp's extensions folder (~/.omp/agent/extensions)
that load the extensions in adapters/omp; see extension_files."""
from installer import extension_files

AGENT = "omp"


def set_extension(ctx, adapter):
    """Make omp load adapters/omp/<adapter>, through a file whose name says
    where it comes from."""
    folder = ctx.agent_folder(AGENT, ".omp", "agent")
    if folder is not None:
        extension_files.place(ctx, folder / "extensions", AGENT, adapter, "agent-setup-" + adapter)
