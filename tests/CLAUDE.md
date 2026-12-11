# tests/ — the fork's test guide

Fork-owned; `tests/AGENTS.md` is upstream's and is not read (owner 2026-10-16). Running tests:
`Harness_Brain/50 — Agent Handoffs/Running the tests.md`, read before running anything.

- Never edit an upstream test file (one present in `upstream/main`); a fork test is a new file, usually
  `*_downstream.py` beside the upstream one.
- An upstream test red because of the fork gets a row with a reason under `tests/_downstream/id_markers/`
  (`fork_marks.py`, `posix_marks.py`, or the release's `upstream_reds_v*.py`).
- `tests/_downstream/` loads in every test process: an edit there is a session-chain edit
  (`Running the tests.md` says when it lands).
- Deleting a public name adds a row to `tests/agent_runtime/test_tombstone_registry.py`.
- A gate test lands with its killing mutation named and its red recorded in the commit body.
- Wait on events or `tests.waiting.wait_until`; never a wall-clock sleep.
