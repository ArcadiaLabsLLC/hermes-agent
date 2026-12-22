"""Model controls on the existing instance and chat-session stores."""
from __future__ import annotations

from agent_runtime.chats import owner_row
from agent_runtime.upstream_doors import session_next_run

from contextlib import closing, contextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

from agent_runtime.chats import chat_session_db
from agent_runtime.chats import requested_chat_model_override
from agent_runtime.install_roots import roots
from agent_runtime.chat_turn import unsettled_chat_receipts
from agent_runtime.runtime_config import load_agent_runtime_config
from agent_runtime.chats import require_session_owner
from agent_runtime.providers import credential_pool_snapshot
from agent_runtime.chat_turn import mission_chat_turn_records
from agent_runtime.chat_turn import INFLIGHT_TURN_STATES
from agent_runtime.chats import OperatorConversationRefused, operator_session_writer
from agent_runtime.chat_views import inspection_persona, inspect_operator_settings, operator_session_read
from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.chat_turn import waiting_clarify_ticket
from agent_runtime.store import owner_runs_chat
from agent_runtime.chats import PersonaChatBusyError, persona_chat_root_lease
from agent_runtime.chats import chat_model_override_from_config, persist_chat_model_override, chat_session_model_config, log_model_selection
from agent_runtime.agents import persona_profile_context
from agent_runtime.install_roots import resolve_persona_profile
from agent_runtime.chats import choices, session_model_facts, inventory_provider, model_key, provider_id
from agent_runtime.chats import rewarm_if_ready
from agent_runtime.chats import ChatActivity, reserve_chat_read_revision, tell_chat_activity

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


def _selected_model(instance, choice: str) -> tuple[str, str, str]:
    from hermes_cli.inventory import build_model_options_payload, load_picker_context
    from hermes_cli.model_switch import switch_model

    from agent_runtime.local_llm import PROVIDER_ID
    from agent_runtime.local_llm import local_llama_provider_profile as provider_profile

    with _model_profile(instance):
        context = load_picker_context()
        with credential_pool_snapshot():
            inventory = _with_local_llama_presets(build_model_options_payload(context))
        selection = choices(inventory).get(choice)
        if selection is None:
            raise OperatorConversationRefused(_unlisted_choice_reason(choice, inventory))
        provider, model = selection
        if provider == PROVIDER_ID and model in _local_llama_presets():
            # A preset is loaded by the adapter's whole-turn lease (``provider.turn_scope``), not resolved
            # here: upstream's switch resolves the managed endpoint and refuses a server that is not up yet.
            return PROVIDER_ID, model, provider_profile().api_mode
        bare_url = _bare_custom_endpoint(inventory, provider)
        if bare_url:
            # MUTATION: pass the named providers here and test_a_chat_on_another_provider_switches_to_the_
            # model_blocks_own_endpoint reads back ``custom:test-endpoint``.
            # Named providers are left out: upstream's ``resolve_custom_provider("custom", ...)`` answers
            # the FIRST configured endpoint, so the pick ran on another endpoint's URL and key.
            result = switch_model(model, context.current_provider, context.current_model,
                current_base_url=bare_url, explicit_provider="custom", user_providers=None, custom_providers=None)
        else:
            result = switch_model(model, context.current_provider, context.current_model,
                current_base_url=context.current_base_url, explicit_provider=provider,
                user_providers=context.user_providers, custom_providers=context.custom_providers)
        if not result.success:
            raise OperatorConversationRefused(_model_unavailable_reason(provider, model))
        return result.target_provider, result.new_model, result.api_mode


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
            # MUTATION: return None and that test reddens ``model_unavailable`` (the seen refusal).
            return row["api_url"]
    return None


def operator_model_facts(params: dict) -> dict:
    revision = reserve_chat_read_revision()
    settings = inspect_operator_settings(params)
    with operator_session_read(params) as (instance, _):
        facts = _model_facts(instance, params["session_id"], settings["model"], operator_model_inventory(instance))
    return {**settings, "read_revision": revision, "facts": facts}


def authority_model_facts(instance, session_id: str, info: dict) -> dict:
    """The same facts for a chat on the session authority: ``info`` is its ``session.resume`` info, and the agent's
    default is its profile's model (an instance keeps none there, so none is saved from here)."""
    from hermes_cli.config import load_config_readonly
    from hermes_cli.inventory import load_picker_context
    from hermes_constants import resolve_reasoning_config
    from agent_runtime.agents import reasoning_effort_label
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


def operator_selected_model_facts(params: dict) -> dict:
    """Current and inherited selection facts without a provider inventory walk."""
    from hermes_cli.config import is_managed
    settings = inspect_operator_settings(params)
    model = settings["model"]
    provider, name = model["effective_provider"], model["effective_model"]
    default_provider, default_name = model["agent_provider"], model["agent_model"]
    return {**settings, "facts": {
        "session_id": params["session_id"],
        "current_model_id": model_key(provider, name) if provider and name else None,
        "default_model_id": model_key(default_provider, default_name)
                            if default_provider and default_name else None,
        "can_save_model_default": not is_managed(),
        "default_affects_inherited_sessions": True,
        "can_reset_model_override": True,
        "model_is_default": model["model_is_default"],
        "reasoning_effort": model["effective_reasoning_effort"],
        "reasoning_effort_source": model["reasoning_effort_source"],
        "reasoning_capabilities": model["reasoning_capabilities"],
    }}


def _require_idle(session_id: str) -> None:
    protected = INFLIGHT_TURN_STATES
    if (any(turn["state"] in protected for turn in mission_chat_turn_records(session_id=session_id))
            or unsettled_chat_receipts(session_id)
            or waiting_clarify_ticket(session_id) or owner_runs_chat(session_id)):
        raise OperatorConversationRefused("conversation_busy")


#: Where each scope's choice lands: the chat's SessionDB row, or the instance
#: store with this chat's override cleared so the new default is what it runs.
_SAVED = {"conversation": "session_override",
          "agent_default": "persona_instance_store+session_override_cleared"}


def _receipt_choice(params: dict) -> str | None:
    model_id = params.get("model_id") if isinstance(params.get("model_id"), str) else None
    effort = params.get("reasoning_effort")
    if not isinstance(effort, str):
        return model_id
    return f"{model_id or '-'},effort={effort or 'inherit'}"


def select_operator_model(params: dict) -> dict:
    receipt = dict(verb="runtime.operator.conversation.model.select",
                   target=params.get("session_id"), scope=str(params.get("scope") or "-"),
                   chosen=_receipt_choice(params))
    try:
        facts = _select_operator_model(params)
    except Exception as exc:
        reason = getattr(exc, "reason", None) or type(exc).__name__
        log_model_selection(**receipt, outcome=f"refused:{reason}", saved=None)
        raise
    saved = "session_override_cleared" if params.get("use_agent_default") is True else _SAVED[params["scope"]]
    log_model_selection(**receipt, outcome="applied", saved=saved)
    return facts


def _chat_effort_request(params: dict) -> str | None:
    """The chat-tier effort a selection carries: a level, ``""`` (inherit), or ``None`` (absent).

    One chat can run quick and another deep without moving their agent default, so an effort
    is a CONVERSATION choice only, and it travels alone (``model_id`` absent): the levels it is
    checked against are the chat's current model's (``reasoning_capabilities``)."""
    if "reasoning_effort" not in params:
        return None
    effort = params["reasoning_effort"]
    if (not isinstance(effort, str) or params.get("scope") != "conversation"
            or params.get("model_id") is not None or params.get("use_agent_default", False) is not False):
        raise OperatorConversationRefused("invalid_model_selection")
    return effort.strip().lower()


def _check_chat_effort(params: dict, effort: str) -> None:
    if not effort:
        return
    capabilities = inspect_operator_settings(params)["model"]["reasoning_capabilities"]
    _validate_effort(capabilities, effort, strict=False)


def _validate_effort(capabilities, effort, *, strict):
    if capabilities.get("state") == "unsupported":
        raise OperatorConversationRefused("reasoning_unsupported")
    levels = capabilities.get("levels")
    if capabilities.get("state") == "supported" and levels is not None:
        allowed = set(levels)
    elif strict:
        raise OperatorConversationRefused("reasoning_capabilities_unavailable")
    else:
        from hermes_constants import VALID_REASONING_EFFORTS
        allowed = {"none", *VALID_REASONING_EFFORTS}
    if effort not in allowed:
        raise OperatorConversationRefused("invalid_reasoning_effort")


def _select_operator_model(params: dict) -> dict:
    with operator_session_read(params) as (_, session):
        # Saved here it would answer ok and change nothing: that chat's model is ``session.mutate``'s.
        if session_next_run(session.db, params["session_id"]) is not None:
            raise OperatorConversationRefused("model_kept_by_the_session")
    effort = _chat_effort_request(params)
    if effort is not None:
        return _select_chat_effort(params, effort)
    scope, choice = params.get("scope"), params.get("model_id")
    inherit = params.get("use_agent_default", False)
    if type(inherit) is not bool or scope not in ("conversation", "agent_default"):
        raise OperatorConversationRefused("invalid_model_selection")
    if inherit and (scope != "conversation" or choice is not None):
        raise OperatorConversationRefused("invalid_model_selection")
    if not inherit and not isinstance(choice, str):
        raise OperatorConversationRefused("invalid_model_selection")
    with operator_session_read(params) as (instance, _):
        _require_idle(params["session_id"])
        selection = None if inherit else _selected_model(instance, choice)
    try:
        with persona_chat_root_lease(params["session_id"], observer_kind="model_selection"):
            _require_idle(params["session_id"])
            _write_model(params, selection, save_default=scope == "agent_default", use_agent_default=inherit)
    except PersonaChatBusyError as exc:
        raise OperatorConversationRefused("conversation_busy") from exc
    return _changed_model_facts(params)


def _select_chat_effort(params: dict, effort: str) -> dict:
    with operator_session_read(params):
        _require_idle(params["session_id"])
    try:
        with persona_chat_root_lease(params["session_id"], observer_kind="model_selection"):
            _require_idle(params["session_id"])
            _check_chat_effort(params, effort)
            # The owner-checked session-db writer has ONE authority (rule 15).
            with operator_session_writer(params) as db:
                persist_chat_model_override(session_db=db, session_id=params["session_id"],
                                             override=_with_chat_effort(db, params["session_id"], effort or None))
    except PersonaChatBusyError as exc:
        raise OperatorConversationRefused("conversation_busy") from exc
    return _changed_model_facts(params)


def _changed_model_facts(params: dict) -> dict:
    tell_chat_activity(params["session_id"], ChatActivity.MODEL_CHANGED, params.get("persona_instance_id"))
    return operator_model_facts(params)


def _with_chat_effort(db, session_id: str, effort: str | None, base: dict | None = None) -> dict:
    """The chat override with *effort* as its effort tier; *base* (default: the stored override)
    keeps its model tier. A result naming nothing clears the override."""
    if base is None:
        base = chat_model_override_from_config(chat_session_model_config(db, session_id)) or {}
    if not (base.get("provider") or base.get("model") or effort):
        return {"schema_version": 1, "clear": True}
    return {"schema_version": 1, "provider": base.get("provider"), "model": base.get("model"),
            "reasoning_effort": effort, "source": "operator", "scope": "mission_control_chat_session",
            "updated_at": datetime.now(UTC).isoformat()}


def _write_model(params: dict, selection: tuple[str, str, str] | None, *, save_default: bool,
                 use_agent_default: bool = False) -> None:
    from hermes_cli.config import is_managed

    if save_default and is_managed():
        raise OperatorConversationRefused("managed_model_default")
    provider, model, api_mode = selection if selection is not None else (None, None, None)
    with operator_session_read(params) as (instance, session):
        scope = session.scope
    db = chat_session_db.open_chat_session_db(scope, access=chat_session_db.SessionDbAccess.WRITE)
    if db is None:
        raise OperatorConversationRefused("session_db_unavailable")
    with closing(db):
        require_session_owner(owner_row(db, params["session_id"]), params.get("client_scope"))
        if save_default:
            PersonaInstanceStore().update_profile(instance.id, provider=provider,
                model=model, api_mode=api_mode, requested_by="operator")
        inherit = save_default or use_agent_default
        override = requested_chat_model_override(SimpleNamespace(
            provider=None if inherit else provider, model=None if inherit else model,
            use_agent_default=inherit))
        if save_default:
            # Saving the agent default clears this chat's MODEL tier; its own effort stays
            # (a chat model pick keeps it in persist_chat_model_override; only "use the agent
            # default" resets both).
            kept = chat_model_override_from_config(chat_session_model_config(db, params["session_id"])) or {}
            if kept.get("reasoning_effort"):
                override = _with_chat_effort(db, params["session_id"], kept["reasoning_effort"], base={})
        persist_chat_model_override(session_db=db, session_id=params["session_id"], override=override)


def select_member_model(params: dict, *, claim):
    """The same picker and effort authority as operator chat, with an exact run claim.

    One effective choice has one physical writer. Saving a default binds the
    reviewed chat override to the new default in the instance record itself.
    """
    from hermes_cli.config import is_managed

    session_id = params["session_id"]
    save_default = params["scope"] == "agent_default"
    if save_default and is_managed():
        raise OperatorConversationRefused("managed_model_default")
    effort = _chat_effort_request(params)
    try:
        with persona_chat_root_lease(session_id, observer_kind="model_selection"):
            _require_idle(session_id)
            with operator_session_read(params) as (instance, session):
                config = chat_session_model_config(session.db, session_id)
                if not config or config.get("persona_instance_id") != instance.id:
                    raise OperatorConversationRefused("session_owner_conflict")
                selection = None if effort is not None else _selected_model(instance, params["model_id"])
                _member_effort(params, config, effort)
                if save_default:
                    _save_member_default(session.db, session_id, config, instance, selection, claim)
                else:
                    _select_member_override(params, config, selection, effort, claim)
    except PersonaChatBusyError as exc:
        raise OperatorConversationRefused("conversation_busy") from exc
    tell_chat_activity(session_id, ChatActivity.MODEL_CHANGED, params["persona_instance_id"])


def _save_member_default(db, session_id, config, instance, selection, claim):
    from agent_runtime.chats import chat_model_fingerprint
    from agent_runtime.store import chat_root_config_lock

    with chat_root_config_lock(session_id):
        if chat_session_model_config(db, session_id) != config:
            raise OperatorConversationRefused("conversation_busy")
    # The root lease fences model writers. Never nest the config
    # and instance leaf locks or hold either over the run claim.
    claim()
    PersonaInstanceStore().save_chat_default(
        instance, selection, reset=chat_model_fingerprint(session_id, config))


def _select_member_override(params, config, selection, effort, claim):
    from uuid import uuid4
    session_id = params["session_id"]
    with operator_session_writer(params) as db:
        if chat_session_model_config(db, session_id) != config:
            raise OperatorConversationRefused("conversation_busy")
        if effort is not None:
            override = _with_chat_effort(db, session_id, effort or None)
        else:
            provider, model, _ = selection
            override = requested_chat_model_override(SimpleNamespace(
                provider=provider, model=model, use_agent_default=False))
            override["choice_id"] = uuid4().hex
        claim()
        persist_chat_model_override(session_db=db, session_id=session_id, override=override)


def _member_effort(params, config, effort):
    if effort is not None:
        if effort:
            capabilities = inspect_operator_settings(params)["model"]["reasoning_capabilities"]
            _validate_effort(capabilities, effort, strict=True)
        return
    retained = (chat_model_override_from_config(config) or {}).get("reasoning_effort")
    if retained:
        facts = operator_model_facts(params)["facts"]
        capabilities = next((item["reasoning_capabilities"] for item in facts["models"]
                             if item["id"] == params["model_id"]), {})
        _validate_effort(capabilities, retained, strict=True)


def select_model_and_rewarm(request: dict, *, launcher_link: Any = None) -> dict:
    """``runtime.operator.conversation.model.select``: pick the conversation's model, then rewarm Home's
    ready chat when it is the one picked on (the pick changes the agent its first message runs)."""

    facts = select_operator_model(request)
    rewarm_if_ready(request.get("session_id"), launcher_link=launcher_link)
    return facts
