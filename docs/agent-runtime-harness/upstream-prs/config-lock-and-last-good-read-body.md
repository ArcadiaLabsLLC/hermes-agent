# feat(config): public `config_lock()` and `last_loaded_config(path)` — read the last good config under the writer's lock

Draft PR body, drafted by lane w1127m-hmupdoors1 for row FH-UP-CONFIG-SHARES-ITS-LOCK-AND-LAST-GOOD-READ.
Posted only by the owner; the code and its tests are cut on an `up/` branch when the owner says.

## The problem

`hermes_cli/config.py` keeps `_LAST_EXPANDED_CONFIG_BY_PATH`, the last config that parsed for each
path, so a half-edited YAML never drops the user's overrides. Writers publish it under `_CONFIG_LOCK`.
Code outside the module that needs the same "last good" view (a plugin classifying which env names
the config references, or one writing plugin settings beside `save_plugin_setting`) can only import
the two private names, so any rename in a release breaks it silently at import time.

## What this PR adds

- `config_lock()`: returns the module's in-process config lock (the `RLock` writers already hold),
  documented as the lock to hold around a read-modify-write of `config.yaml` in-process.
- `last_loaded_config(path=None)`: under that lock, the last successfully loaded expanded config
  for `path` (default `get_config_path()`), or `None` when nothing has parsed yet. Read-only:
  callers must not mutate it.
- Both are additive; `_CONFIG_LOCK` and `_LAST_EXPANDED_CONFIG_BY_PATH` stay as they are.

## Tests

- `last_loaded_config()` returns the previous good config after the file is rewritten as broken YAML.
- `config_lock()` is the lock `save_config` holds (a second thread blocks while it is held).

## What the fork drops when it merges

`agent_runtime/upstream_doors/cli_home.py::config_last_expanded` and the `_CONFIG_LOCK` half of
`plugin_config_write_lock` call the public names; the two W0-G6 rows for `hermes_cli.config`
`_CONFIG_LOCK` and `_LAST_EXPANDED_CONFIG_BY_PATH` leave the fixture.
