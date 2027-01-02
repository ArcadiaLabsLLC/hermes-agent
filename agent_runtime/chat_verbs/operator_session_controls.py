"""Exact-owner reads and writes for a conversation's native execution settings."""
from __future__ import annotations

from agent_runtime.install_roots import roots
from agent_runtime.runtime_config import load_agent_runtime_config
from agent_runtime.chat_history import (
    OperatorConversationRefused, exact_operator_target, inspection_identity, operator_session_read)
from agent_runtime.chats import is_story, reserve_chat_read_revision
from agent_runtime.chats import ConversationOwnerError, request_client_scope
from agent_runtime.chat_settings import chat_scene, chat_setup, chat_standing_rule
from agent_runtime.chat_history import ChatSessionReadRefused, existing_chat_session
from agent_runtime.chats import persona_chat_session_owner
from agent_runtime.install_roots import read_install_identity
from agent_runtime.running_work import collect_pending_approvals
from agent_runtime.agents import effective_workspace_id
from agent_runtime.chat_verbs.operator_session_inspection import inspect_operator_settings, inspection_persona
from agent_runtime.chat_verbs.operator_session_models import require_idle
from agent_runtime.chats import PersonaChatBusyError, persona_chat_root_lease
from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.agent_readiness import persona_profile_context
from agent_runtime.install_roots import resolve_persona_profile
from agent_runtime.chat_settings import SessionControlStore
from agent_runtime.chat_settings import (
    APPROVAL_CHOICES, approval_row, pending_session_approvals, resolved_session_controls)
from agent_runtime.turn_requests import AuthorityClient
from agent_runtime.store import OwnerChat, owner_work

__layer__ = "lanes"


def _story(db, root: str) -> bool | None:
    """Whether the chat is a story, whose memory is its own whatever its setup says; ``None``: it cannot be told."""
    try:
        return is_story(db, root)
    except ValueError:
        return None


def operator_control_facts(params: dict) -> dict:
    selection = inspect_operator_settings(params)["model"]
    with operator_session_read(params) as (instance, session):
        persona = inspection_persona(instance, load_agent_runtime_config())
        binding = resolve_persona_profile(persona)
        if binding.readiness != "ready":
            raise OperatorConversationRefused("profile_unavailable")
        with persona_profile_context(binding, runtime_root=roots.store_root()):
            from hermes_cli.config import load_config_readonly
            config_model = load_config_readonly().get("model") or {}
            base_url = getattr(instance, "base_url", None) or (config_model.get("base_url") if isinstance(config_model, dict) else None)
            controls = resolved_session_controls(params["session_id"],
                provider=selection["effective_provider"], model=selection["effective_model"], base_url=base_url,
                api_mode=selection["reasoning_capabilities"].get("api_mode"))
        # The chat's standing rule beside its other settings (``None`` when never set; ``text`` ``None`` once cleared).
        return {**inspection_identity(params, session.owner), "controls": controls,
                "standing_rule": chat_standing_rule(session.db, params["session_id"]),
                "scene": chat_scene(session.db, params["session_id"]),
                "setup": chat_setup(session.db, params["session_id"]),
                "story": _story(session.db, params["session_id"])}


def set_operator_control(params: dict) -> dict:
    required = ("setting", "value", "expected_provider", "expected_model")
    if any(key not in params for key in required):
        raise OperatorConversationRefused("invalid_setting")
    key, value = params.get("setting"), params.get("value")
    if key not in ("approval_mode", "service_tier") or (value is not None and not isinstance(value, str)):
        raise OperatorConversationRefused("invalid_setting")
    # Validate the full owner before creating a lease or touching a settings path.
    with operator_session_read(params, change=key == "approval_mode"):  # half of the chat's level
        pass
    try:
        with persona_chat_root_lease(params["session_id"], observer_kind="session_settings"):
            require_idle(params["session_id"])
            facts = operator_control_facts(params)
            controls = facts["controls"]
            if (params.get("expected_provider"), params.get("expected_model")) != (controls["provider"], controls["model"]):
                raise OperatorConversationRefused("model_changed")
            section = controls["approval" if key == "approval_mode" else "speed"]
            if not section["writable"]:
                raise OperatorConversationRefused("setting_managed")
            if value is not None and value not in {row["id"] for row in section["options"]}:
                raise OperatorConversationRefused("setting_unavailable")
            SessionControlStore().update(params["session_id"], key, value)
    except PersonaChatBusyError as exc:
        raise OperatorConversationRefused("conversation_busy") from exc
    return operator_control_facts(params)


def _approval_rows(instance, root: str) -> list[dict]:
    persona = inspection_persona(instance, load_agent_runtime_config())
    binding = resolve_persona_profile(persona)
    with persona_profile_context(binding, runtime_root=roots.store_root()):
        return pending_session_approvals(root) or _owner_approvals(root)


def _chats_waiting_on_the_owner() -> list[OwnerChat]:
    """The chats whose turn the session owner says waits for a person; an owner that does not answer is no "none"."""
    work = owner_work()
    if not work.answered:
        raise OperatorConversationRefused("approval_inventory_unavailable")
    return [chat for chat in work.chats if chat.waiting]


def _owner_approvals(root: str) -> list[dict]:
    """The approvals the session owner holds for the chat ``root``. It names no deadline: ``expires_at`` is None."""
    return [approval_row(prompt["prompt_id"], prompt["command"], prompt["description"], None,
                         in_this_chat="session" in (prompt.get("choices") or ()))
            for chat in _chats_waiting_on_the_owner() if chat.session_id == root
            for prompt in AuthorityClient().prompts(chat.home, root) if prompt["kind"] == "approval"]


def _read_candidate(root: str, install: str, account: str) -> list[dict] | None:
    """Check ownership in the native head before resolving any holder or looking at any card."""
    try:
        with existing_chat_session(session_id=root, client_scope=account) as session:
            holder = persona_chat_session_owner(session.db, root)
            if not holder:
                return None
            instance = PersonaInstanceStore().get(holder)
            address = {"persona_instance_id": holder, "persona_id": instance.persona_id,
                       "workspace_id": effective_workspace_id(instance, active_workspace_id=None)}
            checked = exact_operator_target({**address, "session_id": root, "install_id": install,
                                             "client_scope": account})
            return [{**address, **row} for row in _approval_rows(checked, root)]
    except ChatSessionReadRefused as exc:
        if exc.envelope.get("error_kind") == "session_db_unavailable":
            raise
        return None
    except OperatorConversationRefused as exc:
        if exc.reason in ("foreign_session", "agent_retired", "agent_changed", "workspace_changed"):
            return None
        raise


def _install_approvals(params: dict) -> dict:
    if set(params) != {"scope", "install_id", "client_scope"} or params["scope"] != "install":
        raise OperatorConversationRefused("invalid_parameters")
    try:
        account = request_client_scope(params)
    except ConversationOwnerError as exc:
        raise OperatorConversationRefused(exc.reason) from exc
    install = read_install_identity(roots.store_root()).install_id
    if not install or params["install_id"] != install:
        raise OperatorConversationRefused("installation_changed")
    revision = reserve_chat_read_revision()
    try:
        rows = collect_pending_approvals(lambda root: _read_candidate(root, install, account))
        told = {row["session_id"] for row in rows}
        rows += [{"session_id": root, **row} for root in {chat.session_id for chat in _chats_waiting_on_the_owner()} - told
                 for row in _read_candidate(root, install, account) or ()]
    except Exception as exc:
        # A partial result would make waiting work disappear from Home.
        raise OperatorConversationRefused("approval_inventory_unavailable") from exc
    return {"scope": "install", "install_id": install, "read_revision": revision, "approvals": rows}


def operator_approval_facts(params: dict) -> dict:
    if "scope" in params:
        return _install_approvals(params)
    with operator_session_read(params) as (instance, session):
        return {**inspection_identity(params, session.owner),
                "approvals": _approval_rows(instance, params["session_id"])}


def respond_operator_approval(params: dict) -> dict:
    from approval.gate import resolve_gateway_approval

    request_id, choice = params.get("approval_id"), params.get("choice")
    if not isinstance(request_id, str) or not request_id or choice not in APPROVAL_CHOICES:
        raise OperatorConversationRefused("invalid_approval_response")
    with operator_session_read(params) as (instance, session):
        root = params["session_id"]
        # MUTATION: drop it and test_an_answer_for_the_chat_covers_the_kind_there_only's schedule takes it as once.
        if choice == "session" and not any(
                row["id"] == request_id and any(offered["id"] == choice for offered in row["choices"])
                for row in _approval_rows(instance, root)):
            raise OperatorConversationRefused("invalid_approval_response")
        # A turn of this process waits in its own queue, a turn of the session owner in the owner's.
        if resolve_gateway_approval(root, choice, request_id=request_id) != 1 and not any(
                AuthorityClient().answer_approval(chat.home, root, request_id, choice)
                for chat in _chats_waiting_on_the_owner() if chat.session_id == root):
            raise OperatorConversationRefused("approval_expired")
        return {**inspection_identity(params, session.owner), "approval_id": request_id,
                "choice": choice, "accepted": True}
