# Agent setup

One portable setup for coding agents: the same hooks, shared skills and global instructions for every agent on every target the owner works in.

## Language

**Agent setup**:
The part of the owner's setup that concerns coding agents: the hooks, skill sharing, global instructions and the owner's own skills. It travels to every target, and it is what this repo holds.
_Avoid_: dotfiles, my setup, hooks (when the whole is meant)

**Hook**:
A check that runs around an agent's file edits. Each hook is written once and is the same for every agent and every target.
_Avoid_: plugin, guard (for hooks in general)

**Adapter**:
The agent-specific wiring that makes one agent run the hooks. No agent is the default; each supported agent has its own adapter.
_Avoid_: plugin (when any agent is meant), integration

**Desktop setup**:
The Omarchy-specific configuration of the desktop, terminal and shell. It stays on the Omarchy machine and is not part of this repo.
_Avoid_: dotfiles, my setup

**Target**:
An operating environment the agent setup must work in: Omarchy, macOS, WSL, or native Windows. One laptop can hold two targets (native Windows and WSL).
_Avoid_: machine, device, OS

**Work WSL**:
The WSL target on the current work laptop, the only place there where hooks may be introduced.
_Avoid_: work laptop, work machine
