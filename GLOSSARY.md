# Agent setup

One portable setup for coding agents: the same hooks, shared skills and global instructions for every agent on every target the owner works in.

## Language

**Owner**:
The person whose targets a clone serves. Everyone who installs the agent setup is the owner of their own install.
_Avoid_: user, maintainer, author

**Agent setup**:
The part of the owner's setup that concerns coding agents: the hooks, skill sharing and global instructions. It travels to every target, and it is what this repo holds.
_Avoid_: dotfiles, my setup, hooks (when the whole is meant)

**Hook**:
A check that runs around an agent's file edits or commands. Each hook is written once and is the same for every agent and every target.
_Avoid_: plugin, guard (for hooks in general)

**Adapter**:
The agent-specific wiring that makes one agent run the hooks. No agent is the default; each supported agent has its own adapter.
_Avoid_: plugin (when any agent is meant), integration

**Target**:
An operating environment the agent setup must work in: Linux, macOS, WSL, or native Windows. One laptop can hold two targets (native Windows and WSL).
_Avoid_: machine, device, OS

**Session context**:
What a session is told when it starts, besides its own instructions: the other agents running and the worktrees of its repo that look done with. Printed by context tasks of the session-start program, when the owner opted in.
_Avoid_: startup context, banner
