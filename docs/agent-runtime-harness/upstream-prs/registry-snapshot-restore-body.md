# feat(tools): `ToolRegistry.snapshot()` / `restore(snapshot)` — whole-registry save and restore

Draft pull request body, not sent: upstream pull requests wait for the owner's word (`FH-UPSTREAM-PRS-REBASE-V0231`).
The code and its tests are cut on an `up/` branch then.

## The problem

`tools.registry.registry` is one process-global `ToolRegistry`. A test that registers a tool (or a
plugin that does so at import) leaves it there for every later test in the same process. The
registry already has the per-name pieces — `snapshot_registration(name, scope=)`,
`deregister(name, scope=)`, `restore_registration(...)` — and the plugin override policy has its
own `snapshot_plugin_override_policy()` / `restore_plugin_override_policy()` pair, but nothing
saves and restores the registry as a whole. So isolation has to be rebuilt per test from those
per-name calls, and each caller has to know every name it might have touched.

## What this PR adds

- `ToolRegistry.snapshot() -> RegistrySnapshot`: under the registry lock, a shallow copy of the
  global tool map, every scoped tool map, the toolset aliases, the plugin override policy, and
  the current generation. Entries are shared, not deep-copied (a `ToolEntry` is not mutated after
  registration).
- `ToolRegistry.restore(snapshot)`: under the lock, replaces those maps with copies of the
  snapshot's and bumps the generation (never rewinds it), so every generation-keyed cache built
  after the snapshot is invalidated rather than served stale; the check-fn cache is invalidated
  too.
- Both are additive: no existing method changes behaviour.

## Tests

- register a throwaway tool after `snapshot()`, `restore()` → the tool is gone from
  `get_all_entries()` and `get_definitions()`.
- replace an existing tool after `snapshot()`, `restore()` → the original handler dispatches.
- scoped registration and a toolset alias are both rolled back.
- `generation` after `restore()` is greater than before it (a cache keyed on the old generation
  misses).
- a snapshot taken, the registry mutated twice, restored twice → idempotent.

## Downstream use

A pytest fixture: `snap = registry.snapshot(); yield; registry.restore(snap)`. Until this lands
the fork's fixture (`tests/_downstream/tool_registry_scope.py`) marks the registry before the test and removes or puts back
per name afterwards.
