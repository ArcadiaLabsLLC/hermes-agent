"""The model and thinking level a person made one agent's own (``runtime.persona.instance.set_model``), in what that
agent's chats run on.

Owner ruling 2026-12-20: a copy's own choice stands above its profile's model, a pick made in the chat above both, and
the runtime default below. Upstream resolves a chat from its profile, which every copy of the agent shares, so this is
the ONE place a copy's own choice comes in: :func:`chat_profile_config` for a chat the session authority opened,
:func:`unstored_chat_config` for a messaging app's, which has no stored policy. Neither writes the profile.
"""

from __future__ import annotations

import logging
from contextvars import ContextVar
from typing import Any

from agent_runtime.vocabulary import one_reading

__layer__ = "lanes"
__all__ = ["chat_profile_config", "unstored_chat_config"]

logger = logging.getLogger(__name__)
#: The turn's own read of its profile, and by who asked what came of it.
_THE_TURNS: ContextVar[tuple | None] = ContextVar("the_turns_config", default=None)


def chat_profile_config(authority: Any, policy: Any, live: dict) -> dict:
    """``live``, the profile's current config, as the chat ``policy`` belongs to resolves from it. A turn reads its profile
    once and asks for each setting on its own, a dozen times as it begins: they share one answer, as they share the read."""

    from agent_runtime.chat_settings.persona_chat_session import chat_being_read
    from agent_runtime.upstream_doors import the_turns_profile_read

    turn = the_turns_profile_read()
    if turn is None or turn[1] is not live:
        return _resolved(authority, policy, live)
    of_turn, answers = _THE_TURNS.get() or (None, {})
    if of_turn is not turn:
        answers = {}
        _THE_TURNS.set((turn, answers))
    # The policy itself, not its value: two chats may hold equal ones, and belong to agents with models of their own.
    # MUTATION: leave the chat and the policy out and test_a_turn_resolves_its_config_once gives one chat's model to another.
    asked = id(authority), id(policy), chat_being_read()
    if asked not in answers:
        answers[asked] = policy, _resolved(authority, policy, live)  # with the policy, so that its id stays its own
    return answers[asked][1]


def _resolved(authority: Any, policy: Any, live: dict) -> dict:
    from agent_runtime.agents import agent_profile_config
    from agent_runtime.chat_settings.persona_chat_session import chat_being_read
    from gateway.session_persistence import authority_persistence

    store = authority_persistence(authority)
    with one_reading():
        config = agent_profile_config(store.scope.profile_dir, live)
        chat = _chat_of(authority, policy) or chat_being_read()
        return _with_the_agents_own(config, _copy_of(store, chat)) if chat else config


def unstored_chat_config(config: dict, store: Any, session_id: str) -> tuple[dict, dict | None]:
    """``(config, thinking)``: what a messaging app's chat runs its turn on, and the thinking level its agent copy names,
    which upstream would read from the profile's file; None for none."""

    from hermes_constants import parse_reasoning_effort

    copy = _copy_of(store, session_id)
    named = getattr(copy, "reasoning_effort", None)
    return _with_the_agents_own(config, copy), parse_reasoning_effort(named) if named else None


def _chat_of(authority: Any, policy: Any) -> str | None:
    """The live chat that holds this very ``policy``; two copies' chats may hold equal ones."""

    from gateway.config import Platform
    from gateway.session_local_recovery import local_adapter_map

    if policy is None or getattr(getattr(authority, "runner", None), "adapters", None) is None:  # none runs a chat yet
        return None
    held = getattr(local_adapter_map(authority).get(Platform.LOCAL), "policies", {})
    # MUTATION: compare with ``==`` and test_an_agents_own_model_is_what_its_chats_ask_for's other copy runs on it.
    return next((chat for chat, own in list(held.items()) if own is policy), None)


def _copy_of(store: Any, session_id: str) -> Any:
    """The agent copy whose chat it is; None for a chat that names none, or one whose record does not read: its turn is
    refused where the copy is asked for."""

    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.chats import chat_in

    chat = chat_in(store, session_id)
    if chat is None or chat.instance_id is None:
        return None
    try:
        return PersonaInstanceStore().get(chat.instance_id)
    except Exception:
        logger.debug("the agent of chat %s does not read", session_id, exc_info=True)
        return None


def _with_the_agents_own(config: dict, copy: Any) -> dict:
    """``config`` with the model and the thinking level ``copy`` names in place of the profile's."""

    if copy is None:
        return config
    if copy.model or copy.provider:
        config = {**config, "model": _own_block(config.get("model"), copy)}
    # MUTATION: leave it out and test_an_agents_own_model_is_what_its_chats_ask_for thinks as its profile.
    if copy.reasoning_effort:  # above a level the profile names for one model, as a level set in a chat is
        agent = {key: value for key, value in (config.get("agent") or {}).items() if key != "reasoning_overrides"}
        config = {**config, "agent": {**agent, "reasoning_effort": copy.reasoning_effort}}
    return config


def _own_block(block: Any, copy: Any) -> dict:
    """The ``model:`` block ``copy`` runs on. The profile's address, key and api_mode go with its own provider alone."""

    from agent_runtime.providers import canonical_provider, selected_api_mode

    block = dict(block) if isinstance(block, dict) else {"default": block} if block else {}
    theirs = str(block.get("provider") or "")
    provider = copy.provider or theirs
    # MUTATION: leave it out and test_an_agents_own_provider_is_asked_with_its_own_key's nameless endpoint is chosen.
    if provider.lower() == "custom" != theirs.lower():  # kept without its name once, and no address says which it is
        return block
    model = copy.model or block.get("default") or block.get("model")
    named = "custom:" in f"{provider} {theirs}".lower()  # two named endpoints are two providers, both ``custom``'s
    same = provider.lower() == theirs.lower() if named else canonical_provider(provider) == canonical_provider(theirs)
    # MUTATION: keep the block whatever the provider and test_an_agents_own_provider_is_asked_with_its_own_key's asks
    # the profile's address.
    kept = {key: value for key, value in block.items() if key != "model"} if same else {}
    api_mode = copy.api_mode or (kept.get("api_mode") if same else selected_api_mode(provider, model))
    own = {**kept, "default": model, "provider": provider, "api_mode": api_mode}
    return {key: value for key, value in own.items() if value}
