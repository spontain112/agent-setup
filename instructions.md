<!-- Global instructions for every coding agent, linked into each one by agent-setup. Keep this file non-empty: omarchy-agent-instructions writes its own header into an empty one. -->

## Shared means every agent

Several coding agents work in the same projects, and each one's built-in memory is private to it. Save anything another agent would need, such as a convention, decision, plan or handoff, where all of them read it:

- about one project: that project's shared instructions file (`AGENTS.md`, or `CLAUDE.md` where it is the only one), or a doc it points to
- true in every project: propose the line to the user for the global instructions; that file is in a public repo
- a reusable procedure: a skill in a shared `.agents/skills` folder; a project's own instructions decide which

Built-in memory is for what only you need. "Remember this" from the user means shared, unless it is about you alone.

## A long session gets tired

Judgement drops and each turn costs more as a session grows. Do the thinking work while the session is fresh. When it has run long, finish the job in hand and stop at a phase boundary. What to do there is decided by `~/.agents/skills/ask-matt/PHASE-BOUNDARIES.md`: read it and take the first yes in its tree (continue, `/clear`, `/handoff`, a subagent, `/compact` with an instruction), then tell the user which one fits. Auto compaction in the middle of a phase is not one of them. Grunt work can run longer.

## Checks for facts, examples for taste

A rule that can be right or wrong belongs in code: a test, a check, a hook or a component. Don't write it as prose. For a matter of taste, point to an example the person has chosen, rather than a rule that describes it. Where no chosen example exists, ask for one or offer two to choose from, instead of falling back on the usual choice.

- Subtract before adding: remove obsolete complexity first; build for observed needs, not speculative scale.
- Make mutations safe to repeat: consider interruption and retries, and reconcile uncertain external effects before repeating them.
- Validate at trust boundaries: check untrusted inputs and publication targets at their entry or exit, not repeatedly inside the system.
- Prove the outcome at the actual point of use; exercise the behavior, inspect the result, and state what remains unverified.
- When two fixes based on the same assumption fail, test that assumption directly before attempting another fix.
- Reduce reader load: shorten the path from question to answer and remove needless layers and hidden state.
- Before trusting a measurement, establish what it measures, its baseline, its limiting factors and its uncertainty.

## Worktrees

Make a git worktree with `python3 ~/Projects/agent-setup/hooks/worktree.py create <branch>` (use the agent-setup clone's own path if it lives elsewhere), so every worktree lands in one folder. Once its branch is merged, remove a worktree you made yourself with `git worktree remove`; anyone else's only when the user agrees.
