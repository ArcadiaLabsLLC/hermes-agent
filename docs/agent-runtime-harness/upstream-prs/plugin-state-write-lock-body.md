# feat(plugins): public `locked_plugin_state(path)` — the plugin-state writer lock for callers beside `save_plugin_setting`

Draft pull request body, not sent: upstream pull requests wait for the owner's word (`FH-UPSTREAM-PRS-REBASE-V0231`).
The code and its tests are cut on an `up/` branch then.

## The problem

`hermes_cli/plugins_state.py` serializes plugin-state read-modify-write across threads and processes
with `_locked_plugin_state(path)` (a sibling lock file plus a per-path `RLock`). A plugin that writes
its own settings into the same file has to take that lock to avoid lost updates, and today can only
reach it by its private name.

## What this PR adds

- `locked_plugin_state(path)`: the existing context manager under a public name, documented with the
  lock order `save_plugin_setting` uses (this lock, then the config lock).
- Additive; `_locked_plugin_state` stays as an alias inside the module.

## Tests

- Two processes writing different keys through `locked_plugin_state` both keep their key.

## What the fork drops when it merges

`agent_runtime/upstream_doors/cli_home.py::plugin_config_write_lock` calls the public name (with
`config_lock()` from `config-lock-and-last-good-read-body.md`); its row leaves
`tests/fixtures/import_layers_grandfathered.json`.
