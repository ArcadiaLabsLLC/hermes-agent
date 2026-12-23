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
- **Only tests you really need** (owner 2026-12-22: "remember to only keep tests you really need", "anything
  non consumption or secuirty should probably just go"). A test stays when it holds something a person, a device
  or an agent gets, or access, accounts, approvals, secrets, money or lost messages. Any other is deleted when
  met, with its fixtures and lists, and so is the weaker of two for one effect; say in one line what it checked
  and what holds that now, or "nobody needs it". A rule of the second kind never loses its only test. Until the
  module split is done the import and layer counts, the upstream-footprint ledger and what a landing or a
  generated contract needs stay too. Upstream's own test files are not touched.
- **Every test is checked for speed and optimised hard, new ones above all** (owner 2026-12-22:
  "all tests especially new need to be checked for optimization issues and be aggresively optimised").
  Before a new or changed test lands, time it (`--durations=10`) and look for the usual waste: set-up built
  again for each case that could be shared; real waiting (a sleep, a timer, a timeout waited out); a real
  process, server, install or git call where a recorded answer proves the same; a boot or import the case
  does not need; the whole tree walked or parsed by one test alone; more data or cases than the effect needs.
  Fix it in the same change. A slow test met elsewhere is fixed there if small, else filed as a row.
  Speed never comes from checking less: the test keeps its verdict and still goes red on its breakage,
  security and timing tests included. Never raise a time limit to hide a slow test, and never call a time-out
  load without timing the file on a quiet box. A hand-back names the seconds of each new or changed test
  file, before and after.
- A new test has a strict speed limit (owner 2026-12-22: "any new test added gets timed and gets a strict
  speed limit"): **2 s for one test, 15 s for all tests of one new file**, its own set-up counted, compile
  and process start not, timed alone. A slower one does not land. Tests that need a real serve or session
  owner share one start for the file. One that truly cannot be faster says on itself why, its time and its
  own limit, and the hand-back names it first. The limit is for new tests and for tests a change rewrites;
  older ones over it are filed or fixed, slowest first.
- **Every test run has a short cutoff** (owner 2026-12-22: "tests need to be run with reasonably short cutoff timers so it's not hanging forever after a lane write code that hangs by accident").
  The 30 s per test (set in `tests/_downstream/conftest_plugin.py`) and the 300 s per file stay on; never pass a
  longer `--timeout` or `--file-timeout` for a whole run. Every
  test command gets a `timeout` of about three times what those files take on a quiet box, not the longest value
  allowed. A run that prints nothing new for longer than its slowest test needs is looked at, never waited out.
  A cutoff that fires is a finding: name the test, find what it waits for and fix that; it is never answered by
  running again with a longer limit. A test or file that truly needs longer (a real session owner's start)
  declares it on itself, `@pytest.mark.timeout(N)`, with the reason.
