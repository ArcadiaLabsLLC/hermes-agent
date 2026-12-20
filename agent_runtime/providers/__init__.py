"""Model providers: sign-in, keys and credentials, usage, health, which model and reasoning a
turn runs on, warm provider connections, and models that run on this device.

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
- ``agent_scope``: answers a provider read for one agent, under that agent's profile, the way its turn would run.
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
- ``qa_credential_marks``: lets a QA copy mark its own provider credential spent or refused, and clear the mark.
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
- ``credential_source``: which stored credential a provider's turns spend (``providers.<id>.credential_source``),
  and the refusal when that one is unusable; it also sets which one a provider spends (``provider_source_set``).
- ``provider_refusal``: the providers feature's one refusal (``ProviderRefused``), a closed reason every verb raises.
- ``anthropic_source``: tells Anthropic's two credential families (API key, account sign-in) apart: which is stored
  and which a turn spends.
- ``pool_rotation``: the typed credential-pool rotation cursor each provider resumes from, over the raw state
  ``auth_extensions`` stores.
- ``pool_snapshot``: within one call, loads each provider's credential pool once and reuses that snapshot.
- ``refusal_pool``: marks the exact pooled credential a provider refused, so the next turn skips it.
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
- ``packs``: the provider SDK packs the bundled Eternia Harness downloads instead of shipping, their sizes and
  their activation.

Connections:

- ``runtime_environment``: reports typed runtime-dependency health for the running interpreter: missing or broken
  packages and the command that installs them.
- ``venv_integrity``: detects venv corruption a plain import probe misses, such as a folder shadowing a compiled
  extension or broken package metadata.
- ``extra_install``: installs one extra into the running environment.
- ``anthropic_keepalive``: puts the Anthropic request client on the process-shared keep-alive connection pool
  instead of one connection per turn.
- ``pool_verify``: the TLS trust (``verify``, from the provider's CA and verify settings) a fork-built keep-alive
  client uses so it shares the turn's connection pool.
- ``cache_routing``: routes a persona's requests to its prompt cache (cache key and scope) and records
  redaction-safe evidence of it.
- ``connection_target``: names, typed, which client, URL and identity a provider warm-up opens a connection to.
- ``preconnect``: opens the provider connection on the prewarm thread so the first turn does not wait for it.
- ``keep_warm``: keeps a freshly pre-connected actor's connections alive until its first request goes out.
- ``idle_connection``: keeps the next turn's provider connection open between turns with one ``HEAD`` per keeper
  tick.
- ``stream_reuse``: hands a finished provider stream's connection back to the pool instead of dropping it.
- ``sdk_free/``: the raw-httpx provider clients of a build without the provider SDKs.

Models and reasoning:

- ``api_mode``: decides which API mode (wire) a provider and model pair runs on, one rule for a saved pick and a
  turn.
- ``cache_policy``: the one authority for a session's prompt-cache policy at the snapshot boundary.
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

Local models:

- ``local_inference/``: text embeddings and zero-shot image tags from small ONNX models on onnxruntime.
- ``local_llama/``: the managed local llama: its ``runtime.local_llama.*`` contract over upstream's runtime.
- ``managed_local_floor``: exempts the managed local llama from the main and auxiliary context-size floors.
- ``model_admission``: the one memory admission authority that decides whether a local model may load.

The surface is exported lazily (PEP 562): upstream's ``agent/`` and ``hermes_cli/`` reach this
door from modules the provider modules themselves import, so eager imports here would cycle,
and a caller that needs one name must not load the local model stacks. A value
``"module:attr"`` exports ``attr`` under the key's name.
"""

import importlib

__layer__ = "lanes"

# name -> module owning it: the single source of truth for __all__ and __getattr__.
_LAZY_EXPORTS: dict[str, str] = {
    "ACTIVE_MODEL_ROUTE": "agent_runtime.providers.model_route",
    "APIConnectionError": "agent_runtime.providers.sdk_free.client",
    "APIError": "agent_runtime.providers.sdk_free.client",
    "APITimeoutError": "agent_runtime.providers.sdk_free.client",
    "API_KEY_CONTROL_CHARACTER": "agent_runtime.providers.api_key_check",
    "AdmissionRefused": "agent_runtime.providers.model_admission",
    "AgentProviderTarget": "agent_runtime.providers.agent_scope",
    "AsyncSdkFreeClient": "agent_runtime.providers.sdk_free.client",
    "CHOSEN_CREDENTIAL_UNUSABLE": "agent_runtime.providers.login_expiry",
    "ChatModelUnsetError": "agent_runtime.providers.dependency_error",
    "DefaultModelRefused": "agent_runtime.providers.default_model",
    "LOCAL_LLAMA_PROVIDER_ID": "agent_runtime.providers.local_llama:PROVIDER_ID",
    "LOCAL_LLAMA_METHOD_PARAMS": "agent_runtime.providers.local_llama.rpc:METHOD_PARAMS",
    "LOGIN_EXPIRED_REASON": "agent_runtime.providers.login_expiry",
    "LocalInferenceRefused": "agent_runtime.providers.local_inference.models",
    "MODEL_ROUTE": "agent_runtime.providers.model_route",
    "MODEL_UNSET_REASON": "agent_runtime.providers.dependency_error",
    "ModelAdmission": "agent_runtime.providers.model_admission",
    "ModelRoute": "agent_runtime.providers.model_route",
    "never_open_a_browser_here": "agent_runtime.providers.browser_login",
    "NonInteractiveAuthError": "agent_runtime.providers.auth_noninteractive",
    "OAUTH_FLOW_OVERRIDES": "agent_runtime.providers.login_catalog",
    "PROVIDER_RETRY_WAIT_FRAME": "agent_runtime.providers.retry_wait",
    "PROVIDER_RETRY_WAIT_PHASE": "agent_runtime.providers.retry_wait",
    "PoolRotationCursor": "agent_runtime.providers.pool_rotation",
    "PoolRotationMixin": "agent_runtime.providers.pool_rotation",
    "ProviderDependencyError": "agent_runtime.providers.dependency_error",
    "ProviderHTTPError": "agent_runtime.providers.sdk_free.client",
    "ProviderRefused": "agent_runtime.providers.provider_refusal",
    "ProviderSignIns": "agent_runtime.providers.signin",
    "ReasoningCapabilities": "agent_runtime.providers.reasoning",
    "runtime_package_scope": "agent_runtime.providers.dependencies",
    "SDK_FREE_ANTHROPIC": "agent_runtime.providers.sdk_free.anthropic",
    "SdkFreeClient": "agent_runtime.providers.sdk_free.client",
    "SignInRefused": "agent_runtime.providers.signin",
    "account_view": "agent_runtime.providers.account_render",
    "activate_pack": "agent_runtime.providers.packs",
    "admission": "agent_runtime.providers.model_admission",
    "adopt_keepalive_http_client": "agent_runtime.providers.anthropic_keepalive",
    "allows_aux_floor": "agent_runtime.providers.managed_local_floor",
    "allows_main_context": "agent_runtime.providers.managed_local_floor",
    "answer_for_agent": "agent_runtime.providers.agent_scope",
    "anthropic_card_status": "agent_runtime.providers.source_card",
    "api_key_refusal": "agent_runtime.providers.api_key_check",
    "assert_provider_health_for_model": "agent_runtime.providers.health",
    "attach_provider_failure": "agent_runtime.providers.failure",
    "sign_in": "agent_runtime.providers.auth_noninteractive",
    "mark_qa_credential": "agent_runtime.providers.qa_credential_marks",
    "QaMark": "agent_runtime.providers.qa_credential_marks",
    "QaMarkNotTaken": "agent_runtime.providers.qa_credential_marks",
    "QaMarkRefused": "agent_runtime.providers.qa_credential_marks",
    "authentication_owner_stamps": "agent_runtime.providers.credentials",
    "benched_entry_ids": "agent_runtime.providers.credential_source",
    "bind_local_llama": "agent_runtime.providers.local_llama.binding:bind",
    "borrowed_login_fenced": "agent_runtime.providers.credential_source",
    "browser_login_methods": "agent_runtime.providers.browser_login",
    "build_provider_visibility": "agent_runtime.providers.visibility",
    "call_billed_lane": "agent_runtime.providers.billed_lane",
    "chat_tool_call_factories": "agent_runtime.providers.sdk_free.client",
    "chosen_credential_source": "agent_runtime.providers.credential_source",
    "chosen_credential_unusable": "agent_runtime.providers.credential_source",
    "classify_challenge_refusal": "agent_runtime.providers.challenge",
    "codex_credentials_resolvable_read_only": "agent_runtime.providers.probes",
    "codex_declared_or_static_efforts": "agent_runtime.providers.reasoning",
    "codex_pool_row_refused": "agent_runtime.providers.auth_extensions",
    "credential_pool_snapshot": "agent_runtime.providers.pool_snapshot",
    "credential_source_block": "agent_runtime.providers.credential_source",
    "disconnect_command_for": "agent_runtime.providers.login_catalog",
    "drain_settled_stream": "agent_runtime.providers.stream_reuse",
    "emit_provider_retry_wait": "agent_runtime.providers.retry_wait",
    "execution_model_route": "agent_runtime.providers.model_route",
    "install_provider_dependency": "agent_runtime.providers.dependencies",
    "is_local_llama_provider": "agent_runtime.providers.local_llama",
    "join_engine_packs": "agent_runtime.providers.packs",
    "local_inference_service": "agent_runtime.providers.local_inference.service:service",
    "local_llama_catalog_visibility": "agent_runtime.providers.local_llama.provider:catalog_visibility",
    "local_llama_construction_kwargs": "agent_runtime.providers.local_llama.provider:construction_kwargs",
    "local_llama_prewarm_scope": "agent_runtime.providers.local_llama.provider:prewarm_scope",
    "local_llama_provider_profile": "agent_runtime.providers.local_llama.provider:provider_profile",
    "local_llama_turn_scope": "agent_runtime.providers.local_llama.provider:turn_scope",
    "memo_auth_reader": "agent_runtime.providers.pool_snapshot",
    "missing_packages_for_model": "agent_runtime.providers.health",
    "missing_sdk": "agent_runtime.providers.sdk_free.client",
    "model_auth_refusal": "agent_runtime.providers.credential_source",
    "model_api_mode": "agent_runtime.providers.api_mode",
    "models_dev_entries": "agent_runtime.providers.account",
    "named_missing_provider_error": "agent_runtime.providers.login_expiry",
    "naming_provider_refusal": "agent_runtime.providers.login_expiry",
    "next_turn_billed_lane": "agent_runtime.providers.billed_lane",
    "note_process_request_sent": "agent_runtime.providers.keep_warm",
    "nous_usage_snapshot": "agent_runtime.providers.account_metadata",
    "persona_cache_scope_id": "agent_runtime.providers.cache_routing",
    "pooled_anthropic_client": "agent_runtime.providers.anthropic_keepalive",
    "preopen_provider_connection": "agent_runtime.providers.preconnect",
    "probe_runtime_provider": "agent_runtime.providers.probes",
    "provider_code_fields": "agent_runtime.providers.failure",
    "provider_configuration": "agent_runtime.providers.configuration",
    "provider_configure": "agent_runtime.providers.account",
    "provider_credential_file": "agent_runtime.providers.credentials",
    "provider_credential_remove": "agent_runtime.providers.account",
    "provider_dependency_report": "agent_runtime.providers.dependencies",
    "provider_detail_code": "agent_runtime.providers.failure",
    "provider_disabled": "agent_runtime.providers.login_catalog",
    "provider_env_token_remove": "agent_runtime.providers.account",
    "provider_health_for_models": "agent_runtime.providers.health",
    "provider_list": "agent_runtime.providers.account",
    "provider_login_catalog": "agent_runtime.providers.login_catalog",
    "provider_probe_build_scope": "agent_runtime.providers.probes",
    "provider_refresh": "agent_runtime.providers.account",
    "provider_reset": "agent_runtime.providers.account",
    "provider_sdks_enabled": "agent_runtime.providers.sdk_free.client",
    "provider_secret": "agent_runtime.providers.credentials",
    "provider_signout": "agent_runtime.providers.account",
    "provider_source_set": "agent_runtime.providers.credential_source",
    "provider_usage": "agent_runtime.providers.usage_lanes.fetch",
    "read_declared_efforts": "agent_runtime.providers.reasoning",
    "read_model_route": "agent_runtime.providers.model_route",
    "read_runtime_default_model": "agent_runtime.providers.default_model",
    "reasoning_catalog_read": "agent_runtime.providers.reasoning_control_catalog",
    "reasoning_capabilities": "agent_runtime.providers.reasoning",
    "reconcile_default_model_at_start": "agent_runtime.providers.account",
    "record_control_catalog": "agent_runtime.providers.reasoning_control_catalog",
    "record_provider_refusal": "agent_runtime.providers.refusal_pool",
    "refresh_idle_connection": "agent_runtime.providers.idle_connection",
    "refresh_process_connection": "agent_runtime.providers.idle_connection",
    "refuse_an_unusable_chosen_credential": "agent_runtime.providers.credential_source",
    "refuse_borrowed_login": "agent_runtime.providers.credential_source",
    "refused_key_error": "agent_runtime.providers.login_expiry",
    "register_local_llama_rpc": "agent_runtime.providers.local_llama.rpc:register",
    "remember_process_target": "agent_runtime.providers.idle_connection",
    "request_effort": "agent_runtime.providers.effort",
    "reset_outlasts_retries": "agent_runtime.providers.retry_wait",
    "resolve_cache_policy": "agent_runtime.providers.cache_policy",
    "resolve_chosen_anthropic_token": "agent_runtime.providers.anthropic_source",
    "resolve_local_llama": "agent_runtime.providers.local_llama.provider:resolve",
    "route_persona_cache": "agent_runtime.providers.cache_routing",
    "runtime_default_summary": "agent_runtime.providers.default_model",
    "runtime_health": "agent_runtime.providers.health",
    "safe_provider_retry_wait": "agent_runtime.providers.retry_wait",
    "save_control_capabilities": "agent_runtime.providers.reasoning_control_catalog",
    "save_provider_key": "agent_runtime.providers.account",
    "sdk_free_async_client": "agent_runtime.providers.sdk_free.client",
    "sdk_free_client": "agent_runtime.providers.sdk_free.client",
    "sdk_import_failure": "agent_runtime.providers.sdk_free.client",
    "seed_default_model_after_signin": "agent_runtime.providers.default_model",
    "set_key": "agent_runtime.providers.auth_noninteractive",
    "set_agent_profile_model": "agent_runtime.providers.default_model",
    "set_runtime_default_model": "agent_runtime.providers.default_model",
    "shutdown_local_llama": "agent_runtime.providers.local_llama.binding:shutdown",
    "snapshot_get": "agent_runtime.providers.pool_snapshot",
    "snapshot_put": "agent_runtime.providers.pool_snapshot",
    "sourced_usage": "agent_runtime.providers.usage_source",
    "supports_browser_login": "agent_runtime.providers.browser_login",
    "selected_api_mode": "agent_runtime.providers.api_mode",
    "turn_api_mode": "agent_runtime.providers.api_mode",
    "usage_snapshot": "agent_runtime.providers.account_metadata",
    "visible_entries": "agent_runtime.providers.credential_source",
    "DEFAULT_USAGE_TIMEOUT": "agent_runtime.providers.usage_lanes.detect",
    "usage_envelope": "agent_runtime.providers.usage_lanes.fetch",
    "empty_usage_envelope": "agent_runtime.providers.usage_lanes.serialize",
    "usage_lanes_suppressed": "agent_runtime.providers.usage_lanes.serialize",
    "without_login_email": "agent_runtime.providers.usage_lanes.serialize",
}

__all__ = sorted(_LAZY_EXPORTS)


def __getattr__(name: str):
    """Resolve and cache a public name on first access (PEP 562)."""
    target = _LAZY_EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, _, attr = target.partition(":")
    value = getattr(importlib.import_module(module_name), attr or name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
