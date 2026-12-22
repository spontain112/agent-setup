"""Optional Herdr setup. Use the installed CLI's skill and integration versions."""
import json
import os
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path

from installer import links

# Agent config directory, then files Herdr can change, hook first.
AGENTS = {
    "claude": (".claude", "hooks/herdr-agent-state.sh", "settings.json"),
    "codex": (".codex", "herdr-agent-state.sh", "hooks.json"),
    "pi": (".pi/agent", "extensions/herdr-agent-state.ts"),
    "omp": (".omp/agent", "extensions/herdr-omp-agent-state.ts"),
    "antigravity-cli": (".gemini/config", "hooks/herdr-agent-state.sh", "hooks.json"),
    "copilot": (".copilot", "hooks/herdr-agent-state.sh", "settings.json"),
    "opencode": (".config/opencode", "plugins/herdr-agent-state.js", "herdr-tui-session.js",
                 "herdr-opencode/tui.js", "cli.json", "cli.jsonc", "tui.json", "tui.jsonc"),
}


def _call(*args, home=None):
    # Keep Herdr's targets aligned with the installer's home and backup paths.
    env = os.environ.copy()
    for key in ("CODEX_HOME", "CLAUDE_CONFIG_DIR", "XDG_CONFIG_HOME", "COPILOT_HOME", "PI_CODING_AGENT_DIR"):
        env.pop(key, None)
    if home is not None:
        env.update(HOME=str(home), USERPROFILE=str(home))
    # The program found on PATH, also a herdr.cmd on Windows.
    return subprocess.run(
        [shutil.which("herdr") or "herdr", *args], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        encoding="utf-8", check=True, timeout=30,
    ).stdout


def _skill(ctx):
    path = ctx.home / ".agents/skills/herdr/SKILL.md"
    content = _call("--skill")
    if not content.startswith("---\n") or "name: herdr" not in content.splitlines():
        raise ValueError("unexpected herdr --skill output")
    if path.is_file() and path.read_text(encoding="utf-8") == content:
        return
    if links.exists(path) or links.link_target(path.parent) is not None:
        ctx.inactive("Herdr skill", "different file or link at %s, left alone" % ctx.show(path))
        return
    if ctx.apply:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as file:
            file.write(content)
    ctx.change("Herdr shared skill at %s" % ctx.show(path))


def _registered(agent, files):
    # 'current' only checks the hook file. A settings restore may have lost
    # the registration or kept the previous machine's absolute path.
    hook = files[0]
    if not hook.is_file():
        return False
    if agent in ("pi", "omp"):
        return True
    if agent == "opencode":
        return (all(p.is_file() for p in files[1:3])
                and any(p.is_file() and "herdr-opencode" in p.read_text(encoding="utf-8") for p in files[3:5])
                and any(p.is_file() and "herdr-tui-session" in p.read_text(encoding="utf-8") for p in files[5:]))
    if not files[1].is_file():
        return False
    text = files[1].read_text(encoding="utf-8")
    return str(hook) in text or shlex.quote(str(hook)) in text


def _session_hook(ctx, agent, hook, settings):
    # Generate the native hook in isolation. Herdr would otherwise enable
    # Codex hooks in config.toml and leave stale paths after a home move.
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / settings.parent.name
        folder.mkdir()
        _call("integration", "install", agent, home=tmp)
        generated = folder / hook.relative_to(settings.parent)
        data = json.loads((folder / settings.name).read_text(encoding="utf-8"))
        group, = data["hooks"]["SessionStart"]
        entry, = group["hooks"]
        args = shlex.split(entry["command"])
        if args != ["bash", str(generated), "session"]:
            raise ValueError("unrecognised Herdr session command")
        entry["command"] = shlex.join(["bash", str(hook), "session"])
        ctx.backup(hook)
        hook.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(generated, hook)

    suffix = hook.relative_to(ctx.home).parts

    def is_herdr(item):
        try:
            args = shlex.split(item.get("command", ""))
        except ValueError:
            return False
        return (len(args) == 3 and args[0] == "bash" and args[2] == "session"
                and Path(args[1]).parts[-len(suffix):] == suffix)

    def merge(data):
        groups = data.setdefault("hooks", {}).setdefault("SessionStart", [])
        for old in list(groups):
            hooks = old.get("hooks", [])
            if any(is_herdr(item) for item in hooks):
                old["hooks"] = [item for item in hooks if not is_herdr(item)]
                if not old["hooks"]:
                    groups.remove(old)
        groups.append(group)

    ctx.edit_json(settings, merge, "Herdr session hook for " + agent)


def run(ctx):
    if not ctx.herdr:
        return
    if not shutil.which("herdr"):
        ctx.inactive("Herdr", "install the herdr CLI first, then re-run with --herdr")
        return
    _skill(ctx)
    status = _call("integration", "status").splitlines()
    for agent, (folder, *names) in AGENTS.items():
        root = ctx.home / folder
        if not root.is_dir():
            continue
        files = [root / name for name in names]
        if any(line.startswith(agent + ": current ") for line in status) and _registered(agent, files):
            continue
        if ctx.apply:
            if agent in ("claude", "codex"):
                _session_hook(ctx, agent, *files)
            else:
                for path in files:
                    ctx.backup(path)
                _call("integration", "install", agent)
        ctx.change("Herdr integration for " + agent)
        if agent == "codex":
            ctx.inactive("Codex hooks", "review new hooks with /hooks in Codex")
