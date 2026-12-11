# Fork extraction runbook

How a fork feature on the [fork feature map](fork-feature-map.md) moves into its own folder. Owner 2026-12-11,
to the coordinator: "can we reuse the extraction runbook or make one for python? ... same shape as upstream.
python pacakge non uv?". Row `RT-PKG-THE-RUNTIMES-FLAT-MODULES-MOVE-INTO-THEIR-DOMAIN-PACKAGES`, task
`TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES`.

## The shared rules: Eternia's runbook

These hold here as written in `EterniaLauncher/docs/development/CAPABILITY_EXTRACTION_AND_PAGE_PULL_RUNBOOK.md`,
read by heading; this file does not restate them:

- "Feature, capability and page": a feature is one job behind one door.
- "Sort every piece before it moves": dead (reason `unreached` or `legacy`), copy, badly built (here
  "needs rewrite"), clean (here "good"). Dead code and losing copies are deleted with their tests, badly
  built code is rebuilt lean, only good code moves whole. Here the sort is
  [`fork-feature-sort.yaml`](fork-feature-sort.yaml) and the `does` lines are
  [`fork-features.yaml`](fork-features.yaml).
- "One feature at a time": one lane per feature with helper agents, from its sort to its close-out; a spent
  lane hands back a slice plan of at most 15 lines.
- "No legacy paths": a retired way just stops working; no migration, no compatibility reader.
- Eternia's `docs/agent_context/WORK_TRACKING.md`, "Starting a row" step 6: every row is checked for legacy.

## What differs in Hermes

- **Extracting means a folder and a facade.** A feature's flat modules move into its home on the map
  (`agent_runtime/<feature>/`), and `<feature>/__init__.py` is its facade, as upstream's `AGENTS.md`
  "Packages and Python shape" lays out: a docstring naming each module's job, `__all__` as the surface,
  no behaviour. Topic modules import one another, never their own facade.
- **A plain Python package.** No uv workspace, no own `pyproject.toml`: the folder ships in the one wheel.
- **No re-export shims.** The old flat path is deleted in the move; every importer, test and doc is
  repointed in the same slice (`AGENTS.md`: "internal paths are not API").
- **Move-only commits.** A good file moves by `git mv` in a commit that changes nothing else but imports,
  so `git log --follow` keeps its history; rewrites land in their own commits.
- **Upstream reaches only facades.** An upstream file's fork line imports the feature's facade, never one
  of its modules. Upstream lines are never edited or deleted; a fork line inside an upstream file goes only
  when the fork code it calls is deleted, and the [upstream footprint ledger](../planned/upstream-footprint-ledger.md) is updated with it.
- **Fork route first.** A fix or a move tries a fork-owned seam before any upstream edit, tests included;
  an upstream edit names what was tried.
- **Gates.** Each slice runs `scripts/prepush.sh` green before it is handed to `main`, and the map's
  `python scripts/fork_feature_map.py --check` stays green (redraw with `--write` after any sort or move).
- **Tests under the cap.** Hermes tests run through `scripts/run_tests.sh` under
  `timeout 1200 systemd-run --user --scope -q -p MemoryMax=12G`, `-n 8` at most.
- **The whole-frame pipeline waits.** Files sorted `delete-dead: legacy` into the per-call reads stay until
  `RT-PKG-HERMES-STOPS-SENDING-THE-WHOLE-FRAME-ONCE-ETERNIA-READS-EVERYTHING-BY-CALL` closes: Eternia's
  Mission Control still reads the frame. A move skips them.
