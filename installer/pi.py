"""pi adapter: files in pi's extensions folder (~/.pi/agent/extensions).

pi loads every .ts file in that folder as an extension. The extensions
themselves stay in the clone (adapters/pi); the installer writes one small
file per extension that imports it from the clone and hands it the
recorded interpreter and the hooks folder. An update of the clone then
reaches pi without a new install, and a moved clone or interpreter is
repaired by installing again.
"""
import json
import os

AGENT = "pi"


def extensions_folder(ctx):
    """pi's extensions folder, or None when pi is not installed."""
    folder = ctx.agent_folder(AGENT, ".pi", "agent")
    return folder / "extensions" if folder else None


def set_extension(ctx, adapter, name=None):
    """Make pi load adapters/pi/<adapter> through a file called `name` (the
    adapter's own name when not given) in its extensions folder.

    A file of that name with other content, such as an earlier extension
    doing the same job, is replaced. Its backup ends in .bak.<timestamp>,
    which pi does not load. Every other extension is left alone.
    """
    folder = extensions_folder(ctx)
    if folder is None:
        return
    path = folder / (name or adapter)
    content = _loader(ctx, adapter)
    try:
        if path.read_text(encoding="utf-8") == content:
            return
        note = " (replaces the file that was there)"
    except FileNotFoundError:
        note = ""
    except (OSError, ValueError):
        note = " (replaces the file that was there)"
    ctx.change("%s: loads adapters/pi/%s from this clone%s" % (path, adapter, note))
    if ctx.apply:
        folder.mkdir(parents=True, exist_ok=True)
        ctx.backup(path)
        path.write_text(content, encoding="utf-8")


def _loader(ctx, adapter):
    source = ctx.repo / "adapters" / "pi" / adapter
    # A Windows path is not a valid import specifier; a file URL is.
    specifier = source.as_uri() if os.name == "nt" else source.as_posix()
    config = {"python": ctx.python, "hooks": str(ctx.repo / "hooks")}
    return (
        "// Written by agent-setup's install.py. Do not edit: run the installer again\n"
        "// when the clone or the Python interpreter has moved.\n"
        "import extension from %s;\n"
        "\n"
        "export default extension(%s);\n"
    ) % (json.dumps(specifier), json.dumps(config))
