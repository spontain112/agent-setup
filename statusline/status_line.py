#!/usr/bin/env python3
"""Claude Code status line, two rows:

    me@box:project (main* ↑1) │ Tokens:84k [████░░░░] 42%/200k
    Opus 5.5 (1M) │ 5h 24% │ 7d 41% │ session $0.28 │ effort high

Reads the JSON object Claude Code gives a status line command on standard
input and prints, without a trailing newline:

- row one: user@host, the name of the current folder (the home folder is
  shown as ~), and the git branch (the short commit when HEAD is
  detached) with * when the working tree has changes and arrows for
  commits ahead of and behind the upstream; then the context window:
  tokens in use, a bar and the share in use, green below 50, yellow from
  50, red above 80, with the window size
- row two: the model's name, with (1M) for a window of a million tokens;
  the plan's spend limit and five-hour and seven-day usage; the session's
  cost; the effort level

Every part whose input is missing is left out, and row two when all of
it is. Standard library only; the only other program it runs is git.
"""
import getpass
import json
import math
import os
import socket
import subprocess
import sys

RESET = "\033[0m"
DIM, RED, GREEN, YELLOW, BLUE, MAGENTA, CYAN = "2", "31", "32", "33", "34", "35", "36"
SEPARATOR = " \033[" + DIM + "m│" + RESET + " "


def paint(colour, text):
    return "\033[%sm%s%s" % (colour, text, RESET)


# ---- reading the input ---------------------------------------------------


def field(data, *keys):
    """The value at data[k1][k2]..., where a missing key or null gives None.
    Raises when the path leads through something that is not an object."""
    for key in keys:
        if data is None:
            return None
        if not isinstance(data, dict):
            raise TypeError("not an object")
        data = data.get(key)
    return data


def present(value):
    """null and false count as missing, as they did in the jq original."""
    return value is not None and value is not False


def first_present(*lookups):
    """The first lookup that gives a value; None when one cannot be read."""
    try:
        for lookup in lookups:
            value = lookup()
            if present(value):
                return value
    except TypeError:
        pass
    return None


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def number(value):
    if not is_number(value):
        raise TypeError("not a number")
    return value


def number_text(value):
    """A number as text: whole numbers without a fraction."""
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e17:
        return str(int(value))
    return repr(value)


def text(value):
    """A JSON value as the text to show."""
    if not present(value):
        return ""
    if isinstance(value, str):
        return value
    if is_number(value):
        return number_text(value)
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


# ---- the parts -------------------------------------------------------------


def folder_name(folder):
    home = os.environ.get("HOME") or os.path.expanduser("~")
    if os.path.normcase(folder) == os.path.normcase(home):
        return "~"
    separators = "/\\" if os.name == "nt" else "/"
    trimmed = folder.rstrip(separators)
    if not trimmed:
        return "/"
    return os.path.basename(trimmed) or trimmed


def current_folder():
    """The folder the program was started in, by the name the shell knows
    it by (PWD keeps a symbolic link's name, getcwd resolves it)."""
    cwd = os.getcwd()
    named = os.environ.get("PWD", "")
    try:
        if os.path.isabs(named) and os.path.samefile(named, cwd):
            return named
    except OSError:
        pass
    return cwd


def git(folder, *args):
    """Output of a git command in `folder`, or None when it fails."""
    try:
        result = subprocess.run(
            ["git", "--no-optional-locks", "-C", folder] + list(args),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.decode("utf-8", "replace").rstrip("\r\n")


def branch(folder):
    """Branch name, or short commit when detached, with * when there are
    uncommitted changes. Empty outside a git repository."""
    name = git(folder, "symbolic-ref", "--short", "-q", "HEAD")
    if name is None:
        name = git(folder, "rev-parse", "--short", "HEAD")
    if not name:
        return ""
    if git(folder, "status", "--porcelain"):
        name += "*"
    return name


def round_half_up(value):
    """Round to a whole number, halves away from zero."""
    whole = math.floor(abs(value))
    if abs(value) - whole >= 0.5:
        whole += 1
    return int(math.copysign(whole, value))


def percent(value):
    """The percentage as a whole number in text; halves go to the even
    neighbour (49.5 is 50, 80.5 is 80), which decides the colour."""
    if not is_number(value):
        try:
            value = float(text(value))
        except ValueError:
            value = 0.0
    try:
        return "%.0f" % value
    except (OverflowError, ValueError):
        return "0"


def percent_colour(shown):
    try:
        amount = int(shown)
    except ValueError:
        return GREEN
    if amount > 80:
        return RED
    if amount >= 50:
        return YELLOW
    return GREEN


def token_count(amount):
    """950 -> 950, 84400 -> 84k, 1250000 -> 1.3M."""
    number(amount)
    if amount >= 1000000:
        return number_text(round_half_up(amount / 100000) / 10) + "M"
    if amount >= 1000:
        return number_text(round_half_up(amount / 1000)) + "k"
    return number_text(amount)


def tokens(context):
    """used/total tokens, or empty when the window size is not known."""
    try:
        size = field(context, "context_window_size")
        if not present(size):
            return ""
        usage = field(context, "current_usage")
        if present(usage):
            used = 0
            for key in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"):
                part = field(usage, key)
                used += number(part) if present(part) else 0
        else:
            share = field(context, "used_percentage")
            used = round_half_up((number(share) if present(share) else 0) * number(size) / 100)
        return "%s/%s" % (token_count(used), token_count(size))
    except (TypeError, ValueError, OverflowError, ArithmeticError):
        return ""


# ---- the line ----------------------------------------------------------

BAR_WIDTH = 20
ORANGE = "38;5;208"
LAVENDER = "38;5;146"
LABEL = "38;5;108"
VALUE = "38;5;117"


def user_at_host():
    try:
        user = getpass.getuser()
    except Exception:
        user = ""
    host = socket.gethostname().split(".")[0]
    if user and host:
        return user + "@" + host
    return user or host


def ahead_behind(folder):
    """Arrows for commits ahead of and behind the upstream: \u21911 \u21932."""
    counts = git(folder, "rev-list", "--left-right", "--count", "@{upstream}...HEAD")
    if not counts:
        return ""
    try:
        behind, ahead = (int(n) for n in counts.split())
    except ValueError:
        return ""
    marks = []
    if ahead:
        marks.append("\u2191%d" % ahead)
    if behind:
        marks.append("\u2193%d" % behind)
    return " ".join(marks)


def location(folder):
    """user@host:folder (branch* \u21911)"""
    who = user_at_host()
    part = (paint(GREEN, who) + ":") if who else ""
    part += paint(BLUE, folder_name(folder))
    name = branch(folder)
    if name:
        marks = ahead_behind(folder)
        part += " " + paint(LAVENDER, "(" + name + (" " + marks if marks else "") + ")")
    return part


def bar(shown, colour):
    """A bar BAR_WIDTH cells wide, filled to the percentage."""
    try:
        amount = max(0, min(100, int(shown)))
    except ValueError:
        amount = 0
    filled = round_half_up(amount * BAR_WIDTH / 100)
    if amount and not filled:
        filled = 1
    return (paint(DIM, "[") + paint(colour, "\u2588" * filled)
            + paint(DIM, "\u2591" * (BAR_WIDTH - filled) + "]"))


def context_part(data, used):
    """Tokens:84k [\u2588\u2588\u2591\u2591] 42%/200k"""
    shown = percent(used)
    colour = percent_colour(shown)
    try:
        count = tokens(field(data, "context_window"))
    except TypeError:
        count = ""
    used_text, _, size_text = count.partition("/")
    part = ""
    if used_text:
        part += paint(colour, "Tokens:" + used_text) + " "
    part += bar(shown, colour) + " " + paint(colour, shown + "%" + ("/" + size_text if size_text else ""))
    return part


def model_name(data):
    """The model's name, with (1M) added for a window of a million tokens
    or more when the name does not already say so."""
    model = text(first_present(lambda: field(data, "model", "display_name")))
    if not model:
        return ""
    size = first_present(lambda: field(data, "context_window", "context_window_size"))
    if is_number(size) and size >= 1000000 and "1M" not in model:
        model += " (" + token_count(size) + ")"
    return model


def labelled(label, value):
    return paint(LABEL, label) + " " + paint(VALUE, value)


def money(amount):
    return "$%.2f" % amount


def limits(data):
    """Plan usage: the spend limit when there is one, else the five-hour
    and seven-day shares."""
    parts = []
    spend = first_present(lambda: field(data, "rate_limits", "spend_limit"))
    if isinstance(spend, dict):
        used_usd, limit_usd = spend.get("used_usd"), spend.get("limit_usd")
        share = spend.get("used_percentage")
        if is_number(used_usd) and is_number(limit_usd):
            parts.append(labelled("spend", "$%.0f/$%.0f" % (used_usd, limit_usd)))
        elif is_number(share):
            parts.append(labelled("spend", percent(share) + "%"))
    for key, label in (("five_hour", "5h"), ("seven_day", "7d")):
        share = first_present(lambda: field(data, "rate_limits", key, "used_percentage"))
        if is_number(share):
            parts.append(labelled(label, percent(share) + "%"))
    return parts


def status_line(raw):
    try:
        data = json.loads(raw) if raw.strip() else None
    except ValueError:
        data = None

    folder = text(first_present(lambda: field(data, "workspace", "current_dir"), lambda: field(data, "cwd")))
    if not folder:
        folder = current_folder()

    first = [location(folder)]
    used = first_present(lambda: field(data, "context_window", "used_percentage"))
    if text(used):
        first.append(context_part(data, used))

    second = []
    model = model_name(data)
    if model:
        second.append(paint(ORANGE, model))
    second.extend(limits(data))
    cost = first_present(lambda: field(data, "cost", "total_cost_usd"))
    if is_number(cost):
        second.append(labelled("session", money(cost)))
    effort = text(first_present(lambda: field(data, "effort", "level")))
    if effort:
        second.append(labelled("effort", effort))

    lines = [SEPARATOR.join(first)]
    if second:
        lines.append(SEPARATOR.join(second))
    return "\n".join(lines)


def main():
    raw = sys.stdin.buffer.read().decode("utf-8", "replace")
    sys.stdout.buffer.write(status_line(raw).encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
