# agent-setup

One portable setup for coding agents on every target: the same hooks, shared skills and global instructions for every agent installed there. Vocabulary follows [GLOSSARY.md](GLOSSARY.md); the main design decision is recorded in [docs/adr](docs/adr).

## Install

Requires Python 3.9 or newer, nothing else.

```
git clone <this repo> ~/Projects/agent-setup
cd ~/Projects/agent-setup
python3 install.py            # report what would change
python3 install.py --apply    # make the changes
```

- With no arguments nothing is changed.
- Only agents that are installed on the target are wired.
- Every file the installer edits is first copied to `<name>.bak.<timestamp>` next to it.
- The Python interpreter that runs the installer is written into the commands the agents run. Run the installer with the interpreter the hooks should use, and run it again if that interpreter or the clone moves.
- A command the installer writes does nothing when its program is gone: when the clone is moved or deleted, the hooks, the session-start program and the status line go quiet and no write is blocked, until the installer is run again from the new place.
- Running it again is safe: it recognises its own entries and changes nothing when everything is in place. A program of another tool is never taken for one of its own, also not when it has the same file name.
- It ends with a list of anything that is inactive on this target, and why.
- The global instructions file is linked into place, so it always shows what is in the clone. Where a link cannot be made it is copied, and the next install refreshes the copy. `AGENT_SETUP_NO_LINKS=1` forces copies. Only on native Windows does the installer have to try whether it may create links: it makes one in the system's temporary folder and removes it, also in a dry run.

## Optional Herdr integrations

Install the Herdr terminal CLI and open each agent once to create its configuration folder.
Run these commands from this clone on a machine that uses Herdr.

```
python3 install.py --herdr           # preview the normal setup plus Herdr
python3 install.py --herdr --apply   # apply both
herdr integration status
```

The installer uses `herdr --skill` to create `~/.agents/skills/herdr/SKILL.md`.
It leaves an existing skill or link in place and reports differences. The normal
session-start linker makes the skill available to Claude Code.

The installer checks Claude Code, Codex, pi, omp, Antigravity CLI, Copilot CLI
and OpenCode in their default config folders. It uses the installed Herdr version
to generate missing or outdated integrations. For Claude Code and Codex it
generates the hook in a temporary home and merges the session entry into the
real settings. This preserves Codex's hook setting and replaces paths from a
previous home. Review new Codex hooks with `/hooks`.

Run the same command after adding an agent or updating Herdr. The daily
updater runs the normal installer without `--herdr`. Terminal preferences and
session data stay outside this repo.

## Layout

```
hooks/        the hooks, the session-start program and its tasks, and the worktree command: standalone Python programs, one file each
statusline/   the Claude Code status line, a standalone Python program
instructions.md   the global instructions every agent reads
adapters/     files an agent loads to reach the hooks (added with the agents that need them)
installer/    the installer's parts (see below)
install.py    the installer's entry point
tests/        the test suite
docs/adr/     decision records
docs/agents/  how agents use the issue tracker (GitHub issues), the triage labels and the domain docs in this repo
AGENTS.md     instructions for agents working in this repo (CLAUDE.md points at it)
GLOSSARY.md   the vocabulary used in this repo
```

`hooks/` is independent of the rest: it can be copied somewhere on its own.

## Hooks

A hook is one Python file using only the standard library. It reads one JSON object on standard input and finds nothing relative to its own path, so it runs from any folder it is copied to. Every hook accepts the input of all supported agents: the written path comes from `tool_input.file_path` (Claude Code), `tool_input.path` (pi, omp) or the file lines of a patch in `tool_input.command` (Codex, omp): `*** Add File:` and `*** Move to:`. Any setup problem, such as input it cannot read, results in a silent allow.

| Hook | Runs | Result |
| --- | --- | --- |
| `hooks/skills_guard.py` | before a file write | exit 0 allows; exit 2 blocks, with the explanation on standard error |
| `hooks/command_guard.py` | before a shell command or a piece of code | exit 0; asks in Claude Code and omp, denies in Codex, otherwise silent |

**Skills guard.** Blocks a write that would create a new skill directory in an agent's private skills folder (`.claude/skills`, `.codex/skills`, `.pi/agent/skills`, `.omp/agent/skills`, `.omp/skills`, `.gemini/config/skills`, `.hermes/skills`) and names the shared skills folder (`.agents/skills`) to use instead. Under the home folder it always acts; inside a project only when that project already has `.agents/skills`. Allowed: a skill directory that already exists, the agent-managed folders `synced`, `.trash` and `.system`, and any path that resolves through a link into the shared skills folder. When it blocks a new skill in a project's `.claude/skills`, the message also names the command that makes Claude Code read the project's shared skills folder (`skills_link.py project`, below). It names the clone as `<agent-setup clone>`: the guard does not know where the clone is.

**Command guard.** Asks the owner before a command deletes files recursively, pushes to a remote or merges a pull request. Wired to Claude Code, Codex and omp. Claude Code and omp ask; Codex blocks detected commands because its [PreToolUse hooks](https://learn.chatgpt.com/docs/hooks#pretooluse) do not support `ask`. In Codex, the owner performs a blocked command themselves; the agent must not bypass the guard.

- It takes a shell command from `tool_input.command`, or Python or JavaScript from `tool_input.code` with `tool_input.language`. Its hook-specific answer has one line per finding, such as `pushes to a remote: git push origin main`. Codex input is identified by its documented `turn_id`.
- It reads a command the way a shell does. Options in another order, quotes, chains, `sudo`, `xargs`, `bash -c`, `ssh`, `$(...)`, here-documents and git aliases do not hide a command, and a commit message that mentions `git push` is not taken for one.
- Deleting covers `rm -r`, `find -delete`, `git clean`, `git rm -r`, `git worktree remove --force`, `rsync --delete`, `rimraf`, the Windows commands, and library calls such as `shutil.rmtree` and `fs.rm` with `recursive`. Merging covers `gh pr merge` and the same through GitHub's API.
- In code, every string that reads as such a command counts, also one that is only printed or written to a file.
- It does not see a command that is not written out: one in a script file or a Makefile, or one put together from variables. It is a question to the owner, not a sandbox.

## Session start

Each agent has one session-start entry, and it runs `hooks/session_start.py`. That file is the session-start program, not a hook in the glossary's sense: it checks no file edit, and it lives in `hooks/` only because it is wired the same way. It decides what happens when a session starts: it runs the tasks in its `TASKS` list, each a Python program in the same folder, and, when the owner opted in, the context tasks in `CONTEXT_TASKS` (see Session context below). To add a task, add it to a list; no agent's configuration changes. It discards what silent tasks print, gives all tasks together 20 seconds, skips a task that is missing, fails or takes too long, and always exits 0.

| Task | Does |
| --- | --- |
| `hooks/skills_link.py` | links every skill in `~/.agents/skills` into `~/.claude/skills` |
| `hooks/self_update.py` | fetches daily in the background; applies an observed snapshot only after seven full days |
| `hooks/context_agents.py` | context task: the other agents Herdr runs |
| `hooks/context_worktrees.py` | context task: worktrees of this session's repo that look done with |

An adapter for another agent wires its session-start event to `ctx.hook_command("session_start.py")`, the same way it wires a hook. (`hook_command` and `set_hook` are named after the folder and the agents' configuration key; they serve the session-start program too.)

**Session context.** With `python3 install.py --session-context --apply`, each Claude Code, Codex, omp and Antigravity CLI session starts knowing which other agents run in Herdr and which worktrees of its repo look done with. It is off by default; `--no-session-context` turns it off again. The choice is kept as `session_context` in `~/.config/agent-setup/settings.json`, so the daily updater's runs keep it. The decision and its limits are in [ADR 0002](docs/adr/0002-session-start-may-print-context.md).

Without the opt-in the session-start program does not read the agent's input. With it, it reads that input as UTF-8 for at most 2 seconds (`session_id` from Claude Code, Codex and omp, `conversationId` from agy, the project folder from `cwd`) and hands each context task `{"session_id": ..., "cwd": ...}`. The context tasks run beside the silent tasks with 6 seconds of their own (`AGENT_SETUP_CONTEXT_TIMEOUT`), never prompt, and are killed with their child processes when time is up; what the others printed is kept. Their text is joined, capped and printed once as `hookSpecificOutput.additionalContext` (Claude Code, Codex, omp) or `injectSteps[].systemMessage` (agy). With nothing to say it prints nothing. pi starts the program without input and discards its output, so pi gets no context. Names, folders and branches are cleaned and capped before they reach a model; terminal titles are left out. The context tasks and the worktree command find `git`, `gh` and `herdr` only in absolute folders on `PATH`, never in the current folder, so a repo cannot plant a program of that name.

- `context_agents.py` runs only inside Herdr (`HERDR_ENV=1`). It lists `herdr agent list` minus this session, found by session id or by its pane (`HERDR_PANE_ID`).
- `context_worktrees.py` reports linked worktrees of the session's repo as candidates, and removes nothing: a folder that is gone; a branch whose newest pull request (from `gh`) is merged, or closed without merging, with no commit after that pull request's head; a detached checkout already in the main branch. Its warning (candidates only, ask the user) comes before the rows. It leaves out locked worktrees and those this session, the folder a sweep is run from or another Herdr agent works in, ignores inherited `GIT_DIR` and `GIT_WORK_TREE`, and counts uncommitted files (`node_modules` aside), saying so when git cannot tell. Without `gh` it reports what needs no GitHub. A sweep of other repos is a command to run on request: `python3 hooks/context_worktrees.py --all <repo or folder of repos>...`.

**Worktree command.** `hooks/worktree.py path <branch>` prints where a new worktree goes, and `hooks/worktree.py create <branch> [--base <ref>]` creates it there, through `herdr worktree create` inside Herdr and `git worktree add` otherwise. A new branch starts at the commit, or `--base`, of the checkout the command is run from. Every worktree lands in `<root>/<repo>/<branch>` (the repo named after its main checkout, unsafe characters turned into `-`, a name Windows reserves such as `aux` prefixed with `_`, a taken name numbered). The root is Herdr's `~/.herdr/worktrees` inside Herdr and by default; outside Herdr, `worktree_root` in `~/.config/agent-setup/settings.json` names another. The global instructions point agents at it.

`hooks/worktree.py list` shows the current repo's checkouts, including the main checkout. To list repos checked out directly under a folder, use `hooks/worktree.py list --under <folder>`. The command reports each checkout's branch, local change status, last commit subject, and path. Git finds the linked checkouts even if they live elsewhere. The list works without Herdr and does not change any checkout.

**Skill linker.** Codex, pi and omp read the shared skills folder themselves; Claude Code only reads `.claude/skills`, so each shared skill is linked into it. The linker links what is missing, leaves anything already there alone, and removes its own links whose skill is gone. It does nothing when Claude Code is not installed, prints only what it changed, and always exits 0. Links are symbolic links, and directory junctions on native Windows, which need no administrator rights.

Shared skills inside a project are set up by hand, once per project:

```
cd <project>
python3 ~/Projects/agent-setup/hooks/skills_link.py project
```

This creates `.agents/skills` at the root of the project (the git root when there is one) and points `.claude/skills` at it. It refuses when `.claude/skills` already holds skills; move them into `.agents/skills` first.

**Updater.** A fix pushed from one target reaches the others without action. At the first session start of the day, when the clone is clean and tracks an upstream branch, a background run fetches without blocking startup. The exact candidate commit is recorded with its first local observation time in the Git directory. Only after seven full days does it fast-forward to that commit, provided it still descends from local HEAD and is an ancestor of the current upstream. Newer commits do not inherit its cooldown; rewritten upstream history starts a new observation. The installer is then applied again with the recorded interpreter. Commit dates are not treated as publication dates.

**Urgent security updates:** The owner can review a verified advisory and the precise fix, explicitly approve an exception, then manually fast-forward to the reviewed commit and run `python3 install.py --apply`. The background updater never makes this exception on its own.

It is skipped silently when the clone has local changes (new files included), when the fetch fails or takes longer than 60 seconds, and when a fast-forward is not possible; then the owner pulls by hand. The day of the last try is kept in the clone's `.git/agent-setup-last-update` and written before the fetch, so a target that is offline tries again the next day, not at every session start. Delete that file to have the next session start try again. It never asks for a password or passphrase, prints nothing and always exits 0.

Unlike the hooks, the updater finds the clone from its own path: it acts only when it sits in the `hooks/` folder of a git clone that has `install.py` at its root. Copied by hand or installed as a plugin, it does nothing. Setting the `AGENT_SETUP_NO_UPDATE` environment variable to anything turns it off; the test suite does that, so running the tests never updates the clone they run in.

## Global instructions

No skills are kept in this repo; every skill comes from its own source and is installed into the shared skills folder.

`instructions.md` is linked to the file each installed agent reads: `~/.claude/CLAUDE.md` (Claude Code), `~/.codex/AGENTS.md` (Codex), `~/.pi/agent/AGENTS.md` (pi), `~/.omp/agent/AGENTS.md` (omp), `~/.gemini/GEMINI.md` (Gemini CLI). Each link points straight at the clone.

| Found at that place | The installer |
| --- | --- |
| nothing | links it |
| a link to somewhere else | repoints it; the file it pointed at is not touched and not backed up. When that file's content differs from `instructions.md`, the report says so and names the file, which is left in place |
| a file with identical content | replaces it by the link, no backup |
| a file with other content | copies it to `<name>.bak.<timestamp>`, then replaces it, and says so in the report |

None of the agents set up here needs `~/.agents/AGENTS.md`, so the installer never creates it (omp reads it only when it has no file of its own). Some other agents do read it, and Omarchy's `omarchy agent instructions` treats it as the one shared file it links every agent's instructions to. Where it exists (an earlier setup or Omarchy put it there) it is handled by the same rules and ends up as a link to `instructions.md`, so no second version of the instructions stays behind and Omarchy's links reach the same file. Omarchy writes its own header into that shared file when it is blank, which would leave the clone with local changes, so `instructions.md` is never left empty.

**Project instructions in Gemini CLI.** Codex, pi and omp read a project's `AGENTS.md` themselves, and Claude Code reads it through a `CLAUDE.md` that imports it. Gemini CLI looks only for `GEMINI.md` unless its settings name other files, so the `gemini_context_file` step adds `AGENTS.md` and `GEMINI.md` to `context.fileName` in `~/.gemini/settings.json`, keeping any names already there. Gemini CLI's hooks are not wired yet.

**Copies.** A copied instructions file that no longer matches the clone is treated as a file with other content: backed up, then replaced.

## Status line

`statusline/status_line.py` is the Claude Code status line, in two rows. Row one: user@host, folder name (the home folder as `~`), git branch with `*` when there are uncommitted changes and arrows for commits ahead of and behind the upstream (the short commit when HEAD is detached), then tokens in use, a bar of the context window (green below 50%, yellow from 50, red above 80) and the window size. Row two: model name, the plan's spend limit and five-hour and seven-day usage, the session's cost and the effort level. It reads the JSON object Claude Code gives a status line command on standard input, leaves out every part whose input is missing, and needs only Python and git.

```
agent-setup │ main* │ Opus │ 42% 84k/200k
```

## How the installer is put together

```
install.py                     parses --apply, --herdr and --session-context, runs every step, prints the report
installer/context.py           Context: what every step works with
installer/<agent>.py           one module per agent: how to merge an entry into that agent's configuration
installer/hook_entries.py      merging or removing one hook entry, shared by the agents whose configuration has the same shape
installer/extension_files.py   the files that make an agent load extensions from the clone, shared by pi and omp
installer/links.py             link a file from the clone into the home folder, or copy it
installer/steps/<name>.py      one module per step
```

**A step** is a module in `installer/steps/` with a `run(ctx)` function. `install.py` discovers the modules in that folder and runs them in name order; there is no list to register a step in. A step does one thing, does not depend on another step having run, does not import another step (what two steps share lives in a module outside `installer/steps/`), and must be safe to run again. To add something to the setup, add one file there.

**The context** (`ctx`) gives a step:

- `ctx.repo`, `ctx.home`, `ctx.python`, `ctx.apply`: the clone, the home folder, the recorded interpreter, and whether changes are applied.
- `ctx.session_context`, `ctx.session_context_flag`, `ctx.settings_file`: whether session context is on (this run's flag, else the recorded choice), the flag itself (`None` when not given), and the setup's settings file.
- `ctx.agent_folder(agent, *parts)`: the agent's configuration folder, or `None` when the agent is not installed (already reported as inactive).
- `ctx.show(path)`: a path for the report, with the home folder shown as `~`.
- `ctx.program_command(*parts)`: the command line that runs a program in the clone with the recorded interpreter. The command exits 0 and prints nothing when the program's file does not exist (see below).
- `ctx.hook_command(script)`: `ctx.program_command("hooks", script)`.
- `ctx.runs_program(command, *parts)`: whether an existing command is this setup's entry for that program (see below).
- `ctx.runs_hook(command, script, legacy)`: the same for `hooks/<script>`, or a legacy program it replaces.
- `ctx.edit_json(path, mutate, what)`: merge into a JSON file. It reports the change, and on `--apply` backs the file up and writes it. It writes nothing when the result is equal to what is there, which is what makes a second run a no-op. Returns whether the file changed (or would).
- `ctx.backup(path)`: copy a file aside before its first edit in this run (for steps that edit something other than JSON).
- `ctx.change(description)` and `ctx.inactive(what, why)`: lines for the final report.

A step never writes when `ctx.apply` is false.

**The written command.** An agent treats exit status 2 from a hook that runs before a write as "block", and that is also the status of an interpreter that cannot find its script. So the installer never writes `<python> <script>`. It writes

```
<python> -c "import os,runpy,sys;p=sys.argv[1];sys.argv=sys.argv[1:];os.path.isfile(p) and runpy.run_path(p,run_name='__main__')" <script>
```

which runs the script as a program when it exists, with its standard input, output and exit status unchanged, and otherwise exits 0 without output. The text works in sh, cmd and PowerShell.

An existing command is this setup's own when it names the program's path in a clone (`.../hooks/<script>`) and either has the form above, from any clone with any interpreter, or is the plain `<python> <script>` form that earlier versions wrote, with a script in the current clone or in a folder called `agent-setup`. Such an entry is replaced in place by the current command. Anything else with the same file name belongs to another tool and is left alone.

**An agent module** holds what is specific to one agent's configuration. `installer/claude_code.py` has `set_hook(ctx, event, script, matcher, timeout, legacy)`, which makes Claude Code's user settings run a hook exactly once and leaves every other entry alone (the merge itself is `installer/hook_entries.py`, shared with Codex). A step for Claude Code is then a few lines; see `installer/steps/claude_code_skills_guard.py`.

`installer/codex.py` has the same `set_hook` for Codex's user hooks file (`~/.codex/hooks.json`), with an optional `status_message`. Codex needs three things from the owner that the installer only reports, under "Inactive":

- Hooks must be turned on: `hooks = true` under `[features]` in `~/.codex/config.toml`. The installer reads that file and never edits it.
- The status line: Codex builds it from a list of built-in items under `[tui]` in `~/.codex/config.toml`, not from a program. The report gives the `status_line = [...]` line to put there when it is missing or different; the list is `STATUS_LINE` in `installer/codex.py`, laid out like the Claude Code status line.
- Codex runs a new or changed hook only after it has been trusted once. The report says so whenever a run adds or changes a Codex entry (or would); start Codex and approve the hooks when it asks.

`installer/pi.py` has `set_extension(ctx, adapter, name)`, which makes pi load one extension from `adapters/pi/`. pi loads every `.ts` file in `~/.pi/agent/extensions`, so the installer writes a small file there that imports the extension from the clone and hands it the recorded interpreter and the hooks folder. The extensions themselves stay in the clone and follow its updates. A file of the same name with other content is replaced after a backup (`<name>.bak.<timestamp>`, which pi does not load); other extensions are left alone. If the clone moves, pi reports at startup that it cannot load these files until the installer is run again; tool calls are not blocked.

`installer/omp.py` has the same `set_extension` for omp's extensions folder (`~/.omp/agent/extensions`) and `adapters/omp/`; its files are called `agent-setup-<adapter>`. Both use `installer/extension_files.py`.

Steps so far:

| Step | Does |
| --- | --- |
| `claude_code_skills_guard` | Claude Code runs the skills guard before `Write`, `Edit` and `NotebookEdit`; replaces an entry for the earlier `skills-guard` script |
| `claude_code_session_start` | Claude Code runs `hooks/session_start.py` when a session starts, is resumed or is cleared; other `SessionStart` entries are left alone |
| `codex_skills_guard` | Codex runs the skills guard before every tool call (the guard picks out the `apply_patch` writes); replaces an entry for the earlier `skills-guard` script |
| `codex_session_start` | Codex runs `hooks/session_start.py` when a session starts or is resumed; other `SessionStart` entries are left alone |
| `pi_skills_guard` | pi runs the skills guard before `write` and `edit`; replaces an earlier `skills-guard.ts` extension |
| `pi_session_start` | pi runs `hooks/session_start.py` when a session starts or is resumed |
| `omp_skills_guard` | omp runs the skills guard before `write`, `edit` and `apply_patch` |
| `omp_command_guard` | omp runs the command guard before `bash`, `eval` and a push by its `github` tool |
| `omp_context_status` | omp shows how full the context window is, in numbers |
| `omp_session_start` | omp runs `hooks/session_start.py` when a session starts, is switched to or is cleared, and gets the session context |
| `herdr` | With `--herdr`, install the shared skill and integrations for detected agents |
| `session_context` | With `--session-context` or `--no-session-context`, records the choice as `session_context` in `~/.config/agent-setup/settings.json`; other settings there are kept |
| `agy_session_start` | With session context on, the Antigravity CLI runs `hooks/session_start.py` when a session starts: an `agent-setup` group in `~/.gemini/config/hooks.json`, which the Antigravity app, IDE and Herdr share; other groups are left alone. Turning session context off removes the group |
| `global_instructions` | links `instructions.md` to each installed agent's global instructions file (see above) |
| `gemini_context_file` | Gemini CLI reads `AGENTS.md` as well as `GEMINI.md`: both names are added to `context.fileName` in `~/.gemini/settings.json`, other names and settings are kept (see above) |
| `claude_code_status_line` | Claude Code shows the status line from the clone; this setup's own earlier entry is updated and keeps its other options; a different status line that was there before is replaced and stays in the settings backup |
| `retired_okf_validate` | takes OKF validate, a hook this setup no longer has, out of Claude Code, Codex and pi; other entries and extensions are left alone |
| `codex_status_line` | reports the `status_line` line to put under `[tui]` in `~/.codex/config.toml` when it is missing or different (see above); the file itself is not edited |

## pi adapter

`adapters/pi/` holds two extensions. Each passes one pi event to a hook and translates the answer; none decides anything itself.

| Extension | pi event | Does |
| --- | --- | --- |
| `skills-guard.ts` | `tool_call` for `write` and `edit` | runs `hooks/skills_guard.py`; exit 2 blocks the call with the hook's explanation |
| `session-start.ts` | `session_start` (startup, resume) | starts `hooks/session_start.py` without waiting for it |

A missing interpreter or hook, any other exit status or a timeout lets the call through unchanged.

## omp adapter

`adapters/omp/` holds four extensions. omp also loads pi's extensions, but pi's do not fit: omp's `session_start` event does not say why the session started, its `edit` can create a file through a patch, and it can give the model session context.

| Extension | omp event | Does |
| --- | --- | --- |
| `skills-guard.ts` | `tool_call` for `write`, `edit` and `apply_patch` | runs `hooks/skills_guard.py`; exit 2 blocks the call with the hook's explanation |
| `command-guard.ts` | `tool_call` for `bash`, `eval` and `github` | runs `hooks/command_guard.py` and asks the owner about what it finds. Without a yes the call is blocked, also where nobody can be asked: `omp -p` and subagents |
| `session-start.ts` | `session_start`, `session_switch`, `session_clear` | starts `hooks/session_start.py` without waiting for it; not in a subagent |
| | `before_agent_start` | waits for the session context, if any, and adds it to the first prompt as a message that omp does not show |
| `context-status.ts` | the end of a turn, and whatever starts, clears, compacts or switches a session | shows the context window as a status, such as `32% 321k/1M`; runs no hook |

omp's `eval` can run a shell command without a `bash` call, so the command guard reads the cell's code. A `bash` call the cell makes comes by as a call of its own and is not asked about twice. omp's own `bash.patterns` prompts are separate: a rule there for the same command asks once more.

The skills guard sees what a tool call names. It does not see a file that a `bash` command writes; that holds for every agent. As with pi, anything that goes wrong lets the call or the prompt through unchanged.

## Tests

```
python3 -m unittest discover -s tests
```

Standard library only. Every test runs a program as a subprocess, the way an agent or the owner would, with a temporary folder standing in for the home folder (`tests/support.py`), and checks exit status, output and resulting files. The pi and omp extensions are loaded by `tests/pi_driver.mjs` and `tests/omp_driver.mjs`, stand-ins for the agents run with `node`; those tests are skipped where `node` is missing or cannot load `.ts` files (before Node 22.18). The suite runs on GitHub for Linux, macOS and Windows on every push; Linux and macOS must pass, Windows reports without blocking.
