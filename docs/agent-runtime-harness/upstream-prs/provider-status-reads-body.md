# feat(auth): public reads for a pooled credential's health and the status box's labels

Draft PR body, drafted by lane w1127m-hmdoors-providers-3 for row FH-UP-PROVIDER-STATUS-READS-ARE-PUBLIC.
Posted only by the owner; the code and its tests are cut on an `up/` branch when the owner says.

## The problem

`hermes auth list` and `hermes status` already classify a pooled credential (401 vs 429 vs
exhausted, and when it retries) and label the configured model, provider and API keys. A
dashboard or host app that shows the same facts must say them the same way, but each read is
private: `agent.credential_pool._exhausted_until`,
`hermes_cli.auth_commands._classify_exhausted_status`, `_format_exhausted_status`,
`_display_source`, `hermes_cli.status._configured_model_label`, `_effective_provider_label`,
`_first_env_value` and `hermes_cli.status_auth._API_KEYS`.

## What this PR adds

- `agent.credential_pool.exhausted_until(entry, *, sole_credential=False)`.
- `hermes_cli.auth_commands.classify_exhausted_status(entry)`, `format_exhausted_status(entry)`,
  `display_source(source)`.
- `hermes_cli.status.configured_model_label(config)`, `effective_provider_label()`,
  `first_env_value(names)`, and `hermes_cli.status_auth.api_key_registry()` (a copy of `_API_KEYS`).
- Additive; the private names stay as aliases inside their modules.

## Tests

- Each public name answers what its private alias answers for an exhausted, a dead and a
  healthy pool row, and `api_key_registry()` keeps the registry's order.

## What the fork drops when it merges

The eight doors under "credential health and the status box" in
`agent_runtime/_upstream_doors.py` call the public names; their eight W0-G6 rows leave
`tests/fixtures/import_layers_grandfathered.json`.
