# 1. Agent-neutral hooks with per-agent adapters and a single clone

Date: 2026-12-05
Status: accepted

## Context

The agent setup has to behave the same in Claude Code, Codex and pi, on Omarchy, macOS, WSL and native Windows. The owner does not want to be tied to one agent, and one target (Work WSL) may only accept files copied in by hand.

Claude Code offers a ready-made distribution format, the plugin: hooks, skills and a manifest in one installable unit. Making the plugin the product was the obvious alternative.

## Decision

- Each hook is a standalone Python program (standard library only) with one contract: a JSON object on standard input, the result as an exit status or a JSON object on standard output. It accepts the input shape of every supported agent and locates nothing relative to its own path.
- Each agent gets a thin adapter that only wires the agent to those hooks: settings entries for Claude Code, a hooks file for Codex, small extensions for pi. No agent is the default.
- A target has one clone of this repo. Every adapter on that target points at that clone, and the installer writes the wiring.
- A Claude Code plugin manifest may exist in the repo as one more adapter for places where a plugin is the only permitted route. It is not the product and is not used on the owner's own targets.

## Why not a Claude Code plugin as the product

- A plugin reaches Claude Code only. Codex and pi would need a second copy of the same logic, or would go without.
- Plugins are copied into a per-agent cache, so two agents on one target could run different versions of a hook. A single clone cannot disagree with itself.
- The hook logic would be shaped by one agent's plugin format; switching the main agent would mean a rewrite.
- A plugin cannot be placed file by file into a folder structure that a restricted environment dictates. A relocatable file can.

## Consequences

- Hooks must stay free of agent-specific assumptions; anything agent-specific belongs in an adapter.
- The installer has to merge into each agent's own configuration and recognise its own entries on a re-run.
- Nothing finds Python for a hook that was copied by hand or installed as a plugin; the installer does that only for installed targets.
- Do not "simplify" this into a Claude Code plugin. The plugin form is an adapter over the same hook files.
