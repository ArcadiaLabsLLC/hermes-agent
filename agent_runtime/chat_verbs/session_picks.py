"""A model picked in a chat on the session owner: the picks upstream's ``session.mutate`` does not know.

An agent runs on its install's providers, keys and sign-ins, which upstream's pick would look for in the agent's profile.
A model saved in Eternia's local models screen loads for the turn that runs on it, while upstream asks a running server
for its name. The menu's row for the endpoint an agent's own ``model:`` block names is no provider of upstream's.
"Use the agent's default" (``{"model": "reset"}``) finds none for an agent whose profile leaves the model to its
install's. Put over upstream's own steps, so its commit, its fences and its question about a costly model stay.
"""

from __future__ import annotations

import asyncio
from contextlib import nullcontext
from dataclasses import asdict
import functools
import json
from pathlib import Path
from typing import Any

__layer__ = "lanes"
__all__ = ["learn_eternias_model_picks"]

#: The menu's name for the endpoint of the agent's own ``model:`` block (``chats.provider_id``), and upstream's.
_OWN_ENDPOINT = ("custom:custom", "custom")
#: What a pick writes in the chat's ``model:`` block: the profile's default it was made over. It holds until that moves.
_PINNED = "selection_profile"


def learn_eternias_model_picks() -> None:
    """Called by the eternia-harness plugin's registration, so every owner has it. Once a process."""
    from gateway import session_mutation_model as upstream

    if hasattr(upstream.prepare_model, "__wrapped__"):
        return
    upstream.resolve_model_pick = _resolving(upstream.resolve_model_pick)
    upstream.configured_default = _defaulting(upstream.configured_default)
    upstream.prepare_model = _preparing(upstream.prepare_model)


def _as_its_agent(home: Path):
    """The scope an agent's turn resolves its provider in, for the profile at ``home``; nothing for a plain profile."""
    from agent_runtime.agent_readiness import persona_profile_context
    from agent_runtime.agents import profile_personas
    from agent_runtime.install_roots import resolve_persona_profile

    for persona in profile_personas(home):
        if (binding := resolve_persona_profile(persona)).readiness == "ready":
            return persona_profile_context(binding)
    return nullcontext()


def _profile() -> tuple[dict, dict]:
    """The profile's current config as written, and as its agent runs it: filled in from the install's."""
    from agent_runtime.agents import agent_profile_config
    from gateway.session_local import load_profile_config
    from gateway.session_policy import present_sections
    from hermes_constants import get_hermes_home

    home = get_hermes_home()
    written = present_sections(load_profile_config(home))
    return written, agent_profile_config(home, written)


def _own_endpoint(provider: str) -> dict | None:
    """The agent's ``model:`` block when ``provider`` names the endpoint that block gives itself."""
    from agent_runtime.agents import profile_personas
    from hermes_constants import get_hermes_home

    # MUTATION: leave the agents out and upstream's test_following_pick_validates_on_the_current_endpoint is not asked:
    # a plain profile's pick is upstream's, which asks the endpoint for the model.
    if provider not in _OWN_ENDPOINT or not profile_personas(get_hermes_home()):
        return None
    block = _profile()[1].get("model")
    return block if isinstance(block, dict) and block.get("provider") == "custom" and block.get("base_url") else None


def _saved_local_model(provider: str, model: str) -> str | None:
    """The id of the saved local model a pick names, by that id or by its server's name for it."""
    from agent_runtime.install_roots import runs_here
    from agent_runtime.local_llm import is_local_llama_provider, local_llama_catalog_visibility, saved_model_id

    if not is_local_llama_provider(provider) or not runs_here("agent_runtime.local_llm.manager"):  # a phone has none
        return None
    wanted = saved_model_id(model)
    return next((row["model_id"] for row in local_llama_catalog_visibility()["models"]
                 if row["model_id"] == wanted and row["selectable"]), None)


def _resolving(resolve):
    @functools.wraps(resolve)
    def resolve_model_pick(**kwargs):
        from agent_runtime.local_llm import PROVIDER_ID
        from hermes_cli.model_switch import ModelSwitchResult
        from hermes_cli.providers import determine_api_mode
        from persistence.core.errors import AuthorityRefusal
        from utils import base_url_host_matches

        provider, model = _named(kwargs.get("explicit_provider")), kwargs["raw_input"].strip()
        # MUTATION: drop this and test_a_saved_local_model_can_be_picked is refused, its server up or down.
        if saved := _saved_local_model(provider, model):
            return ModelSwitchResult(True, saved, PROVIDER_ID, kwargs.get("current_provider") != PROVIDER_ID,
                                     api_mode="chat_completions")
        # Not upstream's own "custom": with named endpoints in the config it answers the first of them.
        # MUTATION: drop this and test_the_agents_own_endpoint_can_be_picked is refused.
        if own := _own_endpoint(provider):
            url = own["base_url"]
            return ModelSwitchResult(True, model, "custom", kwargs.get("current_provider") != "custom", base_url=url,
                                     api_mode=own.get("api_mode") or determine_api_mode("custom", url, model))
        try:
            picked = resolve(**kwargs)
            # Of all providers only OpenRouter's route comes without a key instead of a refusal, when nothing is saved.
            # MUTATION: ask of no route and test_the_agents_own_endpoint_can_be_picked's OpenRouter is picked.
            refused, unsigned = None, not picked.api_key and base_url_host_matches(
                picked.base_url or "", "openrouter.ai") and _never_signed_in(picked.target_provider, model)
        except AuthorityRefusal as refusal:
            refused = refusal
            unsigned = refusal.reason == "model_resolution_failed" and _never_signed_in(provider, model)
        if unsigned:  # upstream's own words name a terminal command
            # MUTATION: raise ``refused`` and test_the_agents_own_endpoint_can_be_picked reads the word of a model that
            # does not exist.
            raise AuthorityRefusal("sign_in_required", field=unsigned, detail="No sign-in or key is saved for it.")
        if refused is not None:
            raise refused
        return picked

    return resolve_model_pick


def _never_signed_in(provider: str, model: str) -> str | None:
    """The provider a pick names, when it is one Hermes knows and nothing is saved here that signs in to it."""
    from agent_runtime.providers import model_auth_refusal
    from hermes_cli.auth_constants import AuthError
    from hermes_cli.providers import get_provider, normalize_provider
    from hermes_cli.runtime_provider import resolve_runtime_provider
    from utils import base_url_host_matches

    slug = normalize_provider(provider)
    if slug in ("", "custom") or get_provider(slug) is None:  # an address of your own has no sign-in
        return None
    try:
        route = resolve_runtime_provider(requested=slug)
        # OpenRouter's route comes without a key instead of a refusal; at another address none may be needed.
        # MUTATION: take it for signed in and test_the_agents_own_endpoint_can_be_picked's OpenRouter is picked.
        if route.get("api_key") or not base_url_host_matches(route.get("base_url") or "", "openrouter.ai"):
            return None
    except AuthError:
        pass
    except Exception:  # its server or its settings, which no sign-in mends
        return None
    return slug if model_auth_refusal(slug, model, missing_auth=True) == "sign_in_required" else None


def _named(provider: object) -> str:
    return str(provider or "").strip().lower()


def _defaulting(default):
    @functools.wraps(default)
    def configured_default(authority):
        from agent_runtime.chat_settings import chat_profile_config
        from gateway.session_persistence import authority_persistence
        from gateway.session_policy import profile_target

        with (scope := _as_its_agent(authority_persistence(authority).scope.profile_dir)):
            if isinstance(scope, nullcontext):
                return default(authority)
            # MUTATION: answer ``default(authority)`` and test_the_agents_default_is_followed_again is refused: no default.
            return profile_target(chat_profile_config(authority, None, _profile()[0]))

    return configured_default


def _preparing(prepare):
    @functools.wraps(prepare)
    async def prepare_model(authority, live, payload, prepared):
        from agent_runtime.chat_settings import reading_chat
        from gateway.session_mutation_model import is_model_reset
        from gateway.session_persistence import authority_persistence

        store = authority_persistence(authority)
        # MUTATION: drop the scope and test_the_agents_own_endpoint_can_be_picked's pick of the install's is refused.
        scope = await asyncio.to_thread(_as_its_agent, store.scope.profile_dir)
        with scope, reading_chat(prepared["snapshot"]["receipt"]["session_id"]):
            done = await prepare(authority, live, payload, prepared)
            if is_model_reset(payload):
                change = _unpinned
            elif own := await asyncio.to_thread(_own_endpoint, _named(payload.get("provider"))):
                change = functools.partial(_keyed, own)
            elif isinstance(scope, nullcontext):
                return done
            else:
                change = _at_the_installs_address
            return await asyncio.to_thread(_changed, store, prepared, done, change)

    return prepare_model


def _unpinned(block: dict) -> None:
    """A reset leaves the chat on its agent's model as it is at each turn. Upstream writes today's default as one more
    pick, which would hold for good over an agent whose profile names no model."""
    # MUTATION: keep it and test_the_agents_default_is_followed_again's later default is not run.
    block.pop(_PINNED, None)


def _at_the_installs_address(block: dict) -> None:
    """An agent's profile may hold an entry of the picked provider's name at another address, as a copied agent's does.
    Upstream takes a pick back whose address its entry left, and would look at that one: the pick names the provider
    alone, and the turn reads the address where it reads the key, from the install's entry."""
    from gateway.session_policy import entry_serves, profile_target

    written = _profile()[0]
    block.setdefault(_PINNED, list(profile_target(written)))
    # MUTATION: keep it and test_owner_turn_providers' picked model is not the one asked.
    if not entry_serves(block, written):
        block.pop("base_url", None)


def _keyed(own: dict, block: dict) -> None:
    """A pick of the agent's own endpoint names the variable that endpoint's key is in: upstream drops the name with the
    provider the chat ran on before. A key written in the config itself is read there at each turn."""
    from gateway.session_policy import profile_target

    # MUTATION: write none and test_the_agents_own_endpoint_can_be_picked's request has no key.
    block.update({key: own[key] for key in ("key_env", "api_key_env") if own.get(key)})
    block.setdefault(_PINNED, list(profile_target(_profile()[0])))


def _changed(store: Any, prepared: dict, done: dict, change) -> dict:
    """``done``, upstream's answer to the pick, with ``change`` made to the chat's own ``model:`` block; a question about
    the pick stays as it is. A chat of the old engine that came with a model of its own runs on the config it was opened
    with: here it goes over to its agent's, as every other chat of an agent."""
    from agent_runtime.chats import chat_in
    from gateway.session_policy import FOLLOW_ADOPTED, restore_policy

    if "policy" not in done and done.get("status") != "noop":
        return done
    receipt = prepared["snapshot"]["receipt"]
    policy = done.get("policy") or asdict(restore_policy(receipt["policy"]))
    config = json.loads(policy["config_json"])
    # MUTATION: drop it and test_the_agents_default_is_followed_again's old chat asks with no key.
    if (chat := chat_in(store, receipt["session_id"])) is not None and chat.settled:
        config[FOLLOW_ADOPTED] = True
    change(config.setdefault("model", {}))
    changed = json.dumps(config)
    return done if changed == policy["config_json"] else {**prepared, "policy": {**policy, "config_json": changed}}
