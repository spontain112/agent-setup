# 2. Session start may print context, when the owner opts in

Date: 2026-12-20
Status: accepted

## Context

A new session of any agent starts without knowing which other agents run beside it on the same target, or which git worktrees of its repo are done with. Each agent can be told at session start: Claude Code and Codex read `hookSpecificOutput.additionalContext` from a session-start hook, and the Antigravity CLI (`agy`) reads `injectSteps[].systemMessage`. Tried with each of them, in and outside Herdr, the context reached the model, and a changed script needed no new trust.

Until now the session-start program (ADR 0001) printed nothing. Context changes that contract, and it brings new things into commands the owner already trusted: calls to `gh` and `herdr`, and text from other sessions in the model's context.

## Decision

- `hooks/session_start.py` stays the one program every agent runs at session start. Besides its silent tasks it runs **context tasks**, each a program in the same folder that prints plain text. It collects only their output; the silent tasks' output (the skill linker prints what it changed) is still discarded.
- It reads each agent's input and normalises it before a context task sees it: the session from `session_id` (Claude Code, Codex) or `conversationId` (agy), the project folder from `cwd`. A context task gets `{"session_id": ..., "cwd": ...}` on standard input and knows nothing about the agent.
- It wraps all context once, in the shape the input calls for: `{"injectSteps": [{"systemMessage": {"systemMessage": text}}]}` when the input has `conversationId`, otherwise `{"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}}`. With no context, or input that is neither, it prints nothing. pi gives no input and discards the output, so it gets no context.
- Context is **opt-in**: off unless the owner ran the installer with `--session-context`, which records the choice in the setup's settings file. The daily updater cannot switch it on.
- Context tasks have their own short deadline inside the session-start time limit, run without prompts, keep what finished in time, and are killed with their child processes when the deadline passes.
- Everything a context task prints that came from elsewhere (agent names, folders, branches) is untrusted: control characters are removed and every field and the whole text are capped. Terminal titles are left out.
- Scope: the agent list is Herdr's, minus this session; the worktree report covers the session's own repo only and reports candidates, never removes. A sweep of other repos is a command the owner or an agent runs on request.

## Consequences

- "Prints nothing" now holds for every target that did not opt in, and for every task that is not a context task.
- Adding a context task means adding it to `CONTEXT_TASKS`; no agent's configuration changes (ADR 0001 holds).
- agy needs an adapter of its own: an `agent-setup` group in `~/.gemini/config/hooks.json`, a file it shares with the Antigravity app, IDE and Herdr.
- A session start that opts in costs up to a few seconds more, mostly one `gh` call.
