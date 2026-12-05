"""Putting a file from the clone in a place under the home folder:
as a link where the target allows it, as a copy where it does not.

A link always shows what is in the clone. A copy is refreshed by the next
install. Set AGENT_SETUP_NO_LINKS=1 to get copies on a target that could
link (some environments forbid links out of a managed folder).
"""
import os
import shutil
import tempfile
from pathlib import Path

_can_symlink = None


def forced_off():
    return os.environ.get("AGENT_SETUP_NO_LINKS", "") not in ("", "0")


def file_links_possible():
    """Whether this account can create symbolic links.

    Everywhere but on native Windows the answer is yes, without trying: a
    dry run then creates nothing at all. (Where a link then fails anyway,
    place_file falls back to a copy.) On native Windows it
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


def _key(path):
    return os.path.normcase(os.path.abspath(str(path)))


def _text(path):
    # A Windows checkout may have converted line endings.
    return Path(path).read_bytes().replace(b"\r\n", b"\n")

