"""What every installer step works with: where things are, whether to
apply, and the few operations that must behave the same in every step
(detecting an agent, editing a JSON file with a backup, building a hook
command, reporting)."""
import copy
import json
import os
import shlex
import shutil
import time
from pathlib import Path

# Python code that runs the file named by its first argument as a program,
# and does nothing when that file does not exist. It contains no character
# that sh, cmd or PowerShell treats specially inside double quotes. It is
# also how an entry written by this setup is recognised: do not change it
# without keeping the earlier text recognisable.
GUARDED_RUN = (
    "import os,runpy,sys;p=sys.argv[1];sys.argv=sys.argv[1:];"
    "os.path.isfile(p) and runpy.run_path(p,run_name='__main__')"
)

# The folder name a clone is expected to have; see Context.runs_program.
CLONE_NAME = "agent-setup"


class Context:
    def __init__(self, repo, home, python, apply, herdr=False, session_context=None):
        self.repo = Path(repo)  # the clone
        self.home = Path(home)
        self.python = str(python)  # the interpreter the hooks will run with
        self.apply = apply
        self.herdr = herdr
        # True or False when this run was asked to turn session context on
        # or off; None to keep the owner's earlier choice.
        self.session_context_flag = session_context
        self._changes = []
        self._inactive = []
        self._backed_up = {}
        self._created = set()  # files that did not exist before this run
        self._stamp = time.strftime("%Y%m%d-%H%M%S")

    # ---- reporting -----------------------------------------------------

    def change(self, description):
        """Record a change that was made (or, in a dry run, would be)."""
        self._changes.append(description)

    def inactive(self, what, why):
        """Record something that is not active on this target, and why."""
        if (what, why) not in self._inactive:
            self._inactive.append((what, why))

    def print_report(self):
        mode = "applying changes" if self.apply else "dry run, nothing is changed; re-run with --apply"
        print("agent-setup install (%s)" % mode)
        print("  clone:  %s" % self.repo)
        print("  python: %s" % self.python)
        print()
        if self._changes:
            print("Changed:" if self.apply else "Would change:")
            for description in self._changes:
                print("  - %s" % description)
        else:
            print("Nothing to change.")
        for path, backup in self._backed_up.items():
            print("  backup of %s: %s" % (path, backup))
        if self._inactive:
            print()
            print("Inactive:")
            for what, why in self._inactive:
                print("  - %s: %s" % (what, why))

    # ---- agents --------------------------------------------------------

    def agent_folder(self, agent, *parts):
        """The agent's configuration folder under the home folder, or None
        (reported as inactive) when the agent is not installed here."""
        folder = self.home.joinpath(*parts)
        if folder.is_dir():
            return folder
        self.inactive(agent, "not installed (no %s folder)" % self.show(folder))
        return None

    # ---- the owner's settings -------------------------------------------

    @property
    def settings_file(self):
        """The setup's own settings, read by the programs at run time."""
        return self.home / ".config" / "agent-setup" / "settings.json"

    @property
    def session_context(self):
        """Whether sessions start with context: this run's flag, else the
        choice recorded in the settings file (off when none)."""
        if self.session_context_flag is not None:
            return self.session_context_flag
        try:
            return json.loads(self.settings_file.read_text(encoding="utf-8")).get("session_context") is True
        except (OSError, ValueError, AttributeError):
            return False

    # ---- hook commands -------------------------------------------------

    def hook_command(self, script):
        """The command an adapter runs for hooks/<script>; see
        program_command."""
        return self.program_command("hooks", script)

    def program_command(self, *parts):
        """The command that runs a program in this clone (a hook, the
        session-start program, the status line) with the recorded
        interpreter.

        The program is run through GUARDED_RUN, so the command exits 0 and
        prints nothing when the file is not there. An agent must not start
        blocking every write (exit status 2 from an interpreter that cannot
        find its script) because the clone was moved or deleted. Standard
        input, output and the exit status of the program pass through
        unchanged. Paths have forward slashes and the code is in double
        quotes, so the same text works in sh, cmd and PowerShell.
        """
        return '%s -c "%s" %s' % (_quote(self.python), GUARDED_RUN, _quote(self.repo.joinpath(*parts)))

    def runs_program(self, command, *parts):
        """True when `command` is an entry this setup wrote for the program
        at `parts` in a clone: the guarded form from any clone with any
        interpreter, or the earlier plain form `<interpreter> <path>` when
        that path is in this clone or in a folder called agent-setup.
        Another tool's program that merely has the same file name is not
        ours."""
        if not isinstance(command, str):
            return False
        text = _normalised(command)
        suffix = "/" + "/".join(parts)
        if not text.endswith(suffix):
            return False
        if GUARDED_RUN in command:
            return True
        clone = text[: -len(suffix)]
        return clone.endswith(self.repo.as_posix()) or clone.rsplit("/", 1)[-1] == CLONE_NAME

    def runs_hook(self, command, script, legacy=()):
        """True when `command` is this setup's entry for hooks/<script>
        (see runs_program), or runs one of the `legacy` programs that hook
        replaces."""
        if not isinstance(command, str):
            return False
        return self.runs_program(command, "hooks", script) or _normalised(command).rsplit("/", 1)[-1] in legacy

    # ---- files ---------------------------------------------------------

    def show(self, path):
        """A path for the report, with the home folder shown as ~."""
        try:
            return "~/" + Path(path).relative_to(self.home).as_posix()
        except ValueError:
            return str(path)

    def backup(self, path):
        """Copy `path` aside before its first edit in this run."""
        path = Path(path)
        if str(path) in self._backed_up or str(path) in self._created:
            return
        if not path.exists():
            self._created.add(str(path))
            return
        backup = path.with_name("%s.bak.%s" % (path.name, self._stamp))
        count = 1
        while backup.exists():
            count += 1
            backup = path.with_name("%s.bak.%s-%d" % (path.name, self._stamp, count))
        shutil.copy2(str(path), str(backup))
        self._backed_up[str(path)] = str(backup)

    def edit_json(self, path, mutate, what):
        """Merge into the JSON object in `path` (created when missing).

        `mutate(data)` changes the object in place and may return a note
        for the report. Nothing is written when the result equals what is
        there. A file that cannot be understood is left alone and reported.
        Returns True when the file changed (or, in a dry run, would).
        """
        path = Path(path)
        try:
            original = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
            if not isinstance(original, dict):
                raise ValueError("not a JSON object")
            data = copy.deepcopy(original)
            note = mutate(data)
        except (ValueError, TypeError, AttributeError, OSError) as error:
            self.inactive(what, "%s was left alone, it could not be understood (%s)" % (path, error))
            return False
        if data == original:
            return False
        self.change("%s: %s%s" % (path, what, " (%s)" % note if note else ""))
        if self.apply:
            self.backup(path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return True


def _normalised(command):
    """A command with forward slashes and without surrounding quotes, so
    its end can be compared with a path."""
    return command.replace("\\", "/").strip().strip("\"'")


def _quote(path):
    text = Path(path).as_posix()
    if os.name == "nt":
        return '"%s"' % text
    return shlex.quote(text)
