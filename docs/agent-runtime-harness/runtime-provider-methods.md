# `runtime.provider.*` — method contract

The serve's RPC methods to list providers, sign in, refresh, read usage, save a key and sign out. Every client
(Eternia's Mission Control, Intelligence, Chat, the phone) asks them; none keeps a provider catalog, a credential or
an OAuth flow of its own. The methods are `agent_runtime/rpc_methods/provider.py`; the work is
`agent_runtime/providers/` (its door lists the modules). Sign-in, usage and the token stores are upstream's
functions, called. Frames, error codes and the manifest: [03 — transport and wire](03-transport-and-wire.md).

Every success result carries `contract: 1`, this family's own shape number.

## Methods

| method | tier | params | does |
|---|---|---|---|
| `runtime.provider.list` | read | `persona_instance_id?` / `persona_id?` | `visibility.py::build_provider_visibility`, what `hermes harness providers --json` prints |
| `runtime.provider.models` | read | `catalog_ids` (models.dev provider ids, at most 64) | the asked entries of `agent/models_dev.py::fetch_models_dev` |
| `runtime.provider.usage` | read | `provider?`; `persona_instance_id?` / `persona_id?` | one provider's usage lane, or with no `provider` every signed-in lane (`usage_lanes/fetch.py`) |
| `runtime.provider.signin.begin` | console | `provider`; `flow?`, `profile?` | starts one sign-in on a thread of the serve (`signin.py`, drivers in `browser_login.py`) |
| `runtime.provider.signin.poll` | console | `login_id` | reads the session |
| `runtime.provider.signin.complete` | console | `login_id`, `code` | hands the pasted `code` to the driver |
| `runtime.provider.signin.cancel` | console | `login_id` | stops the driver's thread |
| `runtime.provider.reset` | console | `provider`; `credential?` | clears local cooldowns and refusals of the pool rows |
| `runtime.provider.credential.remove` | console | `provider`, `credential` | removes one pool row and its source |
| `runtime.provider.refresh` | console | `provider`; `credential?` | `hermes auth refresh`: rotates one pooled OAuth grant |
| `runtime.provider.signout` | console | `provider` | `hermes auth logout`; for Anthropic also Hermes's own grant file |
| `runtime.provider.key.set` | console | `provider`, `key`; `label?` | `auth_noninteractive.py::set_key`, as `hermes harness auth set-key --stdin` |
| `runtime.provider.env_token.remove` | console | `provider`, `variable` | upstream's `remove_provider_env_credential`, once per home whose `.env` sets it |
| `runtime.provider.configure` | console | `provider`, `auth_mode`; `base_url?` | writes `model.provider`, `model.auth_mode` and a given `model.base_url` |
| `runtime.provider.source.set` | console | `provider`, `source` | writes `providers.<provider>.credential_source`: which STORED credential turns spend |
| `runtime.provider.dependency.install` | console | `provider` | installs the provider's one missing extra into this environment (`dependencies.py`) |
| `runtime.provider.pack.activate` | console | `site_packages` (absolute) | takes in an unpacked engine pack without a restart: held, and checked file by file ([04](04-boot-and-lifecycle.md), `packs.py`) |

`provider` is lower-cased. Unknown params are ignored, except by `reset` and `credential.remove`, which refuse them.

Every method first applies what changed in the home's `.env` since its last look
(`agent_runtime/install_roots/home_env_freshness.py::refresh_home_env`), so a key another process saved or removed
counts at once. A key the serve was started with and the file never named is kept.

`signin.*`, `configure`, `source.set` and `pack.activate` answer inline. The others run on the transport's worker lane
when it has one; the reply arrives on the same `id`.

## Reply budgets

How long a client waits for each reply before it treats the call as lost. Whoever changes a bound changes its budget
here and in Eternia's `HermesProviderMethod.timeoutFor`, which holds the same numbers. A lost reply leaves the outcome
unknown.

| method | bound on the work | budget |
|---|---|---|
| `runtime.provider.models` | memory or disk cache; with neither, one models.dev download with a 15 s deadline | 20 s |
| `runtime.provider.usage` | per HTTP call 15 s (Codex, Anthropic), 10 s (OpenRouter), 8 s (Nous); Codex repeats its call once after a 401 and OpenRouter makes two; the whole read, one provider or all, ends at 15 s and a lane still out then answers `usage_read_failed` with `failure: TimeoutError` | 20 s |
| `runtime.provider.reset` | the auth store lock (15 s) and a local write | 30 s |
| `runtime.provider.credential.remove` | the auth store lock (15 s), source cleanup and a pool write | 30 s |
| `runtime.provider.refresh` | token endpoint calls under upstream's HTTP timeouts; no single bound | 30 s |
| `runtime.provider.signout` | the auth store and local files | 30 s |
| `runtime.provider.env_token.remove` | a few `.env` rewrites and pool loads, one per home | 30 s |
| `runtime.provider.key.set` | local writes; the first key of an install that names no default model also picks one, which can read a provider's catalog | 15 s |
| `runtime.provider.configure` | up to three writes of one local file | 10 s |
| `runtime.provider.source.set` | local reads and one write of one local file | 10 s |
| `runtime.provider.signin.begin` | starts the thread and answers `starting` | 15 s |
| `runtime.provider.list` | local files; with a Codex login its live model list (5 s per address, kept 5 minutes on disk); for a credential in cooldown upstream's throttled Codex quota probe | 30 s |
| `runtime.provider.signin.poll` | in-memory read | 10 s |
| `runtime.provider.signin.complete` | one line handed to the driver | 10 s |
| `runtime.provider.signin.cancel` | stops the driver's thread | 10 s |
| `runtime.provider.dependency.install` | one `uv pip install` of at most 300 s, run again after 2 s and 5 s on `os error 32`; on a resolver conflict a `pm` sync, which has no bound here | 960 s |
| `runtime.provider.pack.activate` | every file of the pack is read once, on the worker lane (0.1 to 2 s) | 10 s |

## Results

**list** — `{contract, schema: "hermes.provider_visibility/v2", providers, environment, api_keys, auth_logins,
local_llama, catalog, dependencies, active_provider_id, lanes, access, block_errors?}`. A block whose builder raised is
absent and named in `block_errors` by exception class; the rest still answers.

- `providers[]`: one per non-empty pool, `{id, credentials, credential_source, readiness}`. A credential is
  `{id, kind, index, label, auth_type, source, selected, health, token_preview, removable}`. `token_preview` is the last
  four characters, null for a value shorter than eight.
- `health.state` is `healthy`, `auth_failed`, `rate_limited`, `exhausted` or `dead`. An `env:*` token that any profile
  under the root recorded dead or refused (401/403, not 429) reads `dead` / `login_expired` in every profile: one token
  copied into several `.env` files is one credential (`credential_health.py::refused_tokens`, compared by a digest held
  in memory). The Anthropic row of `api_keys` carries `expired` by the same rule.
- `catalog[]`: every provider that can be connected, `{id, name, flows, key_var, models_dev_id, docs_url,
  disconnect_command, model_picker, auth_modes, sign_in_required, browser_login, browser_login_methods}`.
  `sign_in_required` says whether a turn needs a stored credential; read it, never guess it from `flows` or `key_var`.
  It is false for `moa`, `custom`, a keyless local runtime and LM Studio (`login_catalog.py::sign_in_required_for`).
- `credential_source`: null unless the provider declares a choice (`PROVIDER_CREDENTIAL_SOURCES`, today `anthropic`:
  `account`, `api_key`), else `{chosen, effective, sources: [{id, label, present}]}`. `chosen` null means upstream's own
  order: an env account token, then the env API key, then the stored sign-in. `effective` is what a turn spends now: the
  chosen one while it has something stored, else the other. The unchosen kind is benched, never spent on a refusal; a
  chosen kind that cannot serve while the other is saved refuses the turn `chosen_credential_unusable`.
- `dependencies`: `{sdk_free, providers: [{provider, missing, extra, installable, pack_available, pack, needed_when}]}`,
  only providers whose SDK this interpreter lacks. `extra: null` means no extra installs it: repair, not install.
  `needed_when` is `{auth_mode}` for an SDK one mode alone needs (Azure Foundry's `entra_id`), else null. In a bundle
  nothing is `installable`; `pack: {name, commit}` names the pack to download. The phone (`agent.provider_sdks: false`)
  answers `sdk_free: true` and no rows.
- A provider switched off with `providers.<id>.enabled: false` is in no pool, login, catalog row or lane and cannot be
  signed in to; both bundles switch `qwen-oauth` off.

### Provider Connections

`lanes[]` is the roster to show, each provider once: pools, then logins without a pool, then what the catalog alone
names (`provider_lanes.py`). `claude-code` and `commandcode-anthropic` are never listed. Join `credentials[]`, health and
catalog by `id`; `name` is for display. A lane carries

- `readiness`: `ready`, `signed_in_unverified`, `no_models`, `quota_exhausted`, `auth_failed`, `not_connected`; and
  `status`, the same with the selected credential's health: `connected`, `no_models`, `not_connected`, `login_expired`,
  `key_hidden_character`, `sign_in_again`, `rate_limited`, `usage_limit`, `out_of_usage`, `needs_attention`.
- `issue` (`{state, message}` of the credential that blocks a turn, else null), `active` (turns run on it now),
  `origin` (`credentials`, `login`, `catalog`).
- `kind` (`account`, `api_key`, `external`), `sign_in_methods` (flows for `signin.begin`), `accepts_key`,
  `key_modes: [{id, label, needs_key}]`, `can_sign_out`, and `account_available`, null where no login status is read.
- `add_on`, null when nothing is missing, else `{kind: "sdk" | "pack", missing, extra, needed_when, installable,
  phase: "needed" | "unavailable", pack, size_bytes}`. The size comes from the `engine-packs.json` beside the bundle and
  only when it is of this very build; without it the pack is unavailable.
- `spends`, null with nothing to spend, else `{chosen_id, options: [{id, label}], can_add}`: the effective source, the
  stored ones `source.set` takes, and one missing kind the user can add.

`access` is the whole runtime's word: `ready` when some lane can take a turn, else `reauthentication_required`,
`temporarily_unavailable`, `attention_required` or `sign_in_required`.

**reset** — `{contract, provider, credential, reset_count}`; without `credential` every visible row. It spends no grant and
does not say that a remote quota is open again.

**credential.remove** — `{contract, provider, credential, removed: true}`, and `still_in: [file…]` when other `.env` files
under the namespace root set a key of this provider, under any of its names: they are left as they are, for the person to be told. Pass the credential's exact `id`, never a label
or index, and offer it only where `removable` is true. Both methods act on the serve's own pool only; read `list` again
after them.

**dependency.install** — `{contract, provider, extra, outcome, environment, restart_required}`. `outcome`: `installed` or
`already_installed`. `environment`: `existing` (live now) or `new` (a new environment, `restart_required: true`).

**configure** — `{contract, provider, auth_mode, base_url, needs_key, written: [key…]}`. It takes no key and selects the
provider, because the mode is read only for the selected one. Only providers in `PROVIDER_AUTH_MODES` (`azure-foundry`:
`api_key`, `entra_id`).

**source.set** — `{contract, provider, source, effective, sources}`; a source with nothing stored is refused.

**key.set** — `{contract, provider, label, key_var, home, credential_source}`: names only. `key_var` is null for a `custom:`
pool, whose `label` is the row's. White space around the key is trimmed; a hidden character inside is refused
(`api_key_check.py`). The first key of a provider with a source choice records it: `account` when an account is stored,
else `api_key`. On a phone the key goes to the host's secure store, and with none bound the call is refused.

**pack.activate** — `{contract, pack, site_packages, activated}`; `activated: false` when it was on the import path already.
After `true` the session owner, the process chats run in, is looked at: an idle one is replaced by one that has the pack,
a busy one once its work is done. Copies of a pack:
[04 — boot and lifecycle](04-boot-and-lifecycle.md#before-stage-1--the-bundled-desktop-build-what-the-interpreter-is-given).

**models** — `{contract, catalog: {<id>: <models.dev's own entry>}}`, only the asked ids. An id models.dev lacks is absent;
offline with no cache, `catalog` is `{}`.

**usage** — with `provider`: `{contract, provider, display_name, active, available, account: {email, organisation, plan},
title, plan, source, fetched_at, windows: [{label, used_percent, reset_at, detail, scope}], details: [str],
unavailable_reason, credential_source}`.

- Lanes exist for `openai-codex`, `anthropic`, `openrouter` and `nous` (`usage_lanes/table.py`). Any other provider, or
  one not signed in, answers `unavailable_reason: "no_usage_source"`; a signed-in one whose read failed
  `"usage_read_failed"`, with `failure` naming the exception class or HTTP status when it raised.
- With no `provider`: `{contract, schema: "hermes.account_usage/v1", generated_at, active_provider, lanes: [view…]}`,
  what `hermes harness usage --json` prints.
- `account.email` goes to the machine's owner alone; every remote caller reads null.
- While Anthropic's effective source is `api_key` the view is `source: "api_key"` with no windows and one `details` line:
  Anthropic shows no balance to a key. `plan_windows` then holds the stored account's windows, `[]` when they cannot be
  read. Show them as not spent.

**signin.\*** — one session view:

```
{contract, login_id, provider, flow, state, needs_code,
 started_at, updated_at,                       # epoch seconds
 provider_started_at, provider_expires_at,     # the provider's own deadline, or null
 verification_uri?, user_code?,                # once the provider issued them
 error_code?,                                  # failed / cancelled
 code_refusal?}                                # awaiting_code again after a refused paste
```

`flow` is one of the lane's `sign_in_methods`; without it `device_code` where offered, else the only one.

| provider | flows |
|---|---|
| `openai-codex` | `browser` (PKCE with a listener on this computer's port 1455), `device_code` |
| `anthropic` | `paste_code` (PKCE) |
| `nous`, `xai-oauth`, `minimax-oauth` | `device_code` |

| state | meaning | client does |
|---|---|---|
| `starting` | no link yet | poll |
| `awaiting_user` | open `verification_uri`, enter `user_code` (empty for `browser`) | poll |
| `awaiting_code` (`needs_code: true`) | open `verification_uri`, copy the `code#state` it shows. `code_refusal` `code_empty` or `code_mismatch`: the last paste was not this link's and nothing was exchanged | `complete` |
| `completing` | code handed over | poll |
| `succeeded` | saved | read `list` |
| `failed` | `error_code`: `expired`, `denied`, `browser_busy`, `exchange_failed` (Anthropic did not exchange the code), `login_failed`, `unsupported_flow`, `unknown_provider` | offer another try |
| `cancelled` | `error_code: "cancelled"` | — |

A session not done after 15 minutes is `failed` / `expired` at its next poll; a finished one can be polled for 10 more.
One active session per provider. The serve logs a failure's code with its `login_id`, never the pasted code or the
driver's text.

**refresh** — `{contract, provider, credential, refreshed: true}`. With several rows `credential` is needed.

**signout** — `{contract, provider, was_signed_in, signed_in, env_tokens: [{variable, files}]}`. When the config had this
provider selected, `model.provider` goes back to `auto`. A copy of the sign-in in the account folder stays there, but no agent of
Eternia uses it any more and Connections does not list it, until a sign-in or key is saved in Connections again; the same after
`credential.remove`. `env_tokens` names what sign-out cannot clear: a variable some
`.env` under the root still sets (files relative to the root), which fills the pool again at the next load.

**env_token.remove** — `{contract, provider, variable, removed_from, signed_in, env_tokens}`. `variable` must be one
`signout` would report now, so the method cannot erase an arbitrary setting.

## Errors

`error.data.reason` is the branch point; `message` only repeats it. An operation that failed for a known reason
(`refresh_failed`, `install_failed`) answers 4090 like a conflict, not -32000
(`provider_refusal.py::ProviderRefused`, `agent_runtime/vocabulary/errors.py::reason_code`).

| code | reason | from |
|---|---|---|
| -32602 | `provider_required` | every method that needs `provider` |
| -32602 | `provider_disabled`, `provider_unsupported` (no sign-in driver), `flow_unsupported` (+`flows`) | `signin.begin` |
| -32602 | `login_id_required`; `code_invalid` (absent, over 2048 characters, or with CR, LF or NUL) | `signin.*` |
| -32602 | `key_invalid` (absent or over `max_chars`, 4096), `api_key_control_character`, `no_key_var` (no API-key variable: sign in instead) | `key.set` |
| -32602 | `auth_mode_required`, `auth_mode_unsupported`, `auth_mode_unknown` (+`auth_modes`), `base_url_invalid` | `configure` |
| -32602 | `source_required`, `source_unsupported`, `source_unknown` (+`sources`) | `source.set` |
| -32602 | `catalog_ids_required`, `catalog_ids_invalid` (+`max_ids`) | `models` |
| -32602 | `provider_unknown` | `refresh`, `signout`, `env_token.remove`, `reset`, `credential.remove` |
| -32602 | `credential_required`, `scope_unsupported` (any other parameter) | `reset`, `credential.remove` |
| -32602 | `variable_required`; `site_packages_required` | `env_token.remove`; `pack.activate` |
| 4001 | `login_not_found` | `signin.poll/complete/cancel` |
| 4001 | `credential_unknown` | `reset`, `credential.remove` |
| 4001 | `agent_unknown` (also when the two ids disagree, or the asking account may not read the agent) | `list`, `usage` |
| 4001 | `pack_not_found`: no absolute folder with an `engine-pack.json` one level up | `pack.activate` |
| 4090 | `login_in_progress` (+`login_id`), `login_not_awaiting_code` (+`state`), `service_unavailable` (no serve behind the call) | `signin.*` |
| 4090 | `host_store_unbound` | `key.set` on a phone |
| 4090 | `configure_failed` | `configure` |
| 4090 | `source_absent`, `source_failed` | `source.set` |
| 4090 | `no_credential`, `credential_ambiguous`, `credential_scope_mismatch` (another home's), `credential_locked` (a write-protected variable), `credential_shared` (another provider's pool reads the same variable), `credential_remove_failed` | `reset`, `credential.remove` |
| 4090 | `refresh_refused`, `refresh_failed`, `signout_refused`, `signout_failed` (`refused`: upstream said no, its words in `detail`; `failed`: it raised, `detail` is the exception class) | `refresh`, `signout` |
| 4090 | `env_token_unknown`, `env_token_remove_failed` (+`removed_from` so far) | `env_token.remove` |
| 4090 | `sdk_free_edition`, `dependency_not_installable` (+`missing`), `pack_required` (+`missing`, `pack`: download it instead), `environment_busy`, `install_failed` (+`extra`, `error_class`) | `dependency.install` |
| 4090 | `not_a_bundle`, `pack_unknown`, `pack_damaged` (not exactly the files `engine-packs.json` lists), `pack_held` (another program is changing it), `pack_unverified` (no lock file, or no `engine-packs.json` of this build), `pack_copy_in_use` | `pack.activate` |
| 4090 | `agent_profile_unavailable` (+`persona_id`, `profile`) | `list`, `usage` |
| -32000 | `handler_failed` (+`method`, `error_class`) | anything else; the serve logs its frames without the message |

## Credentials

No token, key or provider response body is in any result, error or log line: failures carry a reason or an exception
class, never `str(exc)`. A refusal's `detail` is upstream's operator text, masked in
`provider_refusal.py`: keys, tokens, emails and local paths hidden, an address cut to its host. The key and the pasted code travel only in their call's params. A driver's prints and log records
are dropped in its own context (`browser_login.py::quiet_current_thread`).

In a process Eternia started, no provider borrows another program's login on this computer: Claude Code's, the Qwen CLI's
and the Copilot CLI's never count as signed in and are never spent (`credential_source.py::BORROWED_LOGINS`).

Only the machine owner reads a sign-in's own name. In `runtime.provider.list`, a conversation's or a room member's
models and a refusal's `detail`, any other caller reads "Sign-in 1", "Sign-in 2" in the provider's order; a key keeps the
name a person gave it unless that holds an email (`providers/sign_in_names.py`). A credential is picked by its `id`.

## Sign-in runs inside the serve

`signin.begin` runs the driver on a thread of the serve (`signin.py::_ThreadChild`), never in a second Hermes. A cancel
or the 15-minute end raises `SignInCancelled`, a `KeyboardInterrupt`, in that thread, so upstream's own handlers run: the
Codex listener frees its port and a cancelled device-code sign-in saves nothing.

A sign-in saves the grant without choosing the provider (`set_active=False`). Two things may still set the model: an
install that names no default gets the provider's recommended one after `signin.*` or `key.set`
(`default_model.py::seed_default_model_after_signin`), and a Nous sign-in from the free tier moves a config off the free
tier's address or model.

`hermes harness auth login <provider> --json [--flow …] [--profile …]` runs the same drivers for a terminal: events
`expiry`, `code`, `pending`, `code_rejected`, then one `done` or `error`, each with `home`. It picks no default model.

A serve and that command never open a browser: `never_open_a_browser_here` registers a preferred `webbrowser` controller
that launches nothing. The client opens `verification_uri`.

Anthropic's driver is upstream's `hermes auth add anthropic --type oauth`; PKCE, state check, exchange and pool write are
upstream's. Its prints, `input()` and browser call are routed to the sign-in by context (`_SIGN_IN`), so no upstream name
is replaced and every other thread keeps the real streams.

## Google Gemini

`gemini-api` is the fork's own provider (`plugins/model-providers/gemini-api/`): an API key from Google AI Studio over
Google's OpenAI-style address. There is no Google sign-in; the key is saved with `key.set` as `GEMINI_API_KEY`
(`GOOGLE_API_KEY` is read too). Both bundles carry it, and it needs no SDK of Google's.

- `gemini` is another id: upstream's `google` plugin. Both can be installed; the catalog then names them "built in" and
  "plugin".
- `agent_runtime/provider_connections/gemini_wire.py` mends what Google's answers do differently: refusals wrapped in a
  list, thoughts sent as answer text, and tool calls without a signature (another model's), which Google refuses. The
  plugin reaches it through `agent_runtime/plugin_doors/gemini_api.py` alone.
- It asks how hard to think, never for the thoughts: Google can send them unmarked, and they would land in replies.
- A used-up daily limit answers `google_free_limit_used` (free key) or `quota_exceeded`, with the reset at midnight Pacific
  time; a refused key says so in words. Neither is tried again.
- The model list is the key's own, chat models only; `_MODELS` in the plugin stands in until it was read.

## Profiles

- `signin.begin`'s `profile` names the profile home the driver runs under, as `auth login --profile` does
  (`auth_noninteractive.py::resolve_target_home`); without it, or with `current`, the serve's own. A profile that does not
  exist is not refused. A bound auth home (`HERMES_AUTH_HOME`) still decides which `auth.json` is written.
- `list` and `usage` with an agent run inside the binding that agent's turn runs in
  (`agent_runtime/rpc_methods/provider_agent_scope.py`) and add `agent: {persona_id, persona_instance_id, profile}`. That
  binding keeps the agent's own home and spends the serve home's sign-ins.
- Every other method acts on the serve's home.
- **An agent asks the provider saved at the install.** In an agent's profile, `providers`, `custom_providers` and
  `model_catalog` are the install's, also over an entry of the same name; the model and the fallback models are the
  install's only when the profile names none (`agent_runtime/providers/configuration.py::filled_from_the_install`). The
  chat and the checks before it use this one rule, so what is checked is what is asked. It is a read view: nothing is
  written to the profile. A profile no agent record names keeps its own.

## `runtime.default_model.set` — the runtime default pair

Tier `console`. Params: `provider`, `model`; `requested_by?`, a label. Writes `model.default` / `model.provider` of the
serve's profile, which every agent without a model of its own follows. Upstream's `switch_model` judges the pick and
`save_config` writes it (`agent_runtime/providers/default_model.py`).

Result: `{contract: 1, ok, changed, profile, provider, model, api_mode, previous: {provider, model}, warning}`. The stored
pair again answers `changed: false`; a write that moves it appends the event `runtime.default_model.set`.

Refusals: `provider_required`, `model_required`, `model_rejected` (+`detail`, upstream's words) (-32602); `config_managed`, `config_unreadable`,
`shadowed_by_runtime_override` (+`pins`: an `agent_runtime.default_*` setting would win) (4090); `config_write_failed`
(+`error_class`) (-32000).

## `runtime.default_model.get` — read the runtime default pair

Tier `read`, no params, on the read lane; it writes nothing and fetches no catalog. Result: `{contract: 1, ok: true,
profile, model, provider, api_mode, model_source, provider_source}`. `model` and `provider` are null when unset or not a
safe label; a `*_source` is `model.default` / `model.provider`, `agent_runtime.default_*` or `unset`.

## `runtime.profile.identity.get` — read the serve and terminal profiles

Tier `read`, no params, on the read lane. Result: `{contract: 1, ok: true, name, cli_active_profile,
cli_active_profile_differs}`. `name` is the profile this serve runs, the one `runtime.default_model.set` writes;
`cli_active_profile` is the CLI's sticky profile, the one a bare `hermes model` in a terminal writes, read at call time. A
name that is not a safe label reads `default` (`agent_runtime/install_roots/profile_identity.py`).
