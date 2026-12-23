"""Resolve chat identity at its existing owner; never persist another binding."""
from __future__ import annotations

from dataclasses import dataclass

from agent_runtime.work.boards.model import text
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

__layer__ = "lanes"


@dataclass(frozen=True)
class WorkContext:
    session: str | None
    profile: str | None
    can_start: bool = False
    assignee: str | None = None

    def wire(self):
        # ``agent`` is offered when the chat names the instance it talks to: the agent view
        # (``runtime.work.list`` with ``kind: agent``) lists that assignee's rows. ``conversation``
        # left the wire with Eternia's This chat (owner 2026-12-04).
        # MUTATION: key ``agent`` on ``self.profile`` again and
        # test_operator_reference_names_its_instance_as_the_assignee reddens.
        return {"agent_profile": self.profile, "can_start": self.can_start, "assignee": self.assignee,
                "scopes": [*(["agent"] if self.assignee else []), "all"]}


def resolve(reference, client, caller, install):
    if not isinstance(reference, dict):
        raise WorkRefused(Reason.INVALID)
    # ``native`` (a profile-scoped conversation) is retired with its turn path (RT-ONE-TURN-ENGINE-FOR-OPERATOR-
    # CHAT-AND-INTELLIGENCE-CHAT): every chat a work item names is an operator chat.
    resolver = {"operator": _operator}.get(reference.get("kind"))
    if resolver is None:
        raise WorkRefused(Reason.INVALID)
    return resolver(reference, text(client), caller, install)


def _operator(reference, client, caller, install):
    from agent_runtime.chat_history import OperatorConversationRefused
    from agent_runtime.chat_views import validate_operator_conversation

    try:
        if reference.get("client_scope", client) != client or reference.get("install_id", install) != install:
            raise WorkRefused(Reason.DENIED)
        validate_operator_conversation({**reference, "install_id": install, "client_scope": client})
    except OperatorConversationRefused as exc:
        raise WorkRefused(Reason.OWNER_CHANGED) from exc
    # The persona instance the operator is talking to IS the assignee its work goes to.
    return WorkContext(text(reference.get("session_id"), maximum=512), None, True,
                       assignee=f"persona:{text(reference.get('persona_instance_id'), maximum=512)}")
