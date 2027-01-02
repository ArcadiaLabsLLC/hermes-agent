"""The models a chat may run on, as the picker reads them."""
from __future__ import annotations

from contextlib import contextmanager

from agent_runtime.install_roots import roots
from agent_runtime.runtime_config import load_agent_runtime_config
from agent_runtime.providers import credential_pool_snapshot
from agent_runtime.turn_requests import chat_may_be_busy
from agent_runtime.chat_history import OperatorConversationRefused, operator_session_read
from agent_runtime.chat_verbs.operator_session_inspection import inspect_operator_settings, inspection_persona
from agent_runtime.agent_readiness import persona_profile_context
from agent_runtime.install_roots import resolve_persona_profile
from agent_runtime.chat_settings import choices, session_model_facts, inventory_provider, model_key, provider_id
from agent_runtime.chats import reserve_chat_read_revision
from agent_runtime.vocabulary import one_reading

__layer__ = "lanes"


@contextmanager
def _model_profile(instance):
    persona = inspection_persona(instance, load_agent_runtime_config())
    binding = resolve_persona_profile(persona)
    if binding.readiness != "ready":
        raise OperatorConversationRefused("profile_unavailable")
    with persona_profile_context(binding, runtime_root=roots.store_root()):
        yield


def operator_model_inventory(instance) -> dict:
    from hermes_cli.inventory import build_model_options_payload, load_picker_context

    with _model_profile(instance), credential_pool_snapshot():
        return _with_local_llama_presets(build_model_options_payload(load_picker_context()))


def _local_llama_presets() -> dict[str, str]:
    """The selectable presets saved in Mission Control's local llama screens (RT-LOCAL-LLAMA-PRESET-PICKABLE).

    Upstream's picker row for ``llamacpp`` (``hermes_cli.inventory._local_runtime_row``) knows only the
    staged ``<root>/models/*.gguf``; a preset is the fork adapter's (``llamacpp`` + preset UUID, the id a
    persona stores), so the console offered it from the visibility block and the pick was refused."""
    from agent_runtime.local_llm import local_llama_catalog_visibility as catalog_visibility

    try:
        block = catalog_visibility()
    except Exception:  # an unreadable adapter config offers no presets; the other rows still answer
        return {}
    return {row["model_id"]: row.get("display_name") or row["model_id"]
            for row in block.get("models", ()) if row.get("selectable")}


def _with_local_llama_presets(payload: dict) -> dict:
    from agent_runtime.local_llm import PROVIDER_ID

    presets = _local_llama_presets()
    if not presets:
        return payload
    rows = list(payload.get("providers") or ())
    for index, row in enumerate(rows):
        if provider_id(row) == PROVIDER_ID:
            models = list(row.get("models") or ())
            rows[index] = {**row, "authenticated": True, "model_labels": presets,
                           "models": models + [m for m in presets if m not in models]}
            break
    else:
        # ``model_labels``: the preset's saved name, so the chat's model chip never reads a UUID.
        rows.append({"slug": PROVIDER_ID, "name": "Local", "authenticated": True, "models": list(presets),
                     "model_labels": presets, "total_models": len(presets), "source": "local-llama"})
    return {**payload, "providers": rows}


def _unlisted_choice_reason(choice: str, inventory: dict) -> str:
    """Only a current inventory route can explain a missing offer. Never probe a caller-supplied slug."""
    for row in inventory.get("providers", ()):
        provider = provider_id(row)
        if not provider:
            continue
        for model in row.get("models") or ():
            if isinstance(model, str) and model_key(provider, model) == choice:
                return _model_unavailable_reason(provider, model, missing_auth=row.get("authenticated") is False)
    return "model_unavailable"


def _model_unavailable_reason(provider: str, model: str, *, missing_auth: bool = False) -> str:
    from agent_runtime.providers import model_auth_refusal

    return model_auth_refusal(provider, model, missing_auth=missing_auth) or "model_unavailable"


def _bare_custom_endpoint(inventory: dict, provider: str) -> str | None:
    """The base URL when ``provider`` is the ``model:`` block's own endpoint, else None.

    That endpoint (``provider: custom`` + ``base_url``, the QA fixture's) is the picker's bare
    ``custom`` row, keyed ``custom:custom`` by :func:`provider_id`; upstream knows no provider by that
    name and refused the pick ``Unknown provider`` (RT-CHAT-MODEL-SWITCH-TO-A-LISTED-CUSTOM-ENDPOINT).
    Upstream resolves it as the bare ``custom`` at its base URL."""
    for row in inventory.get("providers", ()):
        if (row.get("is_user_defined") and row.get("slug") == "custom" and row.get("api_url")
                and provider_id(row) == provider):
            return row["api_url"]
    return None


def operator_model_facts(params: dict) -> dict:
    revision = reserve_chat_read_revision()
    settings = inspect_operator_settings(params)
    # One question: each provider's key and home is looked up once for the list, the model and the lane it bills.
    with operator_session_read(params) as (instance, _), one_reading():
        facts = _model_facts(instance, params["session_id"], settings["model"], operator_model_inventory(instance))
    return {**settings, "read_revision": revision, "facts": facts}


def outward_model_facts(instance_id: str, facts: dict) -> dict:
    """*facts* for a caller that is not this machine's owner: the picker's accounts under their neutral names, read
    under the agent's profile, whose sign-ins they are."""
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.providers import outward_accounts

    usage = facts.get("provider_usage") or {}
    if not any("accounts" in block for block in usage.values()):
        return facts
    with _model_profile(PersonaInstanceStore().get(instance_id)):
        return {**facts, "provider_usage": {
            provider: {**block, "accounts": outward_accounts(provider, block["accounts"])} if "accounts" in block else block
            for provider, block in usage.items()}}


def authority_model_facts(instance, session_id: str, info: dict) -> dict:
    """The same facts for a chat on the session authority: ``info`` is its ``session.resume`` info, and the agent's
    default is its profile's model (an instance keeps none there, so none is saved from here)."""
    from hermes_cli.config import load_config_readonly
    from hermes_cli.inventory import load_picker_context
    from hermes_constants import resolve_reasoning_config
    from agent_runtime.agent_readiness import reasoning_effort_label
    from agent_runtime.local_llm import PROVIDER_ID, model_alias

    revision, inventory = reserve_chat_read_revision(), operator_model_inventory(instance)
    with _model_profile(instance):
        default = load_picker_context()
        default_effort = reasoning_effort_label(resolve_reasoning_config(load_config_readonly() or {}, info.get("model")))
    provider, name = info.get("provider") or default.current_provider, info.get("model")
    saved = next((model for model in _local_llama_presets() if model_alias(model) == name), None)
    if saved is not None:  # the picker names the saved model, the session its server's name for it
        provider, name = PROVIDER_ID, saved
    effort = info.get("reasoning_effort") or None
    facts = _model_facts(instance, session_id, {
        "effective_provider": provider, "effective_model": name,
        "agent_provider": default.current_provider, "agent_model": default.current_model,
        "effective_reasoning_effort": effort,
        "reasoning_effort_source": "profile" if effort == default_effort else "conversation",
        "reasoning_capabilities": None, "model_is_default": None}, inventory)
    current = next((row for row in facts["models"] if row["id"] == facts["current_model_id"]), {})
    return {"read_revision": revision, "facts": {
        **facts, "can_save_model_default": False,
        "model_is_default": facts["current_model_id"] == facts["default_model_id"],
        "reasoning_capabilities": current.get("reasoning_capabilities")}}


def offered_model(instance, choice: str) -> tuple[str, str]:
    """``choice``'s provider and model as upstream's switch names them; one the agent's profile does not offer is
    refused with why."""
    from agent_runtime.local_llm import PROVIDER_ID, model_alias

    inventory = operator_model_inventory(instance)
    selection = choices(inventory).get(choice)
    if selection is None:
        raise OperatorConversationRefused(_unlisted_choice_reason(choice, inventory))
    provider, model = selection
    if provider == PROVIDER_ID and model in _local_llama_presets():
        return provider, model_alias(model)  # the name its server knows the saved model by
    return ("custom" if _bare_custom_endpoint(inventory, provider) else provider), model


def _model_facts(instance, session_id: str, model: dict, inventory: dict) -> dict:
    from hermes_cli.config import is_managed

    image_mode = _image_input_mode(instance, model["effective_provider"], model["effective_model"])
    billed_lane = _next_turn_billed_lane(instance, inventory, model["effective_provider"],
                                         model["effective_model"])
    effort = {"reasoning_effort": model["effective_reasoning_effort"],
              "reasoning_effort_source": model["reasoning_effort_source"],
              "reasoning_capabilities": model["reasoning_capabilities"]}
    # The default is named by the inventory's id, as ``facts`` names the current model: one endpoint,
    # one id (RT-FU-A-CHATS-AGENT-DEFAULT-NAMES-ITS-CUSTOM-ENDPOINT-THE-WAY-ITS-CURRENT-MODEL-DOES).
    # MUTATION: use ``model["agent_provider"]`` unmapped and
    # test_the_agent_default_names_the_model_blocks_endpoint_as_its_current_model_does reddens.
    name = model["agent_model"]
    provider = inventory_provider(model["agent_provider"], name, inventory)
    with _model_profile(instance):
        projected = session_model_facts(session_id, {"info": {
            "provider": model["effective_provider"], "model": model["effective_model"],
        }}, inventory, instance=instance, agent_provider=provider)
    return {
        **projected, "default_model_id": model_key(provider, name) if provider and name else None,
        "can_save_model_default": not is_managed(),
        "default_affects_inherited_sessions": True,
        "can_reset_model_override": True,
        "model_is_default": model["model_is_default"], **effort,
        "image_input_mode": image_mode,
        "billed_lane": billed_lane,
    }


#: ``facts.billed_lane``: the account or plan lane the next turn bills, for the pre-send warning
#: (RT-FU-A-CHATS-USAGE-NAMES-THE-EXACT-BILLED-LANE; states in ``agent_runtime.providers.billed_lane``), read
#: under the persona's profile, whose credential pool the turn draws on.
def _next_turn_billed_lane(instance, inventory: dict, provider, model) -> dict:
    from agent_runtime.providers import next_turn_billed_lane

    with _model_profile(instance):
        return next_turn_billed_lane(inventory_provider(provider, model, inventory), model)


#: ``facts.image_input_mode``: how the turn's model takes an attached image (RT-CONV-MODELS-IMAGE-INPUT):
#: ``native`` (the model sees it), ``text`` (an auxiliary vision model describes it first), or ``None``
#: when no model is resolved. The same ``decide_image_input_mode`` the turn itself runs, under the
#: persona's profile config.
def _image_input_mode(instance, provider, model) -> str | None:
    from agent.image_routing import decide_image_input_mode
    from hermes_cli.config import load_config_readonly

    if not provider or not model:
        return None
    try:
        with _model_profile(instance):
            return decide_image_input_mode(str(provider), str(model), load_config_readonly())
    except OperatorConversationRefused:
        return None


def require_idle(session_id: str) -> None:
    if chat_may_be_busy(session_id):
        raise OperatorConversationRefused("conversation_busy")
