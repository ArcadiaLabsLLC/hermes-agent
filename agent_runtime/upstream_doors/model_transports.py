"""Model transports and local models: the Codex cache keys and declared efforts and the reasoning caps disk cache.

Hook-PR rows (each door goes when upstream publishes its name):
- ``FH-UP-MODEL-TRANSPORTS-PUBLISH-CACHE-KEYS-REASONING-CAPS-AND-GGUF-HEADERS``
"""

from __future__ import annotations

__layer__ = "models"
__all__ = [
    "claude_own_tool_name",
    "codex_bounded_prompt_cache_key",
    "codex_profile_declared_efforts",
    "codex_ranked_models",
    "fixed_effort_without_the_clock",
    "openai_tool_aliases",
    "reasoning_caps_disk_load",
    "reasoning_caps_disk_save",
    "reasoning_caps_disk_ttl",
]


def claude_own_tool_name(name, offered):
    """``agent.transports.anthropic._unprefix_oauth_tool_name`` — a Claude sign-in's wire name, read back."""
    from agent.transports.anthropic import _unprefix_oauth_tool_name

    return _unprefix_oauth_tool_name(name, offered)


def openai_tool_aliases():
    """``agent.transports.codex._LEGACY_ALIAS_FALLBACK`` — ``{alias: name}`` of the names a provider reserves."""
    from agent.transports.codex import _LEGACY_ALIAS_FALLBACK

    return _LEGACY_ALIAS_FALLBACK


def fixed_effort_without_the_clock(request) -> bool:
    """``agent.codex_responses_adapter.downgrade_persistent_reasoning_for_toolless_request`` — changes *request* whose
    reasoning needs the hosted ``clock`` tool it no longer has; whether it did."""
    from agent.codex_responses_adapter import downgrade_persistent_reasoning_for_toolless_request

    return downgrade_persistent_reasoning_for_toolless_request(request)


def codex_bounded_prompt_cache_key(key):
    """``agent.transports.codex._bounded_prompt_cache_key`` — read by ``cache_routing``."""
    from agent.transports.codex import _bounded_prompt_cache_key

    return _bounded_prompt_cache_key(key)


def codex_profile_declared_efforts(provider, model, base_url=None, *, allow_warm: bool = True):
    """``agent.transports.codex._profile_declared_efforts`` — endpoint-first profile declaration."""
    from agent.transports.codex import _profile_declared_efforts

    return _profile_declared_efforts(provider, model, base_url, allow_warm=allow_warm)


def reasoning_caps_disk_load(key: str):
    """``hermes_cli.models_reasoning_caps._load_reasoning_caps_disk`` — ``(caps | None, age_seconds)``."""
    from hermes_cli import models_reasoning_caps

    return models_reasoning_caps._load_reasoning_caps_disk(key)


def reasoning_caps_disk_save(key: str, caps) -> None:
    """``hermes_cli.models_reasoning_caps._save_reasoning_caps_disk`` — the atomic, home-guarded write."""
    from hermes_cli import models_reasoning_caps

    models_reasoning_caps._save_reasoning_caps_disk(key, caps)


def reasoning_caps_disk_ttl() -> float:
    """``hermes_cli.models_reasoning_caps._REASONING_CAPS_DISK_TTL_SECONDS``."""
    from hermes_cli import models_reasoning_caps

    return models_reasoning_caps._REASONING_CAPS_DISK_TTL_SECONDS


def codex_ranked_models(entries: object) -> dict[str, int | None]:
    """The picker's Codex models from a live catalog, in ``hermes model``'s order: each id
    (``hermes_cli.codex_models._add_context_variants(_ranked_slugs(entries), _catalog_windows(entries))``)
    and the context size a session on it gets, None where the catalog names none."""
    from agent.model_metadata import codex_extended_window, strip_codex_context_variant_suffix
    from hermes_cli import codex_models

    windows = codex_models._catalog_windows(entries)

    def size(model_id: str) -> int | None:
        base = strip_codex_context_variant_suffix(model_id)
        standard, largest = windows.get(base, (None, None))
        found = standard if base == model_id else codex_extended_window(base, standard, largest)
        return found if type(found) is int and found > 0 else None

    return {model_id: size(model_id)
            for model_id in codex_models._add_context_variants(codex_models._ranked_slugs(entries), windows)}
