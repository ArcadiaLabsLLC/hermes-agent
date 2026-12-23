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
- ``stream_reuse``: hands a finished provider stream's connection back to the pool instead of dropping it.
- ``sdk_free/``: the raw-httpx provider clients of a build without the provider SDKs.
- ``gemini_wire``: what Google's OpenAI-style address says differently: refusals,
  thoughts, and tool calls it did not sign.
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
    "classify_gemini_refusal": "agent_runtime.provider_connections.gemini_wire",
    "chat_tool_call_factories": "agent_runtime.provider_connections.sdk_free.client",
    "gemini_api_client": "agent_runtime.provider_connections.gemini_wire",
    "sign_unsigned_tool_calls": "agent_runtime.provider_connections.gemini_wire",
    "drain_settled_stream": "agent_runtime.provider_connections.stream_reuse",
    "missing_sdk": "agent_runtime.provider_connections.sdk_free.client",
    "packages_this_build_needs": "agent_runtime.provider_connections.sdk_free.client",
    "persona_cache_scope_id": "agent_runtime.provider_connections.cache_routing",
    "pooled_anthropic_client": "agent_runtime.provider_connections.anthropic_keepalive",
    "provider_sdks_enabled": "agent_runtime.provider_connections.sdk_free.client",
    "ProviderHTTPError": "agent_runtime.provider_connections.sdk_free.client",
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
