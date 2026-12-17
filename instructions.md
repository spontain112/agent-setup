<!-- Global instructions for every coding agent, linked into each one by agent-setup. Keep this file non-empty: omarchy-agent-instructions writes its own header into an empty one. -->

## Shared means every agent

Several coding agents work in the same projects, and each one's built-in memory is private to it. Save anything another agent would need, such as a convention, decision, plan or handoff, where all of them read it:

- about one project: that project's shared instructions file (`AGENTS.md`, or `CLAUDE.md` where it is the only one), or a doc it points to
- true in every project: propose the line to the user for the global instructions; that file is in a public repo
- a reusable procedure: a skill in a shared `.agents/skills` folder; a project's own instructions decide which

Built-in memory is for what only you need. "Remember this" from the user means shared, unless it is about you alone.

## A long session gets tired

Judgement drops and each turn costs more as a session grows. Do the thinking work while the session is fresh. When it has run long, finish the job in hand, write a handoff where the next session reads it, and ask for a clean start. Don't lean on auto compaction to carry you. Grunt work can run longer.
