"""Model transports and local models: the Codex cache keys and declared efforts, the reasoning caps disk cache, and a GGUF file's header.

Hook-PR rows (each door goes when upstream publishes its name):
- ``FH-UP-MODEL-TRANSPORTS-PUBLISH-CACHE-KEYS-REASONING-CAPS-AND-GGUF-HEADERS``
"""

from __future__ import annotations

from pathlib import Path

__layer__ = "models"
__all__ = [
    "codex_bounded_prompt_cache_key",
    "codex_cache_scope_from_session_id",
    "codex_content_cache_key",
    "codex_profile_declared_efforts",
    "codex_ranked_models",
    "gguf_file_header",
    "reasoning_caps_disk_load",
    "reasoning_caps_disk_save",
    "reasoning_caps_disk_ttl",
]


def codex_bounded_prompt_cache_key(key):
    """``agent.transports.codex._bounded_prompt_cache_key`` — read by ``cache_routing``."""
    from agent.transports.codex import _bounded_prompt_cache_key

    return _bounded_prompt_cache_key(key)


def codex_cache_scope_from_session_id(session_id):
    """``agent.transports.codex._cache_scope_from_session_id`` — read by ``cache_routing``."""
    from agent.transports.codex import _cache_scope_from_session_id

    return _cache_scope_from_session_id(session_id)


def codex_content_cache_key(instructions, tools, scope):
    """``agent.transports.codex._content_cache_key`` — read by ``cache_routing``."""
    from agent.transports.codex import _content_cache_key

    return _content_cache_key(instructions, tools, scope)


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


def gguf_file_header(path: Path):
    """``hermes_cli.local_runtime.gguf._read_part`` — ONE file's own GGUF header.

    Since v0.21.6 the public ``read_gguf_header`` reads a MODEL: a split member
    answers with the first part's metadata and the parts' summed tensors, so it
    cannot say what a given shard file holds. The local llama adapter's shard check
    needs each file's own ``split.*`` keys. Door wanted: publish ``_read_part``."""
    from hermes_cli.local_runtime.gguf import _read_part

    return _read_part(Path(path))


def codex_ranked_models(entries: object) -> list[str]:
    """``hermes_cli.codex_models._add_context_variants(_ranked_slugs(entries), _catalog_windows(entries))``: the
    picker's Codex model ids from a live catalog, ranked and with the context variants the catalog's own windows
    allow, as ``hermes model`` lists them."""
    from hermes_cli import codex_models

    return codex_models._add_context_variants(codex_models._ranked_slugs(entries), codex_models._catalog_windows(entries))
