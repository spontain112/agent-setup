#!/usr/bin/env python3
"""Command guard: ask the owner before a command deletes files recursively,
pushes to a remote or merges a pull request.

Reads the hook's JSON object from standard input. What is about to run is in
`tool_input`: `command` is a shell command, `code` is code for a persistent
Python or JavaScript session, with the `language` it is in.

Exit status is always 0. When the owner has to be asked, standard output has
the answer Claude Code's PreToolUse hooks give:

    {"hookSpecificOutput": {"hookEventName": "PreToolUse",
      "permissionDecision": "ask", "permissionDecisionReason": "<one line per finding>"}}

Codex's PreToolUse supports deny, not ask. Its input has a turn_id; for
that harness the same finding blocks the command so the owner can perform
it themselves. Claude Code and omp retain ask.

Otherwise it prints nothing, also for input it cannot make sense of.

A command is read the way a shell reads it, so quoting, options in another
order, chains, `sudo`, `bash -c`, `$(...)` and here-documents do not hide it,
and a commit message that mentions `git push` is not taken for one. In code,
every string that reads as such a command counts, wherever it goes: the code
is not run or followed.

This catches a command that is written out, not one that is hidden on
purpose or that sits somewhere else: a script file, a Makefile, a variable
that holds the command's name. It is a question to the owner, not a sandbox.

Standard library only. Needs nothing relative to its own path, so this
file can be copied anywhere.
"""
import json
import os
import re
import subprocess
import sys

DELETES = "deletes files recursively"
PUSHES = "pushes to a remote"
MERGES = "merges a pull request"

LONGEST_LINE = 200  # of a finding, in characters
UNKNOWN = "\u2026"  # stands for a part of a command the code computes


# --- Reading shell -------------------------------------------------------


class Command:
    """One simple command: its words, without quotes and redirections."""

    def __init__(self, piped_from=None):
        self.words = []
        self.stdin = ""  # its here-documents and here-strings
        self.piped_from = piped_from


def read_commands(text):
    """Every simple command in `text`, those inside $(...) included."""
    commands = []
    _read(text, 0, None, commands)
    return commands


def _read(text, i, closer, commands):
    """Add the commands in text[i:] to `commands`, up to the character
    `closer`. Returns the position after it."""
    size = len(text)
    current = Command()
    word = None
    redirect = None  # the operator the next word belongs to
    documents = []  # here-documents whose text starts on the next line

    def end_word():
        nonlocal word, redirect
        if word is None:
            return
        if redirect is None:
            current.words.append(word)
        elif redirect == "<<<":
            current.stdin += word + "\n"
        elif redirect == "<<":
            documents.append((current, word))
        word = redirect = None

    def end_command(piped=False):
        nonlocal current, redirect
        end_word()
        redirect = None
        commands.append(current)
        current = Command(current if piped else None)

    while i < size:
        char, after = text[i], text[i + 1:i + 2]
        if char == closer:
            end_command()
            return i + 1
        if char == "\\":
            if after not in ("\n", "\r"):
                word = (word or "") + after
            i += 3 if text.startswith("\r\n", i + 1) else 2
        elif char == "'" or (char == "$" and after == "'"):
            pattern = r"'([^']*)'?" if char == "'" else r"\$'((?:\\.|[^'\\])*)'?"
            match = re.compile(pattern, re.DOTALL).match(text, i)
            piece = match.group(1)
            word = (word or "") + (piece if char == "'" else unescape(piece))
            i = match.end()
        elif char == '"':
            word = word or ""
            i += 1
            while i < size and text[i] != '"':
                if text[i] == "\\" and text[i + 1:i + 2] in ('"', "\\", "$", "`", "\n"):
                    word += text[i + 1].strip("\n")
                    i += 2
                elif text[i] == "`" or text.startswith("$(", i):
                    i = _substitution(text, i, commands)
                    word += UNKNOWN
                else:
                    word += text[i]
                    i += 1
            i += 1
        elif char == "`" or (after == "(" and char in "$<>"):
            i = _substitution(text, i, commands)
            word = (word or "") + UNKNOWN
        elif char == "$" and after == "{":
            end = text.find("}", i)
            end = size if end < 0 else end + 1
            word = (word or "") + text[i:end]
            i = end
        elif char == "\n":
            end_command()
            i += 1
            for command, delimiter in documents:
                while i < size:
                    end = text.find("\n", i)
                    end = size if end < 0 else end
                    line, i = text[i:end], end + 1
                    if line.strip() == delimiter:
                        break
                    command.stdin += line + "\n"
            documents = []
        elif char.isspace():
            end_word()
            i += 1
        elif char == "#" and word is None:
            end = text.find("\n", i)
            i = size if end < 0 else end
        elif char in "<>" or (char == "&" and after == ">"):
            if word is not None and word.isdigit():
                word = None  # 2>file
            end_word()
            operator = re.compile(r"<<<|<<-?|&?[<>]+[&|]?").match(text, i).group()
            redirect = operator.rstrip("-")
            i += len(operator)
        elif char in ";|&":
            end_command(piped=char == "|" and after != "|")
            i += 1 + (after == char or (char == "|" and after == "&"))
        elif char == "(":
            end_command()
            i = _read(text, i + 1, ")", commands)
        elif char == ")":
            end_command()
            i += 1
        else:
            word = (word or "") + char
            i += 1
    end_command()
    return i


def _substitution(text, i, commands):
    """Read `...`, $(...), <(...), >(...) or $((...)) at text[i]."""
    if text[i] == "`":
        end = text.find("`", i + 1)
        end = len(text) if end < 0 else end
        commands += read_commands(text[i + 1:end])
        return end + 1
    if text.startswith("$((", i):  # arithmetic
        end = text.find("))", i)
        return len(text) if end < 0 else end + 2
    return _read(text, i + 2, ")", commands)


def unescape(text):
    special = {"n": "\n", "t": "\t", "\n": ""}
    return re.sub(r"\\(.)", lambda m: special.get(m.group(1), m.group(1)), text, flags=re.DOTALL)


# --- Recognising the commands --------------------------------------------

ASSIGNMENT = re.compile(r"\w+(\[[^\]]*\])?\+?=")
KEYWORDS = {"!", "{", "}", "if", "then", "elif", "else", "while", "until", "do"}

# Programs that run the command in their arguments, either as separate words
# or as one text.
WRAPPERS = set(
    "sudo doas su runuser env command builtin exec nohup nice ionice time timeout gtimeout stdbuf setsid "
    "systemd-run caffeinate chroot flock watch watchexec entr ifne xargs parallel script unbuffer trap busybox "
    "toybox ssh docker podman kubectl wsl tmux herdr tern mise direnv uv npx bunx nix-shell".split()
)
FEEDERS = {"xargs", "parallel"}  # the wrappers that hand over what they read
SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "ash", "fish"}
POWERSHELLS = {"pwsh", "powershell"}
HASH_COMMENTS = {"python", "py", "perl", "ruby"}  # interpreters by how a comment starts
SLASH_COMMENTS = {"node", "bun", "deno"}
# Delete one file each; recursive when something hands them a whole tree.
DELETERS = {"rm", "unlink", "shred"}
WINDOWS_DELETERS = {"rd", "rmdir", "del", "erase", "remove-item", "ri"}
HTTP_CLIENTS = {"curl", "wget", "http", "https", "xh"}

GIT_OPTIONS_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--attr-source"}

MERGE_MUTATION = re.compile(r"\b(?:mergePullRequest|enablePullRequestAutoMerge)\b")
MERGE_ENDPOINT = re.compile(r"/pulls/[^/\s]+/merge\b")
PUT = re.compile(r"(?:-X\s*|method\W*|\.)put\b", re.IGNORECASE)

# Library calls that delete a folder with everything in it.
DELETE_TREE = re.compile(
    r"\.(?:rmtree|rm_rf?|remove_tree)\b"
    r"|\b(?:rmtree|rm_rf?|remove_tree|rimraf(?:\.\w+)?)\s*[(\"']"
    r"|\brm(?:dir)?(?:Sync)?\s*\((?:[^()]|\([^()]*\))*?\brecursive\s*:\s*true"
)
WALKS_TREE = re.compile(r"\.rglob\b|\.f?walk\b|\brecursive\s*=\s*True")
DELETES_FILE = re.compile(r"\bunlink(?:Sync)?\b|\bos\.(?:remove|rmdir)\b")

STRING = (
    r"\b[rRbBfFuU]{0,2}(?:\"\"\"(?:\\.|[^\\])*?\"\"\"|'''(?:\\.|[^\\])*?''')"
    r"|\b[rRbBfFuU]{0,2}(?:\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*')"
    r"|\"\"\"(?:\\.|[^\\])*?\"\"\"|'''(?:\\.|[^\\])*?'''"
    r"|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`"
)
TOKENS = {
    comment: re.compile(r"(?P<comment>%s)|(?P<string>%s)|[\w$.]+|\s+|." % (comment, STRING), re.DOTALL)
    for comment in (r"\#[^\n]*", r"//[^\n]*|/\*.*?\*/")
}
HASH, SLASH = TOKENS
# IPython's ways to run a shell command: !cmd, x = !cmd, %sx cmd.
SHELL_LINE = re.compile(r"^[ \t]*(?:[\w, ]+=[ \t]*)?(?:!!?|%(?:sx|system)\b)(.*)", re.MULTILINE)
SHELL_CELL = re.compile(r"\s*%%(?:bash|sh|script)\b[^\n]*\n(.*)", re.DOTALL)


def program(word):
    """The name of the program a word runs: /usr/bin/python3.12 -> python."""
    name = re.split(r"[\\/]", word)[-1].lower()
    name = re.sub(r"\.(?:exe|cmd)$", "", name)
    return "python" if re.match(r"python[\d.]+$", name) else name


def options(args):
    return args[: args.index("--")] if "--" in args else args


def recursive(args):
    """Whether rm's options ask for recursion: -r, -fR, --recursive, --rec."""
    return any(
        re.match(r"-[a-zA-Z]*[rR]", arg) or (arg.startswith("--r") and "--recursive".startswith(arg))
        for arg in options(args)
    )


def merges_over_api(text):
    return MERGE_MUTATION.search(text) or (MERGE_ENDPOINT.search(text) and PUT.search(text))


class Guard:
    def __init__(self, cwd):
        self.cwd = cwd
        self.findings = []
        self.aliases = set()  # git aliases already looked into

    def add(self, what, shown):
        shown = " ".join(shown.split())
        if len(shown) > LONGEST_LINE:
            shown = shown[: LONGEST_LINE - 1] + "\u2026"
        line = "%s: %s" % (what, shown)
        if line not in self.findings:
            self.findings.append(line)

    def shell(self, text):
        for command in read_commands(text):
            source = command.piped_from
            piped = " ".join(source.words[1:]) + "\n" + source.stdin if source else ""
            self.command(command.words, command.stdin + piped)

    def command(self, words, stdin=""):
        while words and (words[0] in KEYWORDS or ASSIGNMENT.match(words[0])):
            words = words[1:]
        if not words:
            return
        name, args, shown = program(words[0]), words[1:], " ".join(words)
        if name in WRAPPERS:
            self.wrapper(name, args, shown, stdin)
        elif name == "rm":
            if recursive(args) or any("**" in arg for arg in args):
                self.add(DELETES, shown)
        elif name == "git":
            self.git(args, shown)
        elif name == "gh":
            self.gh(args, shown)
        elif name in ("find", "fd", "fdfind"):
            self.find(args, shown)
        elif name == "rimraf":
            self.add(DELETES, shown)
        elif name == "rsync":
            dry = any(arg == "--dry-run" or re.match(r"-[a-zA-Z]*n", arg) for arg in args)
            if not dry and any(arg.startswith("--del") for arg in args):
                self.add(DELETES, shown)
        elif name in WINDOWS_DELETERS:
            if any(re.match(r"(?:/\w)*/s\b|-r(?:e(?:c(?:u(?:r(?:s(?:e)?)?)?)?)?)?$", arg.lower()) for arg in args):
                self.add(DELETES, shown)
        elif name in HTTP_CLIENTS:
            if merges_over_api(shown):
                self.add(MERGES, shown)
        elif name == "eval":
            self.shell(" ".join(args))
        elif name in SHELLS:
            for i, arg in enumerate(args):
                if re.match(r"-[a-zA-Z]*c[a-zA-Z]*$", arg):
                    self.shell(next((a for a in args[i + 1:] if a[:1] not in ("-", "+")), ""))
                    break
            self.shell(stdin)
        elif name in POWERSHELLS or name == "cmd":
            for i, arg in enumerate(args):
                if re.match(r"-c(?:o(?:m(?:m(?:a(?:nd?)?)?)?)?)?$|/[ck]$", arg.lower()):
                    self.shell(" ".join(args[i + 1:]))
                    break
            self.shell(stdin)
        elif name in HASH_COMMENTS or name in SLASH_COMMENTS:
            comment = HASH if name in HASH_COMMENTS else SLASH
            flag = r"-[a-zA-Z]*c$" if name in ("python", "py") else r"-[a-zA-Z]*[eEp]$|--eval$|--print$|eval$"
            for arg, code in zip(args, args[1:]):
                if re.match(flag, arg):
                    self.code(code, comment)
            self.code(stdin, comment)

    def wrapper(self, name, args, shown, stdin):
        """The command starts somewhere in the arguments; where, depends on
        each program's own options. So look at every place it could."""
        fed = name in FEEDERS  # until the program that gets the files is passed
        for i, arg in enumerate(args):
            before = len(self.findings)
            if fed and program(arg) in DELETERS:
                self.add(DELETES, shown)
            elif re.search(r"\s", arg):
                self.shell(arg)
            elif program(arg) not in WRAPPERS or program(arg) in FEEDERS:
                self.command(args[i:], stdin)
            if len(self.findings) > before:
                return
            option = arg.startswith("-") or (i > 0 and args[i - 1].startswith("-"))
            fed = fed and (option or program(arg) in WRAPPERS)
        if name == "ssh":
            self.shell(stdin)

    def git(self, args, shown):
        i = 0
        while i < len(args) and args[i].startswith("-"):
            i += 2 if args[i] in GIT_OPTIONS_WITH_VALUE else 1
        if i >= len(args) or "--help" in args:
            return
        subcommand, rest = args[i], args[i + 1:]
        if subcommand in ("subtree", "lfs") and rest[:1] == ["push"]:
            subcommand = "push"
        if subcommand in ("push", "send-pack"):
            if "--dry-run" not in rest and "-n" not in rest:
                self.add(PUSHES, shown)
        elif subcommand == "clean":
            if not any(arg == "--dry-run" or re.match(r"-[dfiqxX]*n", arg) for arg in rest):
                self.add(DELETES, shown)
        elif subcommand == "rm":
            if recursive(rest) and "--cached" not in rest:
                self.add(DELETES, shown)
        elif subcommand == "worktree":
            # Without --force git refuses when there is uncommitted work.
            if rest[:1] == ["remove"] and ("--force" in rest or "-f" in rest):
                self.add(DELETES, shown)
        elif subcommand == "submodule":
            if "foreach" in rest:
                self.wrapper("foreach", rest[rest.index("foreach") + 1:], shown, "")
        elif subcommand not in self.aliases and re.match(r"[\w-]+$", subcommand):
            self.aliases.add(subcommand)
            meaning = self.git_alias(args[:i], subcommand)
            if meaning.startswith("!"):
                self.shell(meaning[1:])
            elif meaning:
                self.shell(" ".join(["git", meaning] + rest))

    def git_alias(self, git_options, name):
        """What `git <name>` stands for in the owner's configuration, or ""."""
        try:
            return subprocess.run(
                ["git"] + git_options + ["config", "--get", "alias." + name],
                cwd=self.cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                timeout=3,
            ).stdout.decode("utf-8", "replace").strip()
        except (OSError, ValueError, subprocess.SubprocessError):
            return ""

    def gh(self, args, shown):
        if "--help" in args:
            return
        names = []  # the subcommands: the words that are not options
        skip = False
        for arg in args:
            if not skip and not arg.startswith("-"):
                names.append(arg)
            skip = arg in ("-R", "--repo")
        if names[:2] == ["pr", "merge"] or (names[:1] == ["api"] and merges_over_api(shown)):
            self.add(MERGES, shown)
        elif names[:2] == ["repo", "create"] and "--push" in args:
            self.add(PUSHES, shown)

    def find(self, args, shown):
        if "-delete" in args:
            self.add(DELETES, shown)
            return
        for i, arg in enumerate(args[:-1]):
            if arg in ("-exec", "-execdir", "-ok", "-okdir", "-x", "-X", "--exec", "--exec-batch"):
                if program(args[i + 1]) in DELETERS:
                    self.add(DELETES, shown)
                else:
                    self.command(args[i + 1:])

    def code(self, text, comment):
        """Code in Python (comments start with #) or JavaScript (//): the
        shell commands in its strings, the commands written as a list of
        words, and library calls that do the same."""
        if comment == HASH:
            cell = SHELL_CELL.match(text)
            if cell:
                self.shell(cell.group(1))
                return
            for line in SHELL_LINE.findall(text):
                self.shell(line)

        plain = []  # the code with its strings and comments blanked
        groups = [[]]  # the open brackets, each with its elements so far
        element = None  # the element being read: None, a string, a list or UNKNOWN
        for token in TOKENS[comment].finditer(text):
            piece = token.group()
            if token.group("comment"):
                plain.append(re.sub(r"[^\n]", " ", piece))
                continue
            if token.group("string"):
                value = string_value(piece)
                before = len(self.findings)
                self.shell(value)
                known = element is None and len(self.findings) == before
                element = value if known else UNKNOWN
                plain.append('"' + re.sub(r"[^\n]", " ", piece[1:-1]) + '"')
                continue
            plain.append(piece)
            if piece in ("(", "[", "{"):
                groups.append([element])  # what stood before the bracket
                element = None
            elif piece in (")", "]", "}") and len(groups) > 1:
                outside, *words = groups.pop() + ([] if element is None else [element])
                words = [w for part in words for w in (part if isinstance(part, list) else [part])]
                before = len(self.findings)
                if piece != "}" and len(words) > 1:
                    self.command(words)
                # A list inside a call's arguments continues them:
                # spawn("git", ["push"]).
                known = outside is None and piece == "]" and len(self.findings) == before
                element = words if known else UNKNOWN
            elif piece == ",":
                groups[-1].append(UNKNOWN if element is None else element)
                element = None
            elif piece == ";":
                element = None
            elif not piece.isspace():
                element = UNKNOWN

        plain = "".join(plain)
        for match in DELETE_TREE.finditer(plain):
            self.add(DELETES, line_at(text, match.start()))
        if WALKS_TREE.search(plain) or "**/" in text:
            for match in DELETES_FILE.finditer(plain):
                self.add(DELETES, line_at(text, match.start()))
        if merges_over_api(text):
            match = MERGE_MUTATION.search(text) or MERGE_ENDPOINT.search(text)
            self.add(MERGES, line_at(text, match.start()))


def string_value(literal):
    """The text of a string literal; the {parts} of an f-string stay as they are."""
    start = re.match(r"[a-zA-Z]*", literal).end()
    quote = 3 if literal[start:start + 3] in ('"""', "'''") and len(literal) - start >= 6 else 1
    body = literal[start + quote:-quote]
    return body if "r" in literal[:start].lower() else unescape(body)


def line_at(text, position):
    return text[text.rfind("\n", 0, position) + 1:].split("\n", 1)[0]


def main():
    data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    tool_input = data["tool_input"]
    cwd = data.get("cwd")
    guard = Guard(cwd if isinstance(cwd, str) and cwd else None)
    command, code = tool_input.get("command"), tool_input.get("code")
    # Codex gives a patch as a command too.
    if isinstance(command, str) and not command.lstrip().startswith("*** Begin Patch"):
        guard.shell(command)
    if isinstance(code, str):
        guard.code(code, SLASH if tool_input.get("language") in ("js", "javascript", "ts", "typescript") else HASH)
    if guard.findings:
        # Codex parses ask but treats it as an unsupported result and runs
        # the command. Do not silently let that happen. Its documented
        # PreToolUse input has the Codex-specific turn_id field.
        is_codex = "turn_id" in data
        reason = "\n".join(guard.findings)
        if is_codex:
            reason += "\nAsk the owner to perform this command themselves. Do not bypass this guard."
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny" if is_codex else "ask",
            "permissionDecisionReason": reason,
        }}))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass  # a guard that cannot do its job never stops a command
    sys.exit(0)
