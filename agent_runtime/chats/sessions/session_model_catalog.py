"""Provider-owned model choices projected for native conversation clients."""
from __future__ import annotations

import json

__layer__ = "lanes"


def model_key(provider: str, model: str) -> str:
    return json.dumps([provider, model], ensure_ascii=False, separators=(",", ":"))


def provider_id(row: dict) -> str | None:
    slug = row.get("slug")
    if not isinstance(slug, str):
        return None
    if row.get("is_user_defined"):
        from hermes_cli.providers import custom_provider_slug
        return custom_provider_slug(slug, slug)
    return slug


def choices(inventory: dict) -> dict[str, tuple[str, str]]:
    result = {}
    for provider in inventory.get("providers", ()):
        slug = provider_id(provider)
        if not isinstance(slug, str) or provider.get("authenticated") is False:
            continue
        unavailable = provider.get("unavailable_models") or []
        for model in provider.get("models", ()):
            if isinstance(model, str) and model not in unavailable:
                result[model_key(slug, model)] = (slug, model)
    return result


def inventory_provider(provider, model, inventory: dict):
    """The inventory's id for a session's ``info.provider`` (RT-MODEL-SELECT-CUSTOM-PROVIDER-UNCONFIRMED).

    A Custom-endpoint choice is keyed ``custom:<slug>`` (:func:`provider_id`), but the session's
    runtime reports the canonical ``custom`` — so a selected custom model never confirmed and every
    pick answered ``unknown``. Map ``custom`` to the ONE user-defined provider offering ``model``;
    with none or several, the provider stays as reported (ambiguity is not guessed away).
    """
    if provider != "custom" or not model:
        return provider
    matches = {provider_id(row) for row in inventory.get("providers", ())
               if row.get("is_user_defined") and model in (row.get("models") or ())}
    return matches.pop() if len(matches) == 1 else provider


def session_model_facts(conversation_id: str, snapshot: dict, inventory: dict, *,
                        instance=None, agent_provider: str | None = None) -> dict:
    """Project each offered pair under the caller's active profile, without switching routes."""
    info = snapshot.get("info") or {}
    model = info.get("model")
    provider = inventory_provider(info.get("provider"), model, inventory)
    current = model_key(provider, model) if provider and model else None
    offered = choices(inventory)
    efforts = _choice_efforts(offered, inventory, instance, agent_provider)
    releases = _choice_releases(offered)
    labels = {provider_id(row): row.get("name") or row["slug"]
              for row in inventory.get("providers", ()) if isinstance(row.get("slug"), str)}
    # A row may name its models (``model_labels``: the local llama presets, RT-LOCAL-LLAMA-PRESET-PICKABLE).
    model_labels = {provider_id(row): row.get("model_labels") or {}
                    for row in inventory.get("providers", ()) if isinstance(row.get("slug"), str)}
    connected = {provider_id(row) for row in inventory.get("providers", ())
                 if row.get("authenticated") is not False}
    return {"session_id": conversation_id, "current_model_id": current,
            "model_selection_required": not model or provider not in connected,
            "models": [{"id": key, "label": model_labels.get(provider, {}).get(model, model), "provider_id": provider,
                        "provider_label": labels[provider], "reasoning_capabilities": efforts[key], **releases[key]}
                       for key, (provider, model) in offered.items()],
            "usage": info.get("usage") or {},
            "provider_usage": provider_usage(inventory)}


def _choice_releases(offered: dict) -> dict[str, dict]:
    """Each choice's ``family`` and ``release_date`` (``YYYY-MM-DD``; a later date is a later release), as
    upstream's models.dev catalogue knows them for that exact provider and model. Read from the held or disk
    cache only (``get_model_info``'s ``allow_network=False``), so the picker never waits on the network.
    What the catalogue does not know is None; nothing is guessed from the id."""
    from datetime import datetime

    from agent.models_dev import get_model_info
    from hermes_cli.config import load_config_readonly

    config = load_config_readonly() or {}
    result = {}
    for key, (provider, name) in offered.items():
        info = get_model_info(provider, name, allow_network=False, config=config)
        family = getattr(info, "family", None)
        try:
            released = datetime.strptime(getattr(info, "release_date", None) or "", "%Y-%m-%d").date().isoformat()
        except (TypeError, ValueError):
            released = None
        result[key] = {"family": family if isinstance(family, str) and family else None,
                       "release_date": released}
    return result


def _choice_efforts(offered: dict, inventory: dict, instance, agent_provider: str | None) -> dict:
    """Enrich only the fresh picker rows, inside their profile. Keep the provider inventory untouched."""
    from hermes_cli.config import load_config_readonly
    from hermes_constants import resolve_reasoning_config
    from agent_runtime.providers import (
        reasoning_capabilities, reasoning_catalog_read, selected_api_mode, turn_api_mode,
    )
    from agent_runtime.chats.sessions.persona_chat_session import reasoning_effort_label

    config = load_config_readonly() or {}
    block = config.get("model")
    defaults = block if isinstance(block, dict) else {}
    tier_mode = getattr(instance, "api_mode", None) or defaults.get("api_mode")
    sources = {provider_id(row): row for row in inventory.get("providers", ())
               if row.get("authenticated") is not False}
    result = {}
    with reasoning_catalog_read():
        for key, (provider, name) in offered.items():
            row = sources[provider]
            endpoint = row.get("api_url")
            if provider == agent_provider:
                endpoint = endpoint or getattr(instance, "base_url", None) or defaults.get("base_url")
            mode = row.get("api_mode")
            if not mode and agent_provider and tier_mode:
                mode = turn_api_mode(agent_provider, tier_mode, provider, name)
            result[key] = reasoning_capabilities(
                provider, name, config=config, base_url=endpoint,
                api_mode=mode or selected_api_mode(provider, name),
                default_effort=reasoning_effort_label(resolve_reasoning_config(config, name)),
            ).wire()
    return result


def provider_usage(inventory: dict) -> dict[str, dict]:
    """Each signed-in provider's account usage, exactly as upstream's picker carries it.

    ``hermes_cli.inventory`` attaches ``usage`` from its cache only (a background refresh is
    queued, never awaited): ``{"windows": [...]}`` for a single-account provider, or
    ``{"accounts": [{id, label, windows, state, resets_at}]}`` for a multi-entry credential
    pool, each window ``{label, used_percent, resets_at, scope}``. A provider with no fresh
    snapshot is absent — never a guessed gauge. Usage is a percent: no upstream fetcher
    reports an absolute used/limit pair."""
    result = {}
    for row in inventory.get("providers", ()):
        slug, usage = provider_id(row), row.get("usage")
        if isinstance(slug, str) and isinstance(usage, dict) and usage:
            result[slug] = usage
    return result
