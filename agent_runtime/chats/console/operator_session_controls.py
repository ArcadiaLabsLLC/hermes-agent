"""Exact-owner reads and writes for a conversation's native execution settings."""
from __future__ import annotations

from agent_runtime.install_roots import roots
from agent_runtime.runtime_config import load_agent_runtime_config
from agent_runtime.chats.sessions.operator_session_access import (
    OperatorConversationRefused, exact_operator_target, inspection_identity, operator_session_read,
)
from agent_runtime.chats.sessions.chat_activity import reserve_chat_read_revision
from agent_runtime.chats.sessions.conversation_owner import ConversationOwnerError, request_client_scope
from agent_runtime.chats.sessions.chat_standing_rule import chat_standing_rule
from agent_runtime.chats.sessions.persona_chat_history.messages import ChatSessionReadRefused, existing_chat_session
from agent_runtime.chats.sessions.persona_chat_session import persona_chat_session_owner
from agent_runtime.install_roots import read_install_identity
from agent_runtime.running_work import collect_pending_approvals
from agent_runtime.workspaces import effective_workspace_id
from agent_runtime.chats.console.operator_session_inspection import (
    inspect_operator_settings, inspection_persona,
)
from agent_runtime.chats.console.operator_session_models import _require_idle
from agent_runtime.chats.sessions.persona_chat_continuity.lease import PersonaChatBusyError, persona_chat_root_lease
from agent_runtime.agents import PersonaInstanceStore, persona_profile_context
from agent_runtime.install_roots import resolve_persona_profile
from agent_runtime.chats.sessions.session_control_store import SessionControlStore
from agent_runtime.chats.sessions.session_controls import APPROVAL_CHOICES, pending_session_approvals, resolved_session_controls

__layer__ = "lanes"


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
                "standing_rule": chat_standing_rule(session.db, params["session_id"])}


def set_operator_control(params: dict) -> dict:
    required = ("setting", "value", "expected_provider", "expected_model")
    if any(key not in params for key in required):
        raise OperatorConversationRefused("invalid_setting")
    key, value = params.get("setting"), params.get("value")
    if key not in ("approval_mode", "service_tier") or (value is not None and not isinstance(value, str)):
        raise OperatorConversationRefused("invalid_setting")
    # Validate the full owner before creating a lease or touching a settings path.
    with operator_session_read(params):
        pass
    try:
        with persona_chat_root_lease(params["session_id"], observer_kind="session_settings"):
            _require_idle(params["session_id"])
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
        return pending_session_approvals(root)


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
    with operator_session_read(params) as (_, session):
        # Every turn of the chat runs in this process, so its queue is the one to answer.
        if resolve_gateway_approval(params["session_id"], choice, request_id=request_id) != 1:
            raise OperatorConversationRefused("approval_expired")
        return {**inspection_identity(params, session.owner), "approval_id": request_id,
                "choice": choice, "accepted": True}
