"""Google Gemini with an API key from Google AI Studio, over Google's OpenAI-style address (fork-owned).

Its id is ``gemini-api``: ``gemini`` belongs to upstream's ``google`` catalog plugin, and a home that names it is
told to install that plugin (``hermes_cli/left_core_migration``). Both can be there at once.

The standard Chat Completions clients speak this wire, the SDK's and the phone's raw-HTTP one;
``agent_runtime.provider_connections.gemini_wire`` mends the places where Google's answers differ. No Google sign-in: the key is stored and resolved as every other key.
"""

from __future__ import annotations

from typing import Any

from agent.gemini_model_family import GEMINI_DEFAULT_MAX_OUTPUT_TOKENS
from providers import register_provider
from providers.base import ProviderProfile

#: Listed under the same ``gemini-`` prefix, but none of them holds a chat with tools.
_NOT_CHAT = ("embedding", "image", "tts", "live", "audio", "transcribe", "omni", "robotics", "computer-use")

#: Shown before the key's own list is read; each stands in models.dev's ``google`` list (2026-12-23). [0] is what an agent gets when nobody chose: never a flagship.
_MODELS = (
    "gemini-3.8-flash", "gemini-4-neon", "gemini-4-hydrogen", "gemini-4-carbon", "gemini-3.6-flash",
    "gemini-3.1-pro-preview", "gemini-3.1-flash-lite",
)
#: Said here too, so a picture reaches the model where the public model catalogue was not read yet.
_CAN = {"context_window": 1_048_576, "supports_vision": True, "supports_tools": True, "supports_reasoning": True}


class GeminiApiProfile(ProviderProfile):
    """Gemini's thinking settings, model names and refusals on the OpenAI-style address."""

    def build_extra_body(self, *, session_id: str | None = None, **context: Any) -> dict[str, Any]:
        """How hard to think, never the thoughts themselves: Google sends those as ordinary answer text, at times
        with nothing to tell them apart, so asking for them puts them into replies. The model thinks as hard
        either way, and the signatures that carry its thinking between rounds come regardless."""
        from agent.gemini_model_family import snake_case_gemini_thinking_config
        from agent.reasoning_effort import gemini_thinking_config

        config = gemini_thinking_config(context.get("model"), context.get("reasoning_config"))
        if not config:
            return {}
        config = snake_case_gemini_thinking_config({**config, "includeThoughts": False})
        return {"extra_body": {"google": {"thinking_config": config}}}

    def get_max_tokens(self, model: str | None) -> int | None:
        """The ceiling the listed models share; Google's own default for the rest: ``gemini-4-carbon`` ends at half
        of it, and a model that came later is not known here."""
        name = (model or "").removeprefix("models/")
        return GEMINI_DEFAULT_MAX_OUTPUT_TOKENS if name in _MODELS and name != "gemini-4-carbon" else None

    def prepare_messages(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        from agent_runtime.plugin_doors.gemini_api import sign_unsigned_tool_calls

        return sign_unsigned_tool_calls(messages)

    def create_client(self, **client_kwargs: Any) -> Any:
        from agent_runtime.plugin_doors.gemini_api import gemini_api_client

        return gemini_api_client(client_kwargs)

    def fetch_models(
        self, *, api_key: str | None = None, base_url: str | None = None, timeout: float = 8.0,
    ) -> list[str] | None:
        """The key's own chat models; Google lists every id as ``models/<id>``, beside its other kinds."""
        listed = super().fetch_models(api_key=api_key, base_url=base_url, timeout=timeout)
        if listed is None:
            return None
        names = (name.removeprefix("models/") for name in listed)
        return [name for name in names if name.startswith("gemini-") and not any(kind in name for kind in _NOT_CHAT)]


def _classify_api_error(error: Any, **facts: Any) -> dict[str, Any] | None:
    from agent_runtime.plugin_doors.gemini_api import classify_gemini_refusal

    return classify_gemini_refusal(error, **facts)


register_provider(GeminiApiProfile(
    name="gemini-api", aliases=("gemini-api-key",), display_name="Google Gemini",
    description="Google Gemini with an API key from Google AI Studio",
    signup_url="https://aistudio.google.com/apikey",
    env_vars=("GEMINI_API_KEY", "GOOGLE_API_KEY"),
    base_url="https://generativelanguage.googleapis.com/v1beta/openai",
    models_dev_id="google",
    supports_vision=True, replays_tool_call_signatures=True, forwards_max_tokens=True,
    default_aux_model="gemini-3.6-flash",
    static_models=_MODELS, model_capabilities={model: _CAN for model in _MODELS},
    picker_after="openai-api", registry_after="lmstudio", classify_api_error=_classify_api_error,
))
