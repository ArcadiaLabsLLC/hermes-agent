# Git discipline in the fork

Eternia's `EterniaLauncher/docs/agent_context/GIT_DISCIPLINE.md` holds in this repository as written:
a locked worktree of your own cut from a neutral cwd (hermes's parent folder is `.worktrees/` beside the
clone, owner 2026-10-18: there `pm/install_states.py` sees that a tree was removed and may reclaim its install
state at once, while one of a tree elsewhere, outside the Hermes data root, waits until it was unused for
`worktrees.install_state_retention_days`, 14 by default), never `git stash`, commit your own paths, done means
on `origin/main`, push every branch with unmerged work (owner 2026-11-01). Who lands and what a red means is Eternia's
`EterniaLauncher/docs/agent_context/LANDING.md` (the coordinator lands, owner 2026-12-07; no red holds
a landing, the lane names every red it lands with, owner 2026-12-06). What differs here:

- **Every push to `main` is a landing and runs `bash scripts/prepush.sh <tests>` first**, naming the
  tests that reference a shared symbol you changed (`grep -rl <name> tests/`). It is a command, not a
  hook (the one hook, `post-merge`, re-installs the shared skills: `docs/downstream-development.md`). Its budgets, deadlines, whole-run cap and owed steps: `Harness_Brain/50 — Agent Handoffs/Running
  the tests.md`, "prepush". A step that only ran long on a busy box asks for no row (Eternia
  `PRE_PUSH_LANES.md`, first rule; owner 2026-11-22).
- **Never commit in the primary checkout**: a developer install's serve runs from its tree.
  Commit in a worktree and push `HEAD:main`.
- **MOVE and CHANGE never share a commit.**
- **Upstream is integrated by a history-preserving merge in a worktree, never a rebase or per-file
  copies** (`Harness_Brain/30 — Decisions/0006`); how: `Harness_Brain/50 — Agent Handoffs/Merging upstream.md`.
