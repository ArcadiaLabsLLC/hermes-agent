# feat(config): public `iter_env_refs(text)` and `config_credential_env_refs(raw)` — name the env vars a config references

Draft pull request body, not sent: upstream pull requests wait for the owner's word (`FH-UPSTREAM-PRS-REBASE-V0231`).
The code and its tests are cut on an `up/` branch then.

## The problem

The `${VAR}` / `${env:VAR}` grammar the config loader expands lives in two private names in
`hermes_cli/config.py` (`_ENV_REF_RE`, `_env_ref_var_name`), and the walk that finds which env names a
credential field references lives in `terminal_backends/local_env_policy.py`
(`_config_credential_env_refs`). A plugin that must treat exactly those env names as credentials (for
example when it builds an MCP server's stdio environment) has to import all three privately, or copy
the grammar and drift from the loader.

## What this PR adds

- `hermes_cli.config.iter_env_refs(text)`: yields `(token, env_name)` for each `${...}` in `text`,
  `env_name` being the env var it reads or `None` for a non-env secret source — the loader's own
  parse, so callers never re-implement it.
- `terminal_backends.local_env_policy.config_credential_env_refs(raw_config)`: the existing walk under
  a public name, documented to take the RAW (unexpanded) config.
- Additive; the private names keep working and the loader calls the public parse itself.

## Tests

- `iter_env_refs("a-${env:X}-${vault:y}")` yields `X` for the first and `None` for the second.
- `config_credential_env_refs` returns the names under credential fields and skips `mcp_servers`.

## What the fork drops when it merges

`agent_runtime/upstream_doors/cli_home.py::config_env_ref_pattern`, `config_env_ref_var_name` and
`config_credential_env_refs` call the public names; their rows leave
`tests/fixtures/import_layers_grandfathered.json`.
