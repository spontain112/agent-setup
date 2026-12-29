# Cool down automatic updates and use harness-specific command decisions

## Context

A background fetch should not immediately change the code a later session runs. An old Git commit date does not establish how recently a change became available. Also, Claude Code and Codex implement different PreToolUse permission decisions.

## Decision

- Fetch at most daily; record the exact upstream snapshot and the time this clone first observed it. Apply only after seven full days, only via a fast-forward to that snapshot while it is still an ancestor of the current upstream. Later commits must age separately; a rewrite invalidates the receipt. An urgent, verified security fix may be manually fast-forwarded and installed following explicit owner approval, not by an automatic exception.
- Register the existing command guard for Claude Code and Codex; preserve omp's current adapter. Claude Code and omp ask for approval. Codex denies detected risky commands because its documented PreToolUse `ask` result is unsupported. The owner performs a blocked command themselves, rather than asking the agent to evade the hook.
- The guard is a heuristic, not a sandbox. Keep runner permissions and the harness's normal approvals in place. Hook trust and actual live delivery remain deployment verification steps.

## Consequences

Automatic changes are slower but bounded to known snapshots, not moving branches. An urgent exception requires a human decision. Codex cannot offer equivalent interactive approval through this hook until its contract supports it.
