"""The Work door re-resolves each authorized destination and supplies copy facts only."""
from tests.serve_authority import minted
import pytest

from agent_runtime import chat_history, chat_views
from agent_runtime.vocabulary import STDIO_OWNER
from agent_runtime.work import Reason, WorkRefused, conversation_targets
from tests.agent_runtime.persona_instance_mint import mint_placed_instance
from tests.agent_runtime.placed_agent import PERSONA, WORKSPACE, qa_persona, placed_agent  # noqa: F401  (fixtures)
from tests.agent_runtime.test_instance_history import create, chat_head
from tests.agent_runtime.test_work_service import work, call, rows_of, start


def test_target_binds_source_account_queue_and_instance(work, monkeypatch):
    """MUTATION: ignore the selected token and route to the first chat. Reassignment then succeeds."""
    alice = mint_placed_instance("alice", placement="agent_1", workspace_id=work.ws)
    bob = mint_placed_instance("bob", placement="agent_2", workspace_id=work.ws)

    def chat(person, session):
        return dict(kind="operator", session_id=session, persona_id=person.persona_id, workspace_id=work.ws,
                    persona_instance_id=person.id)

    source = chat(alice, "session-a")
    directory = [dict(source, openable=True), dict(chat(bob, "session-b"), openable=True),
                 dict(chat(alice, "private"), openable=False)]
    seen = []
    monkeypatch.setattr(chat_views, "validate_operator_conversation", lambda ref: seen.append(ref))
    monkeypatch.setattr(chat_history, "list_instance_conversations", lambda params: {"conversations": directory,
                                                                           "next_cursor": None})
    def page(**params):
        return conversation_targets({**work.scope, "conversation": source, "limit": 1, **params}, minted("runtime.operator.conversation.targets", caller=STDIO_OWNER))

    first = page()
    assert first["targets"][0]["kind"] == "this_chat"
    second = page(cursor=first["cursor"])
    item, = second["targets"]
    assert item["kind"] == "other_chat" and second["cursor"] is None
    assert "session-b" not in str(item) and bob.id not in str(item)
    args = dict(conversation=source, target_id=item["target_id"])
    with pytest.raises(WorkRefused) as mixed:
        start(work, "mixed", **args, slot="brain")
    assert mixed.value.reason == Reason.INVALID
    accepted = start(work, "send", **args)["task"]
    assert accepted["assignee"] == f"persona:{bob.id}" and accepted["status"] == "READY"
    assert start(work, "send", **args)["receipt"]["replayed"]
    assert all(ref["client_scope"] == work.scope["client_scope"] for ref in seen)
    directory[1] = dict(chat(bob, "new-session"), openable=True)
    with pytest.raises(WorkRefused) as stale:
        start(work, "stale", **args)
    assert stale.value.reason == Reason.TARGET_CHANGED
    assert len(rows_of(call(work, "list"))) == 1
    with pytest.raises(WorkRefused) as cursor:
        page(cursor=first["cursor"], client_scope="b" * 64)
    assert cursor.value.reason == Reason.CURSOR_INVALID


def test_copy_spec_matches_each_folder_and_personal_scope(work):
    """MUTATION: reuse the mission template for owned tasks."""
    queues = call(work, "copy_spec", board_kind="queues")
    assert (queues["template_id"], queues["source"], queues["title"]) == ("mission-board", "work-rows", "My board")
    assert queues["columns"][1]["label"] == "In progress"
    assert queues["defaults"]["filter_ids"] == ["ready"]
    assert queues["brains"][0]["board"]["owner"] == work.scope["owner"]
    personal = next(o["owner"] for o in work.caps["owners"] if o["kind"] == "personal")
    with pytest.raises(WorkRefused) as missing:
        call(work, "copy_spec", board_kind="owned", owner=personal)
    assert missing.value.reason == Reason.COPY_SOURCE_UNAVAILABLE
    call(work, "create_brain", owner=personal, request_id="setup-personal", kind="personal")
    owned = call(work, "copy_spec", board_kind="owned", owner=personal)
    assert (owned["template_id"], owned["source"], owned["title"]) == ("work-board", "owned-work", "My Tasks board")
    assert owned["workspace_id"] is None and owned["columns"][1]["label"] == "Active"
    with pytest.raises(WorkRefused) as refused:
        call(work, "copy_spec", board_kind="queues", owner=personal)
    assert refused.value.reason == Reason.COPY_NOT_ALLOWED


def test_real_session_directory_only_routes_the_signed_in_accounts_chat(placed_agent):
    """MUTATION: drop the client scope from nested validation to admit another account's source."""
    from agent_runtime.serve_methods import RpcContext, handle_request, DEFERRED

    from agent_runtime.install_roots import roots
    from agent_runtime.install_roots import ensure_install_identity

    ensure_install_identity(roots.store_root())
    ours = create(placed_agent, "ours")
    foreign = create(placed_agent, "theirs", "b" * 64)
    jobs = []

    def rpc(method, **params):
        context = RpcContext(caller=STDIO_OWNER, spawn_reply=lambda job: jobs.append(job) or True)
        request = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        assert handle_request(request, context) is DEFERRED
        return jobs.pop()()

    caps = rpc("runtime.work.capabilities")["result"]
    scope = dict(install_id=caps["install_id"], client_scope="a" * 64,
                 owner=next(o["owner"] for o in caps["owners"] if o["workspace_id"] == WORKSPACE))
    rpc("runtime.work.create_brain", **scope, request_id="provision")
    source = dict(kind="operator", session_id=ours, workspace_id=WORKSPACE, persona_id=PERSONA,
                  persona_instance_id=placed_agent["persona_instance_id"])
    chat_views.validate_operator_conversation({**source, **scope})
    method = "runtime.operator.conversation.targets"
    refused = rpc(method, **scope, conversation=dict(source, session_id=foreign))
    assert refused["error"]["data"]["reason"] == "work_owner_changed"
    reply = rpc(method, **scope, conversation=source)
    assert "result" in reply, reply.get("error")
    result = reply["result"]
    chosen, = [t for t in result["targets"] if t["kind"] == "this_chat"]
    assert foreign not in str(result)
    started = rpc("runtime.work.start", **scope, conversation=source, request_id="send",
                  target_id=chosen["target_id"], title="Check the release")
    assert started["result"]["task"]["assignee"] == "persona:" + placed_agent["persona_instance_id"]
