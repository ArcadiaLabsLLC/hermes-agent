"""Keeps the connection to a model provider open, warm and shared, and the fork's own HTTP clients for one.

The door of the fork feature ``provider-connections``: upstream's fork lines and every other fork feature import only
the names in ``__all__``; the modules here import one another, never this door. Who signs in and which model a turn
runs on is ``providers``', above. Its modules:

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
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "models"

# name -> module owning it: the single source of truth for __all__ and __getattr__.
_LAZY_EXPORTS: dict[str, str] = {
    "adopt_keepalive_http_client": "agent_runtime.provider_connections.anthropic_keepalive",
    "APIConnectionError": "agent_runtime.provider_connections.sdk_free.client",
    "APIError": "agent_runtime.provider_connections.sdk_free.client",
    "APITimeoutError": "agent_runtime.provider_connections.sdk_free.client",
    "AsyncSdkFreeClient": "agent_runtime.provider_connections.sdk_free.client",
    "chat_tool_call_factories": "agent_runtime.provider_connections.sdk_free.client",
    "drain_settled_stream": "agent_runtime.provider_connections.stream_reuse",
    "missing_sdk": "agent_runtime.provider_connections.sdk_free.client",
    "note_process_request_sent": "agent_runtime.provider_connections.keep_warm",
    "packages_this_build_needs": "agent_runtime.provider_connections.sdk_free.client",
    "persona_cache_scope_id": "agent_runtime.provider_connections.cache_routing",
    "pooled_anthropic_client": "agent_runtime.provider_connections.anthropic_keepalive",
    "preopen_provider_connection": "agent_runtime.provider_connections.preconnect",
    "provider_sdks_enabled": "agent_runtime.provider_connections.sdk_free.client",
    "ProviderHTTPError": "agent_runtime.provider_connections.sdk_free.client",
    "refresh_idle_connection": "agent_runtime.provider_connections.idle_connection",
    "refresh_process_connection": "agent_runtime.provider_connections.idle_connection",
    "remember_process_target": "agent_runtime.provider_connections.idle_connection",
    "route_persona_cache": "agent_runtime.provider_connections.cache_routing",
    "SDK_FREE_ANTHROPIC": "agent_runtime.provider_connections.sdk_free.anthropic",
    "sdk_free_async_client": "agent_runtime.provider_connections.sdk_free.client",
    "sdk_free_client": "agent_runtime.provider_connections.sdk_free.client",
    "sdk_import_failure": "agent_runtime.provider_connections.sdk_free.client",
    "SdkFreeClient": "agent_runtime.provider_connections.sdk_free.client",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
