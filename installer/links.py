"""Putting a file or folder from the clone in a place under the home folder:
as a link where the target allows it, as a copy where it does not.

A link always shows what is in the clone. A copy is refreshed by the next
install. Set AGENT_SETUP_NO_LINKS=1 to get copies on a target that could
link (some environments forbid links out of a managed folder).
"""
import os
import shutil
import tempfile
from pathlib import Path

# Marks a folder as a copy made by the installer, so the next install may
# refresh it. A folder without the marker is the owner's and is not touched
# unless its content is identical.
COPY_MARKER = ".agent-setup-copy"

_can_symlink = None


def forced_off():
    return os.environ.get("AGENT_SETUP_NO_LINKS", "") not in ("", "0")


def file_links_possible():
    """Whether this account can create symbolic links.

    Everywhere but on native Windows the answer is yes, without trying: a
    dry run then creates nothing at all. (Where a link then fails anyway,
    place_file and place_folder fall back to a copy.) On native Windows it
    depends on the account's rights, which can only be found out by making
    a link: that is done once, in the system's temporary folder, also in a
    dry run, and the probe is removed again. Nothing is written under the
    home folder.
    """
    global _can_symlink
    if forced_off():
        return False
    if os.name != "nt":
        return True
    if _can_symlink is None:
        folder = tempfile.mkdtemp(prefix="agent-setup-probe-")
        try:
            os.symlink(os.path.join(folder, "target"), os.path.join(folder, "link"))
            _can_symlink = True
        except (OSError, NotImplementedError, AttributeError):
            _can_symlink = False
        finally:
            shutil.rmtree(folder, ignore_errors=True)
    return _can_symlink


def folder_links_possible():
    """Folders can also be linked with a directory junction on Windows,
    which needs no special rights."""
    return not forced_off() and (file_links_possible() or os.name == "nt")


def link_target(path):
    """Where the link (or junction) at `path` points, or None when `path`
    is not a link."""
    try:
        target = os.readlink(str(path))
    except (OSError, ValueError, AttributeError):
        return None
    if target.startswith("\\\\?\\"):
        target = target[4:]
    return os.path.join(os.path.dirname(str(path)), target)


def points_at(path, source):
    target = link_target(path)
    return target is not None and _key(target) == _key(source)


def exists(path):
    """True for anything at `path`, including a link whose target is gone."""
    return os.path.lexists(str(path))


def same_file(path, other):
    try:
        return _text(path) == _text(other)
    except OSError:
        return False


def same_tree(folder, other):
    return _tree(folder) == _tree(other)


def remove(path):
    """Remove a file, a link, or a whole real folder."""
    path = str(path)
    if link_target(path) is not None or not os.path.isdir(path):
        try:
            os.unlink(path)
        except OSError:
            os.rmdir(path)  # a junction on older Windows Pythons
    else:
        shutil.rmtree(path)


def place_file(source, destination):
    """Replace whatever is at `destination` by a link to `source`, or by a
    copy. Returns "link" or "copy"."""
    if exists(destination):
        remove(destination)
    Path(destination).parent.mkdir(parents=True, exist_ok=True)
    if file_links_possible():
        try:
            os.symlink(str(source), str(destination))
            return "link"
        except OSError:
            pass
    shutil.copyfile(str(source), str(destination))
    return "copy"


def place_folder(source, destination):
    """As place_file, for a folder. A copy carries COPY_MARKER."""
    if exists(destination):
        remove(destination)
    Path(destination).parent.mkdir(parents=True, exist_ok=True)
    if folder_links_possible():
        try:
            os.symlink(str(source), str(destination), target_is_directory=True)
            return "link"
        except OSError:
            pass
        if os.name == "nt":
            try:
                import _winapi

                _winapi.CreateJunction(str(source), str(destination))
                return "link"
            except (ImportError, OSError):
                pass
    shutil.copytree(str(source), str(destination))
    Path(destination, COPY_MARKER).write_text(
        "Copied by the agent-setup installer; refreshed on the next install.\n", encoding="utf-8"
    )
    return "copy"


def _key(path):
    return os.path.normcase(os.path.abspath(str(path)))


def _text(path):
    # A Windows checkout may have converted line endings.
    return Path(path).read_bytes().replace(b"\r\n", b"\n")


def _tree(folder):
    folder = Path(folder)
    return {
        path.relative_to(folder).as_posix(): _text(path)
        for path in folder.rglob("*")
        if path.is_file() and path.name != COPY_MARKER
    }
