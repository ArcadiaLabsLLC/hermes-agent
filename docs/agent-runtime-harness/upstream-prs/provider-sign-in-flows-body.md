# feat(auth): public names for the provider OAuth flows a host app drives without a terminal

Draft PR body, drafted by lane w1127m-hmdoors-providers-3 for row FH-UP-PROVIDER-SIGN-IN-FLOWS-ARE-PUBLIC.
Posted only by the owner; the code and its tests are cut on an `up/` branch when the owner says.

## The problem

The Codex, xAI, MiniMax and Nous logins already take `open_browser`, `on_verification` and
`on_expiry`, so a host app (a desktop client, a phone, a dashboard) can show the link and code
itself. But each flow, and the two store writes that follow it, is reachable only by a private
name: `_codex_device_code_login`, `_codex_browser_login`, `_save_codex_tokens`,
`_xai_oauth_device_code_login`, `_minimax_oauth_login`, `_nous_device_code_login`,
`_sync_nous_pool_from_auth_store`, and `_persist_provider_state_to_store` at `_auth_file_path()`.
A host that drives them breaks on any rename.

## What this PR adds

- `hermes_cli.auth_flows` (or the same names exported from each `auth_*` module): `codex_device_code_login`,
  `codex_browser_login`, `save_codex_tokens`, `xai_device_code_login`, `minimax_oauth_login`,
  `nous_device_code_login`, `sync_nous_pool_from_auth_store`, each the existing function under a public name
  with its keyword arguments documented.
- `persist_provider_state(provider_id, state, *, set_active)`: saves a fresh login to the active
  auth store (`_persist_provider_state_to_store` at `_auth_file_path()`), choosing the inference
  provider only when `set_active`.
- `auth_file_path()` and `global_auth_file_path()`: the active and the shared auth store paths, so a
  caller can stamp the stores' revisions without reading a credential.
- Additive; the private names stay as aliases inside their modules.

## Tests

- Each public name is the function its private alias names, and `persist_provider_state(..., set_active=False)`
  leaves the active provider unchanged.

## What the fork drops when it merges

The eight doors in `agent_runtime/_upstream_doors.py` under "provider sign-in flows" and
`auth_store_paths` call the public names; their eleven W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json`.
