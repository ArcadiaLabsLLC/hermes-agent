"""The agent loop's reads: the main model and provider, a model's compression threshold, surrogate sanitizing, whether a call streams, and the cached OpenAI client class (``agent.*``).

Hook-PR rows (each door goes when upstream publishes its name):
- ``FH-UP-THE-AGENT-LOOP-PUBLISHES-ITS-MODEL-COMPRESSION-AND-STREAM-READS``
"""

from __future__ import annotations

__layer__ = "models"
__all__ = [
    "compression_threshold_for_model",
    "dispatch_streams",
    "load_openai_cls",
    "main_model_and_provider",
    "offer_next_prompt",
    "sanitize_surrogates",
]


def main_model_and_provider() -> tuple[str, str]:
    """``agent.auxiliary_client._read_main_model`` / ``_read_main_provider`` — the active main model and
    provider (the runtime override first, then config.yaml), as upstream's V4A rule
    (``tools.builtin.files.tool._is_openai_family_main``) reads them; the phone's file tools
    (``agent_runtime/phone/file_tools.py``) apply the same rule where ``tools.builtin.files.tool`` is not shipped."""

    from agent.auxiliary_client import _read_main_model, _read_main_provider

    return _read_main_model() or "", _read_main_provider() or ""


def compression_threshold_for_model(model: str, provider: str | None, *, allow_codex_gpt55_autoraise: bool) -> object:
    """``agent.auxiliary_client._compression_threshold_for_model`` — read by
    ``prompt_observability.context_budget``. Held widening row (ruling Q7,
    ``upstream-footprint-ledger.md``): expose it publicly."""
    from agent.auxiliary_client import _compression_threshold_for_model

    return _compression_threshold_for_model(
        model, provider, allow_codex_gpt55_autoraise=allow_codex_gpt55_autoraise
    )


def sanitize_surrogates(text: str) -> str:
    """``agent.message_sanitization._sanitize_surrogates`` — read by
    ``user_row_marker._sanitized_user_message_text``. Held widening
    row (ruling Q7, ``upstream-footprint-ledger.md``): publish
    ``sanitize_surrogates``. Raises what the upstream helper raises, and
    ImportError if it relocates — the caller keeps its own fallback."""
    from agent.message_sanitization import _sanitize_surrogates

    return _sanitize_surrogates(text)


def dispatch_streams(agent) -> bool:
    """``agent.turn_api_call._should_stream`` — read by ``conversation_observability``."""
    from agent.turn_api_call import _should_stream

    return bool(_should_stream(agent))


def load_openai_cls() -> type:
    """``agent.process_bootstrap._load_openai_cls``: import and cache ``openai.OpenAI`` (the serve's prewarm)."""
    from agent.process_bootstrap import _load_openai_cls

    return _load_openai_cls()


def offer_next_prompt(agent, capture) -> None:
    """Put *capture* where ``agent.prompt_suggestion.take_capture`` finds it: the session's owner predicts from it once
    the chat is idle. Upstream's ``capture_after_turn`` leaves out a chat's first reply and a model on this machine."""
    agent._prompt_suggestion_capture = capture
