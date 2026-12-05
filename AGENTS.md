# agent-setup

One portable setup for coding agents on every target. `README.md` describes how it works; vocabulary follows `GLOSSARY.md`.

## Conventions

- Hooks are standalone Python files using only the standard library, Python 3.9 or newer. They must run on Linux, macOS, WSL and native Windows.
- Every change comes with a test. Run `python3 -m unittest discover -s tests` before finishing.
- This repo is public. Commit nothing specific to one machine or to the work environment.
- The daily updater skips a clone that has local changes, new files included. Commit and push finished work so the other targets receive it.

## Agent skills

### Issue tracker

Specs and issues are GitHub issues in this repo, managed with the `gh` CLI. See `docs/agents/issue-tracker.md`. The repo is public, so its issues are too: write nothing personal or specific to the work environment in an issue or a comment. `.scratch/` holds the earlier local spec and tickets as a private archive; it is in `.gitignore` and is never committed or quoted.

### Triage labels

The five default labels, applied as GitHub labels. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.
