# `runtime.provider.*` — method contract

The serve RPC methods a client uses to list providers, sign in, refresh, read
usage and sign out. Registered by `agent_runtime/rpc_methods/provider.py`; the
work is `agent_runtime/providers/account.py` and `agent_runtime/providers/signin.py`.
Every method wraps an existing implementation — none adds OAuth or usage logic.
Frames, error codes and the manifest follow [03 — transport and wire](03-transport-and-wire.md).

Every success result carries `contract: 1` (this family's own shape number,
like `runtime.media.*`'s). Adding a method grows the manifest set without
moving `RPC_CONTRACT_VERSION`.

## Methods

| method | tier | params | wraps |
|---|---|---|---|
| `runtime.provider.list` | read | `persona_instance_id?` / `persona_id?` | `build_provider_visibility()` (`hermes harness providers --json`) |
| `runtime.provider.models` | read | `catalog_ids` (list of models.dev provider ids, at most 64) | `agent/models_dev.py::fetch_models_dev()` — the engine's own models.dev cache (memory → disk cache under the home → network), called, not edited |
| `runtime.provider.usage` | read | `provider`; `persona_instance_id?` / `persona_id?` | `agent.account_usage.fetch_account_usage`; Nous via `get_nous_portal_account_info` + `build_nous_credits_snapshot` |
| `runtime.provider.signin.begin` | console | `provider`; `flow?`, `profile?` | one sign-in on a thread of the serve: `run_browser_login`, the `agent_runtime/providers/browser_login.py` driver table `hermes harness auth login <provider> --json` also runs |
| `runtime.provider.signin.poll` | console | `login_id` | the session the driver's NDJSON events feed |
| `runtime.provider.signin.complete` | console | `login_id`, `code` | hands `code` to the driver's pasted-line reader |
| `runtime.provider.signin.cancel` | console | `login_id` | stops the driver's thread where it stands |
| `runtime.provider.reset` | console | `provider`, optional `credential` id | Clear local status via the pool's `reset_status` or `reset_statuses` |
| `runtime.provider.credential.remove` | console | `provider`, `credential` id | Remove one visible row and suppress re-seeding through upstream's `find_removal_step` |
| `runtime.provider.refresh` | console | `provider`; `credential?` (index, id or label) | `hermes auth refresh` (`auth_refresh_command`) |
| `runtime.provider.signout` | console | `provider` | `hermes auth logout` (`auth_logout_command`) |
| `runtime.provider.key.set` | console | `provider`, `key`; `label?` | `agent_runtime/providers/auth_noninteractive.py::set_key` (what `hermes harness auth set-key --stdin` runs), called, not edited: the key variable through the credential choke point `credential_lifecycle.save_provider_env_credential`, or a manual pool entry for a `custom:` pool; for a phone, which has no process to spawn |
| `runtime.provider.env_token.remove` | console | `provider`, `variable` | upstream's `env:*` removal (`remove_env_value` + pool `remove_index`), once per home whose `.env` sets it |
| `runtime.provider.configure` | console | `provider`, `auth_mode`; `base_url?` | `agent_runtime/providers/account.py::provider_configure`: writes `model.provider`, `model.auth_mode` (and `model.base_url`) on the bound provider home's `config.yaml` through the round-trip YAML writer — only a provider `PROVIDER_AUTH_MODES` declares, only a declared mode, no secret (a `needs_key` mode is keyed through `auth set-key`); it selects the provider because the mode is read only for the selected one |
| `runtime.provider.source.set` | console | `provider`, `source` | `agent_runtime/providers/account.py::provider_source_set`: writes `providers.<provider>.credential_source` on the bound provider home's `config.yaml` through the round-trip YAML writer — only a provider `PROVIDER_CREDENTIAL_SOURCES` declares, only a declared source with a credential stored; chooses which STORED credential turns spend (`agent_runtime/providers/credential_source.py`) and selects nothing else (not `model.provider`: that is `configure`) |
| `runtime.provider.dependency.install` | console | `provider` | `agent_runtime/providers/dependencies.py`: `uv pip install` of the provider's one extra into this runtime's environment; `pm` sync (new generation) only on a resolver conflict |
| `runtime.provider.pack.activate` | console | `site_packages` (absolute) | `agent_runtime/providers/packs.py`: takes in an unpacked provider pack this bundle offers (its `engine-pack.json` names a pack in `bundle-manifest.json` `packs`), held and checked file by file against `engine-packs.json` ([04](04-boot-and-lifecycle.md)), so the SDK imports without a restart |

`provider` is lower-cased. Unknown params are ignored.

Every method first applies the bound home `.env`'s change since its last look to the serve's environment
(`agent_runtime/install_roots/home_env_freshness.py::refresh_home_env`), so a key `hermes harness auth set-key` or `auth remove`
wrote from another process is answered at once, never after a restart; a key the serve was launched with and the
file never named is kept.

`list`, `models`, `usage`, `key.set`, `refresh` and `signout` run on the transport's worker lane
when it has one (`RpcContext.spawn_reply`); the reply arrives on the same `id`.

## Reply budgets

How long a client waits for each method's reply before it treats the call as
lost. Each budget sits past the bound this runtime puts on the work, so a reply
the runtime will still send is never given up on. A change to a bound in the
middle column changes its budget in the same commit; the Launcher reads this
table (`HermesProviderMethod.timeoutFor`).

| method | bound on the work | budget |
|---|---|---|
| `runtime.provider.models` | memory or disk cache read; on a cold home with no cache, one models.dev fetch under `requests.get(…, timeout=(5, 10))` behind upstream's singleflight lock | 20 s |
| `runtime.provider.usage` | every usage fetch in `agent/account_usage.py` is an HTTP call with `timeout=15.0`; Nous reads `hermes_cli/nous_account.py` with `timeout=8` | 20 s |
| `runtime.provider.reset` | Clear local status under the auth store lock | 30 s |
| `runtime.provider.credential.remove` | Source cleanup and a pool write under the auth store lock | 30 s |
| `runtime.provider.refresh` | `hermes auth refresh`: token endpoint calls under upstream's HTTP timeouts; no single bound, and a lost reply leaves the outcome unknown | 30 s |
| `runtime.provider.signout` | `hermes auth logout`: as refresh | 30 s |
| `runtime.provider.env_token.remove` | a few `.env` rewrites and pool loads, one per home | 30 s |
| `runtime.provider.key.set` | one `.env` rewrite (or one pool save) and the config mirrors the choke point reconciles, all local; on a phone each is a host secure-store write | 15 s |
| `runtime.provider.configure` | up to three round-trip YAML writes of one local file | 10 s |
| `runtime.provider.source.set` | local credential-presence reads and one round-trip YAML write of one local file | 10 s |
| `runtime.provider.signin.begin` | starts the sign-in thread and answers in state `starting` without waiting on it | 15 s |
| `runtime.provider.list` | local files, plus — only for a credential in cooldown — upstream's throttled Codex quota probe (`_probe_codex_quota_restored`, `timeout=10.0`, after an expired-token refresh) | 30 s |
| `runtime.provider.signin.poll` | in-memory session read | 10 s |
| `runtime.provider.signin.complete` | one line handed to the driver | 10 s |
| `runtime.provider.signin.cancel` | stops the driver's thread | 10 s |
| `runtime.provider.dependency.install` | one `uv pip install` bounded at 300 s, re-run twice on `os error 32` (2 s, 5 s), or a `pm` sync | 960 s |
| `runtime.provider.pack.activate` | every file of the pack is read once, on the worker lane (0.1 to 2 s) | 10 s |

## Results

**list** — the `hermes.provider_visibility/v2` envelope
`{contract, schema, providers: [{id, credentials: [{id, kind, index, label, auth_type,
source, selected, health, token_preview}]}], environment?, api_keys?,
auth_logins?, local_llama?, catalog?, dependencies?, lanes?, active_provider_id, access?, block_errors?}`. `catalog` rows are the
real login catalog plus `browser_login: bool` and `browser_login_methods:
[flow…]`. Every catalog row carries `sign_in_required: bool` — whether a turn on the
provider needs a stored credential (true for anthropic, openai-codex and every keyed remote, OAuth or
cloud-SDK provider; false for `moa`, `custom`, the managed `llamacpp` runtime and LM Studio, whose
default endpoint is loopback and whose key is optional). Its one owner is
`agent_runtime/providers/login_catalog.py::sign_in_required_for`; a client reads it, never derives it
from `flows`/`key_var`. `token_preview` is at most the last four characters.
An `env:*` credential whose token any profile under the namespace root recorded dead or
`auth_failed` (401/403; a 429 does not count) reads `health: {state: "dead", reason:
"login_expired", …}` in every profile: one `.env` token copied into several profiles is
one credential (`refused_tokens` in `agent_runtime/providers/credential_health.py`,
matched by a sha256 digest held in memory only). The `api_keys` Anthropic row carries
`expired` from the same fold.
Each `providers[]` row carries `credential_source`: for a provider
`PROVIDER_CREDENTIAL_SOURCES` declares (today `anthropic`: `account` "Claude
account", `api_key` "API key") `{chosen, effective, sources: [{id, label,
present}]}`, else null. `chosen` is `providers.<id>.credential_source` (null =
unset: the provider's own ladder, where an env `ANTHROPIC_API_KEY` wins);
`effective` is the source a turn spends now (null with nothing stored) — the
chosen one while it has a credential stored, else the other; `present` is
"a credential of this family is stored". Read it instead of inferring from the
pool rows: with the choice unset a stored key prunes the account rows, and
with it set the unchosen family's rows stay listed but benched.
`dependencies` (owner ruling 2026-10-15) is `{sdk_free, providers: [{provider,
missing: [distribution…], extra, installable}]}` — only providers this
interpreter cannot run for lack of their SDK. `extra: null` means no extra
installs it (a core dependency: repair, not install). An SDK-free profile
(`agent.provider_sdks: false`, the phone edition) answers `sdk_free: true` and
no rows. Each row also carries `pack_available` and `pack`: in a bundle (the Eternia
Harness) nothing is `installable` — the runtime never installs — and a provider whose
extra a provider pack carries (`packaging.packs.provider-<extra>`) answers
`pack_available: true, pack: {name, commit}`; the Launcher downloads that pack. Outside
a bundle `pack` is null. Each row also carries `needed_when`: null for an SDK the
provider cannot run without, or `{auth_mode}` for one it needs only in that mode
(owner ruling 2026-10-16: `azure-foundry` reports `azure-identity` with
`needed_when: {auth_mode: entra_id}`, offering the `provider-azure-identity` pack; an
api-key Foundry turn is never refused for it). The mode table is
`_PROVIDER_MODE_PACKAGE_REQUIREMENTS` in `agent_runtime/providers/runtime_environment.py`.

### Provider Connections (RPC revision 10)

Use `lanes[]` for the visible roster, including login-only and unconfigured providers.
`agent_runtime/providers/provider_lanes.py::provider_lanes` joins the same read by provider id.
Keep the existing `block_errors` check for incomplete reads. Each lane carries

- `status` from readiness and the selected credential's health. Values are `connected`,
  `no_models`, `not_connected`, `login_expired`, `key_hidden_character`, `sign_in_again`,
  `rate_limited`, `usage_limit`, `out_of_usage` and `needs_attention`. A signed-in
  unverified catalog keeps its specific `readiness`.
- `kind` (`account`, `api_key` or `external`), `sign_in_methods` (flow ids for
  `signin.begin`), `accepts_key`, `key_modes: [{id, label, needs_key}]`, `can_sign_out`
  and nullable `account_available` for a singleton login.
- `add_on` is null when nothing is missing. Otherwise it carries `kind` (`sdk` or
  `pack`), `missing`, `extra`, `needed_when`, `installable`, `phase` (`needed` or
  `unavailable`), `pack` and `size_bytes`. Pack size comes from the matching sealed
  `engine-packs.json` beside the bundle. Missing or mismatched sizes are null and
  make the pack unavailable. The install adapter owns download progress.
- `spends` is null without an effective spending source. Otherwise
  `{chosen_id, options: [{id, label}], can_add}` names the effective choice, stored
  options for `source.set` and any missing family the user can add.

Join `providers[].credentials[]` by provider id. Pass the credential's exact `id` to
the two console methods below. Read `removable` before offering removal. A display index or label cannot identify a destructive
write. Both methods act only on the serve's own pool. Omit all profile and agent
selectors. Read `list` again after the reply.

**reset** — `{contract, provider, credential, reset_count}`. Omitting `credential`
clears local status across visible credentials. A supplied id limits the reset to
one. This does not rotate a grant or guarantee a remote quota has reopened.

**credential.remove** — `{contract, provider, credential, removed: true}`. Source
cleanup follows the pool's registered removal step. Other credentials stay in place.

**dependency.install** — `{contract, provider, extra, outcome, environment,
restart_required}`. `outcome` ∈ `installed`, `already_installed`;
`environment` ∈ `existing` (in place: live for this runtime) or `new` (a new
environment generation: `restart_required: true`).

**configure** — `{contract, provider, auth_mode, base_url, needs_key, written: [key…]}`; refusals
`provider_required`, `auth_mode_required`, `auth_mode_unsupported` (the provider has one implicit
mode), `auth_mode_unknown` (+ `auth_modes`), `base_url_invalid` (not http(s)), `configure_failed`
(+ the exception class).

**source.set** — `{contract, provider, source, effective, sources: [{id, label, present}]}`
(`effective` and `sources` as `list`'s `credential_source`); refusals `provider_required`,
`source_required`, `source_unsupported` (the provider declares no sources), `source_unknown`
(+ `sources`), `source_absent` (+ `source`: nothing of that family is stored — sign in or paste
the key first), `source_failed` (+ the exception class).

**key.set** — `{contract, provider, label, key_var, home}`: names only, never the key
(`key_var` is the variable written, null for a `custom:` pool, whose `label` is the pool entry's).
The key travels only in this call's params — on a phone the in-process wire, never argv, a socket
or a log — and no reply, refusal or failure frame carries it. On a phone (`sys.platform` android /
ios) the home `.env` and `auth.json` are host secure-store slots and no plaintext file is written;
with no host store bound the call refuses `conflict` / `host_store_unbound` rather than write one.
Refusals: `provider_required`; `key_invalid` (absent, blank, over 4096 chars, or holding CR, LF or
NUL; `data.max_chars`); `no_key_var` (`invalid_params`: an unknown provider, or one with no API-key
variable — sign it in instead); anything else is `handler_failed` with the exception class only.

**pack.activate** — `{contract, pack, site_packages, activated}`; `activated: false`
when the pack was already on the import path. After `activated: true` the process the chats run in is looked at in the
background: an idle one is replaced by one that has the pack, a busy one once its work is done.

**models** — `{contract, catalog: {<catalog id>: <that id's models.dev entry>}}`, only
the asked ids (never the whole registry). An id the registry lacks is absent, not an error;
an empty registry (offline on a cold home) answers `{contract, catalog: {}}`. The entry is
models.dev's own provider object (`id`, `name`, `models: {<model id>: {…}}`, …), the same
bytes a desktop reads from the home's `models_dev_cache.json`, so a client keeps one parse.
`catalog_ids` absent → `invalid_params` / `catalog_ids_required`; not a list of non-empty
strings, or more than 64 → `invalid_params` / `catalog_ids_invalid` (`data.max_ids`).

**usage** —
`{contract, provider, available, source, title, plan, fetched_at,
windows: [{label, used_percent, reset_at, detail, scope}], details: [str],
unavailable_reason}`. Times are ISO-8601. With no usage source for the
provider (or not signed in): `{contract, provider, available: false,
unavailable_reason: "no_usage_source"}`. A Nous portal failure reads
`available: false` with `unavailable_reason` = the exception class name.
The upstream snapshot's `raw` body is never sent.
Every view carries `credential_source` (`list`'s block; null off the table).
While a provider's effective source is `api_key` (Anthropic), the view is
`available: true`, `source: "api_key"`, `windows: []`, `unavailable_reason:
null`, `details: ["Monthly API credits are spent by this key; the balance is
not readable with an API key — see Console › Billing"]` (Anthropic exposes no
credit balance to a user key), plus `plan_windows: [window…]` — the Account's
plan windows read with the stored grant passed explicitly, `[]` when no grant
is stored or the read failed; the Launcher shows them as "Plan limits — not
spent while the API key is chosen". `plan_windows` is absent otherwise. The
argv `hermes harness usage --json` lanes carry the same two keys
(`agent_runtime/providers/usage_source.py` serves both doors).

**signin.\*** — one session view:

```
{contract, login_id, provider, flow, state, needs_code,
 started_at, updated_at,            # epoch seconds
 verification_uri?, user_code?,     # once the provider issued them
 error_code?,                       # on failed / cancelled
 code_refusal?}                     # awaiting_code again after a refused paste
```

`flow` is one of the catalog row's `browser_login_methods`: `device_code`,
`browser` (Codex loopback PKCE) or `paste_code` (Anthropic PKCE). `begin`
without `flow` picks `device_code` where offered, else the only method.

| state | meaning | client does |
|---|---|---|
| `starting` | driver running, no link yet | poll |
| `awaiting_user` | open `verification_uri`, enter `user_code` (empty for `browser`) | poll |
| `awaiting_code` (`needs_code: true`) | open `verification_uri`; the page shows a `code#state` string. With `code_refusal` ∈ `code_empty`, `code_mismatch`, the last paste was empty or its `#state` is not this link's — nothing was exchanged | `complete` with it (again) |
| `completing` | code handed to the driver | poll |
| `succeeded` | saved to this home's credential store | refresh `list` |
| `failed` | `error_code` ∈ `expired`, `denied`, `browser_busy`, `unsupported_flow`, `unknown_provider`, `exchange_failed` (Anthropic refused or timed out the pasted code's exchange), `login_failed` | offer retry |
| `cancelled` | `cancel` was called (`error_code: "cancelled"`) | — |

A session unfinished after 15 minutes becomes `failed`/`expired` on its next
poll. Finished sessions stay pollable for 10 minutes. One active session per
provider. A failed session's closed `error_code`, and each `code_refusal`, is
logged by the serve with its `login_id` — never the code or the driver's text.

**refresh** — `{contract, provider, credential, refreshed: true}`.

**Sign-in runs inside the serve** (RT-PROVIDER-SIGN-IN-RUNS-INSIDE-THE-RUNNING-HERMES):
every profile's `signin.begin` starts the driver on a thread of the serve
(`agent_runtime/providers/signin.py::_ThreadChild`), never a second Hermes, so no import wait
precedes the link and the credential lands through the serve's own config. A `cancel` (or the
15-minute expiry) raises `SignInCancelled` — a `KeyboardInterrupt`, how upstream's drivers are
stopped at a terminal — in that thread: the driver's own handlers and `finally` blocks run, so
the Codex browser flow closes its loopback listener (a retry finds port 1455 free) and a
device-code poll never saves a grant after its cancel. The retired `prewarm_signin` list
parameter is ignored.

**signout** — `{contract, provider, was_signed_in, signed_in, env_tokens}` (booleans read
from `get_auth_status` before and after). `env_tokens` is `[{variable, files}]`: each
`env:<VAR>` entry still in the provider's pool after the logout, and the `.env` files under
the namespace root (the root's and each profile's, paths relative to the root) that set it —
a `.env` line re-seeds the pool on every load, so sign-out cannot clear it. Names only,
never a value.

**env_token.remove** — `{contract, provider, variable, removed_from, signed_in, env_tokens}`.
`variable` must be one the signout answer reported (else `env_token_unknown`: the verb
cannot erase an arbitrary setting). For each file sign-out
named it deletes the `VAR=` lines under that file's home (and this process's environment)
and removes the `env:VAR` pool entry, as `hermes auth remove` does for that source;
`removed_from` lists the files done. A locked `.env` or a raise answers
`env_token_remove_failed` with `removed_from` so far. Names only, never a value.

## Errors

`error.data.reason` is the branch point.

| code | reason | from |
|---|---|---|
| -32602 | `provider_required` | every method taking `provider` |
| -32602 | `provider_unsupported` (+`provider`) | `signin.begin`: no sign-in driver |
| -32602 | `flow_unsupported` (+`provider`, `flows`) | `signin.begin` |
| -32602 | `login_id_required` | `signin.poll/complete/cancel` |
| -32602 | `code_invalid` | `signin.complete`: missing, over 2048 chars, or holding CR/LF/NUL |
| -32602 | `provider_unknown` (+`provider`) | `refresh`, `signout` |
| -32602 | `source_required` / `source_unsupported` (+`provider`) / `source_unknown` (+`provider`, `sources`) | `source.set` |
| 4090 | `source_absent` (+`provider`, `source`) | `source.set`: no credential of that family is stored |
| -32000 | `source_failed` (+`provider`; `message` is the exception class) | `source.set` |
| 4001 | `login_not_found` (+`login_id`) | `signin.poll/complete/cancel` |
| 4090 | `login_in_progress` (+`login_id` of the live one) | `signin.begin` |
| 4090 | `login_not_awaiting_code` (+`state`) | `signin.complete` |
| 4090 | `service_unavailable` | `signin.*` called with no serve behind it (the sessions are the serve's own) |
| -32000 | `refresh_refused` / `signout_refused` | upstream refused; `message` is its operator text |
| -32000 | `refresh_failed` / `signout_failed` | upstream raised; `message` is the exception class |
| -32602 | `provider_unknown`, `credential_required`, `scope_unsupported` | `reset` and `credential.remove` reject unknown or disabled pools, missing or malformed targets and extra parameters |
| 4001 | `credential_unknown` | No visible credential with that id for this provider |
| 4090 | `no_credential`, `credential_ambiguous`, `credential_scope_mismatch`, `credential_locked`, `credential_shared` | Empty reset, duplicate id, another credential owner, write-protected key or shared environment source |
| -32000 | `credential_remove_failed` | The removed credential is still in the pool |
| -32602 | `variable_required` | `env_token.remove` |
| 4090 | `env_token_unknown` (+`provider`, `variable`) | `env_token.remove`: no `env:<variable>` entry in this provider's pool |
| -32000 | `env_token_remove_failed` (+`provider`, `variable`, `removed_from`; `message` is the exception class) | `env_token.remove` |
| -32000 | `sdk_free_edition` (+`provider`) | `dependency.install` on an SDK-free profile |
| -32000 | `dependency_not_installable` (+`provider`, `missing`) | `dependency.install`: no single extra installs it, or the platform excludes it |
| -32000 | `environment_busy` (+`provider`, `extra`) | `dependency.install`: still `os error 32` after the retries |
| -32000 | `install_failed` (+`provider`, `extra`, `exit_code`) | `dependency.install`: uv failed for another reason |
| -32000 | `pack_required` (+`provider`, `missing`, `pack`) | `dependency.install` in a bundle: the Launcher downloads `pack` instead |
| -32602 | `site_packages_required` | `pack.activate` without `site_packages` |
| -32000 | `not_a_bundle` | `pack.activate` outside a bundle (a checkout installs extras) |
| -32000 | `pack_not_found` | `pack.activate`: not an absolute directory with an `engine-pack.json` one level up |
| -32000 | `pack_unknown` (+`pack`) | `pack.activate`: a pack this bundle does not offer |
| -32000 | `pack_damaged` (+`pack`) | `pack.activate`: its files are not exactly the ones this bundle's `engine-packs.json` lists. A repaired copy in another folder can be activated |
| -32000 | `pack_held` (+`pack`) | `pack.activate`: another program holds its lock file alone (it is being changed) |
| -32000 | `pack_unverified` (+`pack`) | `pack.activate`: no lock file beside the folder, or no `engine-packs.json` of this build |
| -32000 | `pack_copy_in_use` (+`pack`) | `pack.activate`: this process already has another folder of that pack; nothing changed, a restarted runtime takes the new one |
| 4001 | `agent_unknown` (+`persona_instance_id` / `persona_id`) | `list`, `usage`: the named agent is not one this runtime knows (or the two ids disagree) |
| 4090 | `agent_profile_unavailable` (+`persona_id`, `profile`) | `list`, `usage`: the agent's Hermes profile does not exist |
| -32000 | `handler_failed` (+`method`, `error_class`) | anything else |

## Credentials

No token, refresh token, API key or provider response body is in any result,
error or log line: results are catalog rows, session state, booleans and
usage windows; failures carry a closed reason or an exception class name,
never `str(exc)`. Tokens exist only inside the driver's call and the store
upstream's save path writes. The driver's context is silenced for its own prints
and root-handled log records (`quiet_current_thread`), its events carry no
exception text, and the session reads only those events.

`signin.complete`'s `code` is the one-time authorization code; it is written
to the driver's pasted-line reader and never echoed or stored. `verification_uri` and
`user_code` are what the operator must see and are not credentials.

## Anthropic (`paste_code`)

The driver runs upstream's `hermes auth add anthropic --type oauth`
(`run_hermes_oauth_login_pure` → the credential pool) unchanged. Its terminal
is routed by context (`providers/browser_login.py`, `_SIGN_IN`): the process
streams are routed once, so only this sign-in's prints (the authorize link),
`input()` (the pasted code) and browser call reach it; every other caller, on
any thread, gets the real streams. No upstream module attribute is replaced.
PKCE, the CSRF state check, the token exchange and the pool write are upstream's.

A serve, and a sign-in child, never opens a browser on its own machine, for any
provider: `never_open_a_browser_here` registers a preferred `webbrowser`
controller (the stdlib registry) that launches nothing and hands the URL to the
running sign-in. The client opens `verification_uri`.

## Profiles

`signin.begin`'s `profile` is resolved as `hermes harness auth login --profile`
resolves it (`resolve_target_home`) and bound to the driver's thread only; otherwise the
driver runs under the serve's `HERMES_HOME`. The other methods act on the serve's own home, except that `list`
and `usage` given an agent (`persona_instance_id`, or `persona_id`) answer under
that agent's profile: the read runs inside the same `resolve_persona_profile` +
`persona_profile_context` binding a turn of that agent runs in
(`agent_runtime/providers/agent_scope.py`), so it sees the accounts that turn
spends, and the result gains `agent: {persona_id, persona_instance_id, profile}`
(`profile` is the bound Hermes profile, or the serve's own for an agent that
binds none). Without either id the result is unchanged and has no `agent` key.

## `runtime.default_model.set` — the runtime default pair

Tier `console`. Params: `provider`, `model` (required), `requested_by`
(optional label). Writes the SERVE profile's `model.default` / `model.provider`
— the bottom tier of the model cascade every agent without a persona default or
instance override resolves. The pick is validated by upstream `switch_model`
(`is_global=True`, the `/model … --global` pipeline), shaped by
`apply_model_selection` and written by `save_config`; nothing is re-derived.
Owner: `agent_runtime/providers/default_model.py`.

Result: `{contract: 1, ok, changed, profile, provider, model, api_mode,
previous: {provider, model}, warning}`. A pick equal to the stored pair answers
`changed: false` and appends nothing; a moving write appends
`runtime.default_model.set` (an uncovered event: its batch ships a full core).

Refusals (`data.reason`): `provider_required`, `model_required`,
`model_rejected` (upstream's text in `message`) → invalid params;
`config_managed`, `config_unreadable`, `shadowed_by_runtime_override` (with
`pins`: an `agent_runtime.default_*` pin would keep the write from taking
effect) → conflict; `config_write_failed` (class name only) → handler failed.

The snapshot's `parity.profile` names both profiles: `name` (the one serve runs,
which this method writes) and `cli_active_profile` (the CLI's sticky profile,
which a bare `hermes model` in a terminal writes), with
`cli_active_profile_differs` when they are not the same profile.

## `runtime.default_model.get` — read the runtime default pair

Tier `read`, no params, answered on the read lane; read-only (no write, no
event, no catalog fetch). It reads the same SERVE profile `set` writes.
Result: `{contract: 1, ok: true, profile, model, provider, api_mode,
model_source, provider_source}` — the snapshot frame's `runtime_default` block,
key for key (one builder, `agent_runtime.providers.runtime_default_summary`), plus
`set`'s `contract` / `ok` / `profile` stamps. `model` / `provider` are null
when none is set or the stored id is not a safe label; `*_source` is
`model.default` / `model.provider`, `agent_runtime.default_*` when a pin wins,
or `unset`. A failed config read is `handler_failed` with `error_class` only.
A client detects the method by its name in the serve manifest (`methods`,
tier `read` under `tiers`) that rides `ready` / `hello_ok` / `version`.
Owner: `agent_runtime/providers/default_model.py::read_runtime_default_model`.

## `runtime.profile.identity.get` — read the serve and terminal profiles

Tier `read`, no params, answered on the read lane; read-only (no write, no
event). Result: `{contract: 1, ok: true, name, cli_active_profile,
cli_active_profile_differs}` — the snapshot frame's `parity.profile` block, key
for key. `name` is the profile this serve runs (the one `runtime.default_model.set`
writes); `cli_active_profile` is the CLI's sticky profile, the one a bare
`hermes model` in a terminal writes; `cli_active_profile_differs` is true when
they are not the same profile. A name that is not a safe label reads as
`default`. The sticky profile is read at call time, so a `hermes profile use`
in a terminal shows on the next call. A client detects the method by its name
in the serve manifest (`methods`, tier `read` under `tiers`). Owner:
`agent_runtime/install_roots/profile_identity.py::runtime_profile_identity`, which the frame's
envelope also calls; the method is `agent_runtime/rpc_methods/profile_identity.py`.
