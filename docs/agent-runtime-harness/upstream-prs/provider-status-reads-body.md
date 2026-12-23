# feat(auth): public reads for a pooled credential's health and the status box's labels

Draft pull request body, not sent: upstream pull requests wait for the owner's word (`FH-UPSTREAM-PRS-REBASE-V0231`).
The code and its tests are cut on an `up/` branch then.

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

The doors `exhausted_until` to `status_api_keys` in `agent_runtime/upstream_doors/credentials.py` call the
public names; their rows leave
`tests/fixtures/import_layers_grandfathered.json`.
