"""Files in the extensions folder of an agent that loads .ts files (pi, omp).

The agent loads every .ts file in that folder as an extension. The
extensions themselves stay in the clone (adapters/<agent>); the installer
writes one small file per extension that imports it from the clone and
hands it the recorded interpreter and the hooks folder. An update of the
clone then reaches the agent without a new install, and a moved clone or
interpreter is repaired by installing again.
"""
import json
import os

WRITTEN_BY = "// Written by agent-setup's install.py."  # how a file of ours starts


def place(ctx, folder, agent, adapter, name):
    """Make the agent load adapters/<agent>/<adapter> through a file called
    `name` in `folder`, its extensions folder.

    A file of that name with other content, such as an earlier extension
    doing the same job, is replaced. Its backup ends in .bak.<timestamp>,
    which no agent loads. Every other extension is left alone.
    """
    path = folder / name
    content = _loader(ctx, agent, adapter)
    try:
        if path.read_text(encoding="utf-8") == content:
            return
        note = " (replaces the file that was there)"
    except FileNotFoundError:
        note = ""
    except (OSError, ValueError):
        note = " (replaces the file that was there)"
    ctx.change("%s: loads adapters/%s/%s from this clone%s" % (path, agent, adapter, note))
    if ctx.apply:
        folder.mkdir(parents=True, exist_ok=True)
        ctx.backup(path)
        path.write_text(content, encoding="utf-8")


def remove(ctx, folder, name):
    """Delete `name` from `folder` when the installer wrote it. A file of
    that name from anywhere else is left alone."""
    path = folder / name
    try:
        if not path.read_text(encoding="utf-8").startswith(WRITTEN_BY):
            return
    except (OSError, ValueError):
        return
    ctx.change("%s: removed" % path)
    if ctx.apply:
        path.unlink()


def _loader(ctx, agent, adapter):
    source = ctx.repo / "adapters" / agent / adapter
    # A Windows path is not a valid import specifier; a file URL is.
    specifier = source.as_uri() if os.name == "nt" else source.as_posix()
    config = {"python": ctx.python, "hooks": str(ctx.repo / "hooks")}
    return (
        "%s Do not edit: run the installer again\n"
        "// when the clone or the Python interpreter has moved.\n"
        "import extension from %s;\n"
        "\n"
        "export default extension(%s);\n"
    ) % (WRITTEN_BY, json.dumps(specifier), json.dumps(config))
