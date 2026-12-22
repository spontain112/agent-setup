"""pi adapter: files in pi's extensions folder (~/.pi/agent/extensions) that
load the extensions in adapters/pi; see extension_files."""
from installer import extension_files

AGENT = "pi"


def extensions_folder(ctx):
    """pi's extensions folder, or None when pi is not installed."""
    folder = ctx.agent_folder(AGENT, ".pi", "agent")
    return folder / "extensions" if folder else None


def set_extension(ctx, adapter, name=None):
    """Make pi load adapters/pi/<adapter> through a file called `name` (the
    adapter's own name when not given)."""
    folder = extensions_folder(ctx)
    if folder is not None:
        extension_files.place(ctx, folder, AGENT, adapter, name or adapter)


def remove_extension(ctx, name):
    """Delete `name` from pi's extensions folder when the installer wrote it."""
    folder = extensions_folder(ctx)
    if folder is not None:
        extension_files.remove(ctx, folder, name)
