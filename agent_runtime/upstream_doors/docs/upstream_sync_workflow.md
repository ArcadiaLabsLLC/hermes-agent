# How a release merge is checked against these doors

The merge itself, step by step, is `Harness_Brain/50 — Agent Handoffs/Merging upstream.md`; this page says only what
guards the doors.

- **`tests/agent_runtime/test_upstream_doors_door.py`** resolves every private upstream name the doors read:
  the ones listed in `tests/fixtures/import_layers_grandfathered.json`, `scripts/god_file_update_door.py` and
  `scripts/god_file_door_operations.py`. When upstream renames one, the red names the door file and the name. It is a
  `gate` test, so the release merge's landing gate always runs it:
  `scripts/run_tests_bundled.sh --since-merge <merge-sha> tests`.
- **`scripts/upstream_sync_gate.py`** runs a fixed set of lanes and ends in one line, `UPSTREAM_SYNC_GATE PASS` or
  `UPSTREAM_SYNC_GATE FAIL`, after a JSON block with each command's tail:
  1. `scripts/run_tests_bundled.sh tests`;
  2. `python -m hermes_cli.main harness verify --mode temp-root --json --skip-tests` in an empty scratch home;
  3. `python scripts/memory_report.py --against origin/main`: what changed in memory, also said in plain lines above the last
     one. It starts a Hermes of its own in a scratch home, once of each commit;
  4. `flutter test test/features/mission_control --reporter=compact` in the Eternia checkout, with `--include-launcher` or
     when a changed path is under `agent/`, `agent_runtime/`, `hermes_cli/harness_` or `tools/`.

  Name the Eternia checkout with `--launcher-root` or `ETERNIALAUNCHER_ROOT`: with that lane on and neither given the
  gate stops with exit 2. `--base-ref <ref>` decides the changed paths. `--dry-run` prints the lanes and runs nothing;
  `--fail-fast` stops at the first red; `--simulate-broken-seam` adds a failing import first, to show that the gate
  goes red.

  Lane 1 compares with `origin/main`, not with the merge: on a merge that has not landed it selects
  nearly the whole tree. Use `--since-merge`, above, for the release gate.
