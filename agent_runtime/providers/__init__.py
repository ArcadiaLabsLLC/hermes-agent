"""Model providers: sign-in, keys and credentials, usage, health, which model and reasoning a
turn runs on, and models that run on this device.

The door of the ``providers`` feature on the fork feature map
(``docs/agent-runtime-harness/reference/fork_feature_map/providers.md``). Fork code outside
this folder, upstream's fork lines and the RPC methods import the names below, never a module;
the modules import one another, never this door.

Accounts and sign-in:

- ``account``: the ``runtime.provider.*`` account verbs over upstream's code: list, configure, save a key, pick a
  credential source, refresh, reset, remove a credential and sign out.
- ``account_metadata``: reads an account's display fields (plan, usage snapshot) from the provider reports that
  already exist, with no new network call.
- ``account_render``: turns account fields into the account text and view a client shows, leaving unknown fields
  empty.
- ``api_key_check``: the one check an API key passes before it is saved or leased: no hidden characters in it.
- ``auth_extensions``: reads and writes the raw per-provider credential-rotation state file, and checks Codex
  sign-in readiness read-only.
- ``auth_noninteractive``: the machine-drivable ``hermes auth`` verbs: set a provider key or sign in without
  prompts, in a chosen home.
- ``browser_login``: signs this machine in to a provider through upstream's own account flows in a browser, with no
  second OAuth engine; this process never opens a browser itself (``never_open_a_browser_here``).
- ``signin``: runs a provider sign-in inside this Hermes as a session a client polls and can cancel.
- ``login_catalog``: the login facts per provider: which sign-in modes it offers, whether sign-in is required, and
  its disconnect command.
- ``login_expiry``: builds the refusal that names the provider a turn needed, with an expired sign-in or refused
  key as its reason.
- ``challenge``: recognizes a provider 403 that is a Cloudflare challenge page and refuses it, typed, naming the
  guarded path.
- ``own_accounts``: what an agent has of its own to pay with, which comes before the shared ones.
- ``provider_entries``: the provider definitions of one config, by their canonical names.
- ``visibility``: ``hermes harness providers``: which providers, keys and logins this operator can see and use.
- ``credential_health``: one pooled credential's typed health and preview, and the tokens any profile under the
  namespace refused.
- ``provider_access``: the readiness and access words: a provider's readiness, a login lane's, and the runtime's
  access word from its lanes.
- ``provider_lanes``: builds one Connections row per provider lane, with its status, kind, add-on and spend choice,
  and finds the active lane.
- ``visibility_probes``: the provider list's per-probe reads: the status box's model and provider, its API-key rows
  and the OAuth logins.

Credentials and pools:

- ``configuration``: reads the bound owner's shared provider definitions without changing any profile's config.
- ``credentials``: reads provider secrets, config and credential files from the explicitly bound credential owner,
  and refuses writes it does not own.
- ``homes``: in which of an install's two homes a provider is resolved, Connections' or the account folder.
- ``key_addresses``: holds an install's keys and sign-ins back from an address that was not saved where the key was.
- ``credential_source``: which stored credential a provider's turns spend (``providers.<id>.credential_source``),
  and the refusal when that one is unusable; it also sets which one a provider spends (``provider_source_set``).
- ``provider_refusal``: the providers feature's one refusal (``ProviderRefused``), a closed reason every verb raises.
- ``anthropic_source``: tells Anthropic's two credential families (API key, account sign-in) apart: which is stored
  and which a turn spends.
- ``pool_rotation``: the typed credential-pool rotation cursor each provider resumes from, over the raw state
  ``auth_extensions`` stores.
- ``pool_snapshot``: within one call, loads each provider's credential pool once and reuses that snapshot.
- ``provider_refusal_verdict``: a provider's own verdict on a request it declined to run, read off the typed error it left.
- ``library_doors``: has OpenAI's library load the part a turn uses, by handing out its names when asked.
- ``vertex_named``: has the model picker ask Google Vertex's adapter only where a key file or a project is named.
- ``probes``: checks whether a provider is ready to run a turn, choosing credentials in-context without saving the
  choice.
- ``source_card``: the dashboard's Anthropic account card: which credential source is in effect and which one it
  benches.

Usage, billing and health:

- ``usage_source``: which usage numbers the usage chip can honestly show for the chosen credential source of each
  provider.
- ``usage_lanes/``: the one usage answer: the lane table, which lanes are signed in, one provider's usage and the
  envelope over every signed-in lane, for ``runtime.provider.usage`` and ``hermes harness usage``.
- ``billed_lane``: which account or plan lane a chat bills: the next turn's before it is sent, and each provider
  call's as it is made.
- ``sign_in_names``: what a sign-in is called to anyone but this machine's owner, in the list, the picker and a refusal.
- ``health``: ``runtime.health`` and each persona's provider health: whether this interpreter can import the
  provider client packages its personas need.
- ``failure``: attaches a provider's native error code and detail to the turn's terminal result, never to the
  agent.
- ``retry_wait``: emits the typed ``provider.retry_wait`` frame while a chat turn waits out a provider retry or
  reset.

Missing SDKs:

- ``dependencies``: reports which provider SDKs are missing for a Connections row, and installs the one extra a
  provider needs.
- ``dependency_error``: the typed refusal a turn gets before its first token when a provider SDK or chat model is
  missing.
- ``engine_changes``: says once for each change that an engine is left out or used again, or that a new chats' process
  has its own, and hears from a provider's code that its engine worked.
- ``packs``: the provider SDK packs the bundled Eternia Harness downloads instead of shipping, their sizes and
  their activation.

The running interpreter:

- ``runtime_environment``: reports typed runtime-dependency health for the running interpreter: missing or broken
  packages and the command that installs them.
- ``extra_install``: installs one extra into the running environment.

Models and reasoning:

- ``api_mode``: decides which API mode (wire) a provider and model pair runs on, one rule for a saved pick and a
  turn.
- ``default_model``: ``runtime.default_model.set`` and ``.get``: reads and writes the serve profile's default
  model and provider, and seeds it after sign-in; and writes an agent's model into its own profile's block.
- ``effort``: reads the reasoning effort an assembled provider request carries, as the one word a receipt logs.
- ``model_route``: the bounded provider and model identity one model execution ran on.
- ``picker_policy``: where the model picker's choices for a provider come from (non-secret), including verified
  Codex model ids.
- ``reasoning``: read-only reasoning facts per profile: whether a model reasons and which effort levels it
  declares.
- ``reasoning_control_catalog``: caches the serving catalog's reasoning-effort facts per profile scope and reads
  them back.

The surface is exported lazily (PEP 562): upstream's ``agent/`` and ``hermes_cli/`` reach this
door from modules the provider modules themselves import, so eager imports here would cycle. A value
``"module:attr"`` exports ``attr`` under the key's name.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

# name -> module owning it: the single source of truth for __all__ and __getattr__.
_LAZY_EXPORTS: dict[str, str] = {
    "AMBIGUOUS_400_FAILURE_REASONS": "agent_runtime.providers.provider_refusal_verdict",
    "provider_refusal_verdict": "agent_runtime.providers.provider_refusal_verdict",
    "provider_refusal_from_block": "agent_runtime.providers.provider_refusal_verdict",
    "PROVIDER_REFUSAL_STATUS_CODES": "agent_runtime.providers.provider_refusal_verdict",
    "PROVIDER_UNAVAILABLE_REASON": "agent_runtime.providers.provider_refusal_verdict",
    "ProviderRefusal": "agent_runtime.providers.provider_refusal_verdict",
    "API_KEY_CONTROL_CHARACTER": "agent_runtime.providers.api_key_check",
    "CHOSEN_CREDENTIAL_UNUSABLE": "agent_runtime.providers.login_expiry",
    "ChatModelUnsetError": "agent_runtime.providers.dependency_error",
    "DefaultModelRefused": "agent_runtime.providers.default_model",
    "LOGIN_EXPIRED_REASON": "agent_runtime.providers.login_expiry",
    "MODEL_ROUTE": "agent_runtime.providers.model_route",
    "MODEL_UNSET_REASON": "agent_runtime.providers.dependency_error",
    "never_open_a_browser_here": "agent_runtime.providers.browser_login",
    "NonInteractiveAuthError": "agent_runtime.providers.auth_noninteractive",
    "OAUTH_FLOW_OVERRIDES": "agent_runtime.providers.login_catalog",
    "PoolRotationCursor": "agent_runtime.providers.pool_rotation",
    "PoolRotationMixin": "agent_runtime.providers.pool_rotation",
    "ProviderDependencyError": "agent_runtime.providers.dependency_error",
    "ProviderRefused": "agent_runtime.providers.provider_refusal",
    "ProviderSignIns": "agent_runtime.providers.signin",
    "ReasoningCapabilities": "agent_runtime.providers.reasoning",
    "runtime_package_scope": "agent_runtime.providers.dependencies",
    "SignInRefused": "agent_runtime.providers.signin",
    "activate_pack": "agent_runtime.providers.packs",
    "anthropic_card_status": "agent_runtime.providers.source_card",
    "api_key_refusal": "agent_runtime.providers.api_key_check",
    "assert_provider_health_for_model": "agent_runtime.providers.health",
    "attach_provider_failure": "agent_runtime.providers.failure",
    "sign_in": "agent_runtime.providers.auth_noninteractive",
    "authentication_owner_stamps": "agent_runtime.providers.credentials",
    "benched_entry_ids": "agent_runtime.providers.credential_source",
    "borrowed_login_fenced": "agent_runtime.providers.credential_source",
    "browser_login_methods": "agent_runtime.providers.browser_login",
    "build_provider_visibility": "agent_runtime.providers.visibility",
    "call_billed_lane": "agent_runtime.providers.billed_lane",
    "chosen_credential_source": "agent_runtime.providers.credential_source",
    "classify_challenge_refusal": "agent_runtime.providers.challenge",
    "codex_credentials_resolvable_read_only": "agent_runtime.providers.probes",
    "codex_declared_or_static_efforts": "agent_runtime.providers.reasoning",
    "codex_pool_row_refused": "agent_runtime.providers.auth_extensions",
    "credential_pool_snapshot": "agent_runtime.providers.pool_snapshot",
    "credential_source_block": "agent_runtime.providers.credential_source",
    "disconnect_command_for": "agent_runtime.providers.login_catalog",
    "emit_provider_retry_wait": "agent_runtime.providers.retry_wait",
    "engine_folders": "agent_runtime.providers.packs",
    "ENGINES_CHANGED": "agent_runtime.providers.engine_changes",
    "engines_here": "agent_runtime.providers.packs",
    "tell_engine_changes": "agent_runtime.providers.engine_changes",
    "hand_out_openais_names_when_asked": "agent_runtime.providers.library_doors",
    "ask_vertex_only_where_it_is_named": "agent_runtime.providers.vertex_named",
    "tell_engines_at_the_start": "agent_runtime.providers.engine_changes",
    "install_provider_dependency": "agent_runtime.providers.dependencies",
    "join_engine_packs": "agent_runtime.providers.packs",
    "memo_auth_reader": "agent_runtime.providers.pool_snapshot",
    "missing_packages_for_model": "agent_runtime.providers.health",
    "model_auth_refusal": "agent_runtime.providers.credential_source",
    "model_api_mode": "agent_runtime.providers.api_mode",
    "outward_accounts": "agent_runtime.providers.sign_in_names",
    "models_dev_entries": "agent_runtime.providers.account",
    "naming_provider_refusal": "agent_runtime.providers.login_expiry",
    "key_may_go": "agent_runtime.providers.key_addresses",
    "named_with_the_setup": "agent_runtime.providers.key_addresses",
    "next_turn_billed_lane": "agent_runtime.providers.billed_lane",
    "probe_runtime_provider": "agent_runtime.providers.probes",
    "provider_code_fields": "agent_runtime.providers.failure",
    "filled_from_the_install": "agent_runtime.providers.configuration",
    "provider_homes_held": "agent_runtime.providers.homes",
    "provider_kept": "agent_runtime.providers.key_addresses",
    "own_account_refused": "agent_runtime.providers.key_addresses",
    "own_sign_ins": "agent_runtime.providers.key_addresses",
    "answering_account": "agent_runtime.providers.key_addresses",
    "pays_itself": "agent_runtime.providers.key_addresses",
    "spares_the_shared": "agent_runtime.providers.key_addresses",
    "post_json_on_one_host": "agent_runtime.providers.key_addresses",
    "refuse_shared_key_at": "agent_runtime.providers.key_addresses",
    "region_is_a_name": "agent_runtime.providers.key_addresses",
    "requests_on_one_host": "agent_runtime.providers.key_addresses",
    "without_a_shared_key_elsewhere": "agent_runtime.providers.key_addresses",
    "without_kept": "agent_runtime.providers.key_addresses",
    "shared_homes": "agent_runtime.providers.homes",
    "account_sign_ins": "agent_runtime.providers.credentials",
    "claude_file_row": "agent_runtime.providers.credentials",
    "not_older_than_their_rows": "agent_runtime.providers.credentials",
    "provider_root_credential_file": "agent_runtime.providers.credentials",
    "provider_configuration": "agent_runtime.providers.configuration",
    "provider_credential_file": "agent_runtime.providers.credentials",
    "provider_credential_remove": "agent_runtime.providers.account",
    "provider_dependency_report": "agent_runtime.providers.dependencies",
    "provider_detail_code": "agent_runtime.providers.failure",
    "provider_disabled": "agent_runtime.providers.login_catalog",
    "provider_env_token_remove": "agent_runtime.providers.account",
    "provider_health_for_models": "agent_runtime.providers.health",
    "provider_list": "agent_runtime.providers.account",
    "provider_login_catalog": "agent_runtime.providers.login_catalog",
    "provider_refresh": "agent_runtime.providers.account",
    "provider_reset": "agent_runtime.providers.account",
    "provider_secret": "agent_runtime.providers.credentials",
    "provider_signout": "agent_runtime.providers.account",
    "provider_source_set": "agent_runtime.providers.credential_source",
    "provider_usage": "agent_runtime.providers.usage_lanes.fetch",
    "read_declared_efforts": "agent_runtime.providers.reasoning",
    "read_runtime_default_model": "agent_runtime.providers.default_model",
    "reasoning_catalog_read": "agent_runtime.providers.reasoning_control_catalog",
    "reasoning_capabilities": "agent_runtime.providers.reasoning",
    "record_control_catalog": "agent_runtime.providers.reasoning_control_catalog",
    "refuse_an_unusable_chosen_credential": "agent_runtime.providers.credential_source",
    "refuse_borrowed_login": "agent_runtime.providers.credential_source",
    "refused_key_error": "agent_runtime.providers.login_expiry",
    "request_effort": "agent_runtime.providers.effort",
    "reset_outlasts_retries": "agent_runtime.providers.retry_wait",
    "resolve_chosen_anthropic_token": "agent_runtime.providers.anthropic_source",
    "runtime_health": "agent_runtime.providers.health",
    "save_control_capabilities": "agent_runtime.providers.reasoning_control_catalog",
    "save_provider_key": "agent_runtime.providers.account",
    "set_key": "agent_runtime.providers.auth_noninteractive",
    "set_agent_profile_model": "agent_runtime.providers.default_model",
    "set_runtime_default_model": "agent_runtime.providers.default_model",
    "snapshot_get": "agent_runtime.providers.pool_snapshot",
    "snapshot_put": "agent_runtime.providers.pool_snapshot",
    "supports_browser_login": "agent_runtime.providers.browser_login",
    "selected_api_mode": "agent_runtime.providers.api_mode",
    "canonical_provider": "agent_runtime.providers.api_mode",
    "turn_api_mode": "agent_runtime.providers.api_mode",
    "DEFAULT_USAGE_TIMEOUT": "agent_runtime.providers.usage_lanes.detect",
    "usage_envelope": "agent_runtime.providers.usage_lanes.fetch",
    "empty_usage_envelope": "agent_runtime.providers.usage_lanes.serialize",
    "unsent_reason": "agent_runtime.providers.credential_source",
    "usage_lanes_suppressed": "agent_runtime.providers.usage_lanes.serialize",
    "without_login_email": "agent_runtime.providers.usage_lanes.serialize",
}

__all__ = sorted(_LAZY_EXPORTS)


__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
