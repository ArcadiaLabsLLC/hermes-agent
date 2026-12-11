# feat(plugins): `on_model_catalog_fetched` — observe a provider's model catalog after it is fetched

Draft PR body, drafted by lane w1127m-hmfoot1 for row FH-UP-A-PLUGIN-SEES-EACH-FETCHED-MODEL-CATALOG.
Posted only by the owner; the code and its tests are cut on an `up/` branch once
`hermes_cli/codex_models.py` and `hermes_cli/models_reasoning_caps.py` are outside the
upstream-sync fence.

## The problem

Hermes fetches provider model catalogs (the Codex per-account catalog in
`codex_models._fetch_models_from_api`; the OpenRouter and Nous catalogs in
`models_reasoning_caps._seed_reasoning_caps`) and keeps only what it needs: a ranked slug list for
Codex, and a reasoning-capability map saved to a disk cache. The raw entries — which models exist,
which reasoning efforts each supports — are discarded after that. A plugin that wants to
show or validate reasoning-effort choices for the models the user can actually reach has no way to
see them except by re-fetching the same endpoint with the same credential, doubling traffic and
reading the credential itself.

## What this PR adds

- A new observer hook `on_model_catalog_fetched` in `VALID_HOOKS` (`hermes_cli/plugins.py`).
  Kwargs: `provider` (the provider id), `base_url` (host the catalog came from, or None), `entries`
  (the catalog entries as the fetcher parsed them, a defensive copy), `source` (`"codex"`,
  `"openrouter"`, `"nous"`).
- Fired through `invoke_hook` from the two fetch sites above, after a successful parse and after
  the existing disk-cache write, before the function returns. Observer semantics like the other
  `post_*` hooks: return values ignored, a raising callback is logged and cannot change the
  result, and nothing fires on a failed or empty fetch.
- Both call sites are additive one-liners; no return value or cache behaviour changes.

## Tests

- a registered callback receives provider, base_url and entries after a stubbed Codex catalog fetch.
- same for the OpenRouter and Nous catalog seeds, with the right `source`.
- a callback that raises: the slug list and the disk cache are unchanged.
- a failed fetch (probe not allowed, HTTP error, empty body) fires no hook.
- mutating `entries` inside the callback does not change what the fetcher returns.

## Downstream use

`hermes_cli/codex_models.py` and `hermes_cli/models_reasoning_caps.py` each carry a two-line
`# fork` hunk that calls `agent_runtime.providers.reasoning_control_catalog` (`record_control_catalog`,
`save_control_capabilities`), which keeps a per-profile-scope reasoning-control catalog. Once this
lands both files return to upstream bytes (2 files), and the fork registers one
`on_model_catalog_fetched` callback that calls the same two functions. Nothing else in the fork's
diff of these files needs it.
