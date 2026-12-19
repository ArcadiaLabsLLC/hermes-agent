"""Model providers: sign-in, keys and credentials, usage, health, which model and reasoning a
turn runs on, warm provider connections, and models that run on this device.

The door of the ``providers`` feature on the fork feature map
(``docs/agent-runtime-harness/reference/fork_feature_map/providers.md``). Fork code outside
this folder, upstream's fork lines and the RPC methods import the names below, never a module;
the modules import one another, never this door.

Accounts: ``account`` (list,
usage, reset, credential removal, refresh, sign-out), ``account_metadata`` and ``account_render`` (account display fields),
``agent_scope`` (a provider read for one agent, under its profile), ``api_key_check`` (the one
check a key passes), ``auth_extensions`` (credential selection state, Codex readiness),
``auth_noninteractive`` (the machine-drivable ``hermes auth`` verbs), ``qa_credential_marks`` (a QA copy
marks its own credential spent or refused), ``browser_login``
(machine sign-in over upstream's account flows), ``challenge`` (a Cloudflare 403, typed),
``configuration`` and ``credentials`` (the bound owner's provider definitions and credential reads,
which upstream's credential readers and writers call through this door),
``credential_source`` (which stored credential a provider spends) and ``anthropic_source`` (Anthropic's
two credential families), ``dependencies``,
``dependency_error`` and ``packs`` (missing provider SDKs: the report, the refusal, the
download), ``failure`` (native error classification on a terminal result), ``health``
(``runtime.health``), ``login_catalog`` (login-flow metadata), ``login_expiry`` (a refusal
naming its provider), ``pool_rotation``, ``pool_snapshot`` and ``refusal_pool`` (credential-pool
selection, snapshots and refusals), ``probes`` (provider readiness), ``retry_wait`` (the
``provider.retry_wait`` frame), ``signin`` (pollable sign-in sessions), ``source_card`` (the
dashboard's effective-source card), ``usage_source`` (the usage lane per credential source),
``usage_lanes/`` (the command line's every-provider usage read: the lane table, detection, the
concurrent fetch, the envelope), ``billed_lane`` (the account or plan lane a chat's next
turn and each provider call bill), ``visibility`` (the provider list).

Connections: ``anthropic_keepalive`` and ``pool_verify`` (the shared keep-alive pool),
``cache_routing`` (persona cache routing), ``connection_target`` (the connection a warm-up
opens, typed), ``preconnect`` (opening the connection before the first turn), ``keep_warm`` (its
connections warm until the first request), ``idle_connection`` (the next turn's connection open
between turns), ``stream_reuse`` (a settled stream's connection back to the pool), ``sdk_free/``
(the raw-httpx provider clients of a build without the provider SDKs).

Models: ``api_mode`` (the api mode a provider/model pair runs on), ``cache_policy`` (a session's
prompt-cache policy), ``default_model`` (the serve profile's default model), ``effort`` (the
effort a request carries), ``model_route`` (the provider/model of one execution),
``picker_policy`` (model-picker provenance), ``reasoning`` and ``reasoning_control_catalog``
(reasoning facts and the control catalog).

Local: ``local_inference/`` (embeddings and image tags on onnxruntime), ``local_llama/`` (the
managed local llama), ``managed_local_floor`` (its context-floor exemption), ``model_admission``
(the one memory admission authority for local models).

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
    "NonInteractiveAuthError": "agent_runtime.providers.auth_noninteractive",
    "OAUTH_FLOW_OVERRIDES": "agent_runtime.providers.login_catalog",
    "PROVIDER_RETRY_WAIT_FRAME": "agent_runtime.providers.retry_wait",
    "PROVIDER_RETRY_WAIT_PHASE": "agent_runtime.providers.retry_wait",
    "PoolRotationCursor": "agent_runtime.providers.pool_rotation",
    "PoolRotationMixin": "agent_runtime.providers.pool_rotation",
    "ProviderDependencyError": "agent_runtime.providers.dependency_error",
    "ProviderHTTPError": "agent_runtime.providers.sdk_free.client",
    "ProviderRefused": "agent_runtime.providers.account",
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
    "assert_provider_health_for_persona": "agent_runtime.providers.health",
    "attach_provider_failure": "agent_runtime.providers.failure",
    "auth_login_command": "agent_runtime.providers.auth_noninteractive",
    "auth_mark_command": "agent_runtime.providers.qa_credential_marks",
    "auth_set_key_command": "agent_runtime.providers.auth_noninteractive",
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
    "missing_runtime_packages": "agent_runtime.providers.dependencies",
    "missing_sdk": "agent_runtime.providers.sdk_free.client",
    "model_auth_refusal": "agent_runtime.providers.credential_source",
    "model_api_mode": "agent_runtime.providers.api_mode",
    "models_dev_entries": "agent_runtime.providers.account",
    "named_missing_provider_error": "agent_runtime.providers.login_expiry",
    "next_turn_billed_lane": "agent_runtime.providers.billed_lane",
    "note_process_request_sent": "agent_runtime.providers.keep_warm",
    "nous_usage_snapshot": "agent_runtime.providers.account_metadata",
    "packages_this_build_needs": "agent_runtime.providers.sdk_free.client",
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
    "provider_health_for_personas": "agent_runtime.providers.health",
    "provider_list": "agent_runtime.providers.account",
    "provider_login_catalog": "agent_runtime.providers.login_catalog",
    "provider_probe_build_scope": "agent_runtime.providers.probes",
    "provider_refresh": "agent_runtime.providers.account",
    "provider_reset": "agent_runtime.providers.account",
    "provider_sdks_enabled": "agent_runtime.providers.sdk_free.client",
    "provider_secret": "agent_runtime.providers.credentials",
    "provider_signout": "agent_runtime.providers.account",
    "provider_source_set": "agent_runtime.providers.account",
    "provider_usage": "agent_runtime.providers.account",
    "read_declared_efforts": "agent_runtime.providers.reasoning",
    "read_model_route": "agent_runtime.providers.model_route",
    "read_runtime_default_model": "agent_runtime.providers.default_model",
    "reasoning_catalog_read": "agent_runtime.providers.reasoning_control_catalog",
    "reasoning_capabilities": "agent_runtime.providers.reasoning",
    "reconcile_default_model_at_start": "agent_runtime.providers.default_model",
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
    "USAGE_SCHEMA": "agent_runtime.providers.usage_lanes.detect",
    "detect_usage_candidates": "agent_runtime.providers.usage_lanes.detect",
    "resolve_active_usage_provider": "agent_runtime.providers.usage_lanes.detect",
    "usage_lane_scope": "agent_runtime.providers.usage_lanes.detect",
    "fetch_usage_lanes": "agent_runtime.providers.usage_lanes.fetch",
    "empty_usage_envelope": "agent_runtime.providers.usage_lanes.serialize",
    "stamp_usage_degraded": "agent_runtime.providers.usage_lanes.serialize",
    "unavailable_usage_lane": "agent_runtime.providers.usage_lanes.serialize",
    "usage_lanes_suppressed": "agent_runtime.providers.usage_lanes.serialize",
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
