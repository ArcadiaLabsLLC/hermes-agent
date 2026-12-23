"""Conversation-scoped Work on the todo board: the operator conversation authority resolves every
reference; an operator conversation's persona instance IS the assignee (plan
``work-on-markdown-2026-10-18.md`` §6.2, doc 03 § Conversation-scoped Work)."""
from tests.serve_authority import minted
import pytest

from agent_runtime.vocabulary import STDIO_OWNER
from agent_runtime.work import service
from agent_runtime.work import Reason, WorkRefused
from tests.agent_runtime.persona_instance_mint import mint_placed_instance
from agent_runtime.work.boards.work_store import engine
from tests.agent_runtime.test_work_service import call, rows_of, start, work


def test_a_retired_native_conversation_reference_is_refused(work):
    """A ``native`` reference named a profile-scoped conversation, whose turn path is retired
    (RT-ONE-TURN-ENGINE-FOR-OPERATOR-CHAT-AND-INTELLIGENCE-CHAT): it is an unknown kind now.
    Mutation: map ``native`` to a resolver in ``work.context.resolve``'s table -> red (owner_changed, not invalid)."""
    reference = {"kind": "native", "profile": "default", "profile_home": "/nowhere", "session_id": "chat-a"}
    for operation in ("context", "list"):
        with pytest.raises(WorkRefused) as refused:
            service.work_request(operation, {**work.scope, "conversation": reference}, minted(f"runtime.work.{operation}", caller=STDIO_OWNER))
        assert refused.value.reason is Reason.INVALID


def test_operator_reference_names_its_instance_as_the_assignee(work, monkeypatch):
    """The chat's instance is the assignee, so its context offers This agent (``agent``) beside ``all``
    and a ``kind: agent`` list from the chat answers that instance's own rows (RT-FU-AN-OPERATOR-CHATS-
    WORK-CONTEXT-OFFERS-THE-AGENT-IT-TALKS-TO). Mutation: key ``agent`` on ``WorkContext.profile`` in
    ``work.context.WorkContext.wire`` -> red (scopes ``["all"]``)."""
    from agent_runtime import chat_history, chat_views

    alice = mint_placed_instance("alice", placement="agent_1", workspace_id=work.ws)
    bob = mint_placed_instance("bob", placement="agent_1", workspace_id=work.ws)
    reference = {"kind": "operator", "workspace_id": work.ws, "persona_id": alice.persona_id,
                 "persona_instance_id": alice.id, "session_id": "operator-session"}
    calls = []
    monkeypatch.setattr(chat_views, "validate_operator_conversation", lambda value: calls.append(value))
    context = call(work, "context", conversation=reference)
    assert context["scopes"] == ["agent", "all"] and context["agent_profile"] is None
    assert context["assignee"] == f"persona:{alice.id}"
    assert calls == [{**reference, **{k: work.scope[k] for k in ("install_id", "client_scope")}}]
    started = start(work, "q1", conversation=reference)["task"]  # started here: assigned, never taken
    assert started["assignee"] == f"persona:{alice.id}" and started["taken"] is None  # RT-WORK-START-NEVER-CLAIMS
    call(work, "claim", request_id="c0", slot="brain", task_id=started["id"], conversation=reference)
    later = start(work, "q2", title="Picked up later")["task"]["id"]
    start(work, "q3", title="Someone else's", assignee=f"persona:{bob.id}")
    claimed = call(work, "claim", request_id="c1", slot="brain", task_id=later, conversation=reference)["task"]
    assert claimed["taken"]["who"] == engine.claimant(alice.id) and claimed["in_conversation"] is True
    rows = rows_of(call(work, "list", view="conversation", conversation=reference))
    assert sorted(row["id"] for row in rows) == sorted([started["id"], later])
    agent = call(work, "list", kind="agent", conversation=reference)  # no assignee: the chat's instance
    assert agent["assignee"] == f"persona:{alice.id}"
    assert [row["id"] for owner in agent["owners"] for row in rows_of(owner)] == [started["id"]]

    def refuse(value):
        raise chat_history.OperatorConversationRefused("foreign_session")

    monkeypatch.setattr(chat_views, "validate_operator_conversation", refuse)
    with pytest.raises(WorkRefused) as refused:
        call(work, "list", view="all", conversation=reference)
    assert refused.value.reason is Reason.OWNER_CHANGED


def test_context_and_view_cannot_silently_fall_back_to_all_work(work):
    for params in ({"view": "conversation"}, {"view": "unsupported"},
                   {"conversation": {"kind": "unknown"}}):
        with pytest.raises(WorkRefused) as refused:
            service.work_request("list", {**work.scope, **params}, minted("runtime.work.list", caller=STDIO_OWNER))
        assert refused.value.reason is Reason.INVALID
