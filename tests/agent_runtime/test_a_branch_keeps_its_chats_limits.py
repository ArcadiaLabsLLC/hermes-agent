"""A branch of a chat a person limited is limited from its first turn, on the session owner (real turns)."""

from __future__ import annotations

import pytest

from agent_runtime.chat_settings import SessionControlStore
from agent_runtime.chat_tools import ChatToolPermissionStore
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.test_authority_branch_from_here import _branch
from tests.agent_runtime.test_authority_chat_verbs import CONVERSATION, MINE, _call, chat  # noqa: F401
from tests.agent_runtime.test_authority_turn_requester import _owner

pytestmark = pytest.mark.timeout(180)  # on a busy box: a real gateway start and its turns
WRITES = "terminal"


def test_a_branch_is_limited_as_its_chat_is(persona_turns, chat):  # noqa: F811
    authority, model, _persona = persona_turns
    authority.identity = _owner()
    first, store = chat["session_id"], ChatToolPermissionStore()
    here = {"persona_id": chat["persona_id"], "session_id": first}
    assert authority.turn("the lighthouse", session_id=first).outcome == "completed"
    assert WRITES in model.tools(-1)
    free = _branch(authority, chat, first, "the lighthouse", "after_reply")
    assert store.get(**{**here, "session_id": free}) is None  # nobody limited it: still no record

    SessionControlStore().update(first, "approval_mode", "manual")
    store.set(**here, mode="read_only", reason="test")
    store.set(**here, mode="unbounded", reason="the next reply", turns_remaining=1)  # the lift is this chat's alone
    branch = _branch(authority, chat, first, "the lighthouse", "after_reply")
    assert authority.turn("and now", session_id=branch).outcome == "completed"
    assert WRITES not in model.tools(-1)
    level = _call(CONVERSATION + "level", **{**chat, "session_id": branch, "client_scope": MINE})["result"]
    assert (level["level"], level["lifted_replies"]) == ("look", 0)
    assert SessionControlStore().read(branch)["approval_mode"] == "manual"
    assert store.get(**here).mode == "unbounded", "the chat itself was changed"

    store.path.write_text("{", encoding="utf-8")
    target = {**chat, "client_scope": MINE, "action": "branch", "boundary": "after_reply"}
    target["client_message_id"] = next(row["message_id"] for row in authority.run(_rows(authority, first))
                                       if row["content"] == "the lighthouse")
    plan = _call(CONVERSATION + "history.preview", **target)["result"]
    refused = _call(CONVERSATION + "history.apply", **target, preview_token=plan["preview_token"],
                    operation_id="a-branch-of-a-damaged-file")
    assert refused["error"]["data"]["reason"] == "permissions_unreadable"


async def _rows(authority, session_id):
    rpc, _viewer = await authority.client()
    return (await rpc("session.resume", session_id=session_id))["messages"]
