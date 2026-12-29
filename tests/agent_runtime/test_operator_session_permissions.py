"""Permission inspection belongs to the exact native chat, without consuming grants."""

from agent_runtime.upstream_doors import session_record_row
from contextlib import closing

from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.chats import persona_chat_root_lease
from agent_runtime.chat_tools.tool_permissions import ChatToolPermissionStore
from tests.agent_runtime.test_operator_session_inspection import target, inspect
from agent_runtime.vocabulary import UNKNOWN_CALLER
from tests.agent_runtime.chat_seed import chat_store
from tests.agent_runtime.test_instance_history import create
from tests.agent_runtime.placed_agent import PERSONA, qa_persona, placed_agent, chat_head, OTHER, OWNER  # noqa: F401  (fixtures)


def test_permissions_read_exact_chat_and_preserve_grant_and_default(placed_agent):
    first = target(placed_agent["persona_instance_id"])
    other = {**first, "session_id": create(placed_agent, "second")}
    store = ChatToolPermissionStore()
    store.set(persona_id=PERSONA, session_id=first["session_id"], mode="read_only", reason="first")
    store.set(persona_id=PERSONA, session_id=other["session_id"], mode="unbounded", reason="second", turns_remaining=1)
    before = store.path.read_bytes()
    instance = PersonaInstanceStore().get(first["persona_instance_id"])
    with closing(chat_store()) as db:
        session_before = session_record_row(db, other["session_id"])
    for params, mode, terminal in ((first, "read_only", False), (other, "unbounded", True)):
        reply = inspect("permissions", params)
        assert "result" in reply, reply
        result = reply["result"]
        assert all(result[key] == value for key, value in params.items())
        facts = result["permission_state"]
        assert facts["session_id"] == params["session_id"]
        assert facts["persona_id"] == PERSONA
        assert facts["mode"] == mode and facts["can_run_terminal"] is terminal
    assert inspect("permissions", other)["result"]["permission_state"]["turns_remaining"] == 1
    for extra, reason in (({"client_scope": OTHER}, "conversation_owner_changed"),
                          ({"install_id": "other-install"}, "installation_changed")):
        assert inspect("permissions", {**other, **extra})["error"]["data"]["reason"] == reason
    assert "error" in inspect("permissions", other, UNKNOWN_CALLER)
    assert store.path.read_bytes() == before
    assert PersonaInstanceStore().get(first["persona_instance_id"]) == instance
    with closing(chat_store()) as db:
        assert session_record_row(db, other["session_id"]) == session_before


def test_one_call_sets_the_level_and_every_screen_reads_the_same(placed_agent):
    """Killing mutation: leave the approvals out of ``chat_level._save_level`` and ``never`` still asks."""
    from agent_runtime.agent_views import persona_instance_detail_for_id
    from tests.agent_runtime.test_chat_list_moves_push import _Watcher, release_all

    chat = target(placed_agent["persona_instance_id"])
    first = inspect("level", chat)["result"]
    detail = persona_instance_detail_for_id(chat["persona_instance_id"])["persona_instance"]
    assert detail["default_level"] == first["default_level"]
    assert first["is_default"] and first["level"] == first["default_level"] and first["locked_by"] is None
    screens = [_Watcher("one", OWNER), _Watcher("two", OWNER)]
    levels = ("look", "every", "unsure", "never")
    try:
        for count, level in enumerate((*levels, None), 1):
            told = inspect("level.set", {**chat, "level": level})["result"]
            assert (told["level"], told["is_default"]) == (level or first["default_level"], level is None)
            for screen in screens:
                assert screen.wait_for(count)[-1] == (chat["session_id"], "permission_changed")
        assert (first["levels"], inspect("level", chat)["result"]) == (list(levels), told)
    finally:
        release_all("one")
        release_all("two")
    # A pair no level names, set by the two older calls, is told as that.
    ChatToolPermissionStore().set(persona_id=PERSONA, session_id=chat["session_id"], mode="bounded", reason="test")
    assert inspect("level", chat)["result"]["level"] == "custom"
    for wrong in ({"level": "custom"}, {"level": "all"}, {"allow_next_reply": 1}, {}):
        assert inspect("level.set", {**chat, **wrong})["error"]["data"]["reason"] == "invalid_level"
    assert "error" in inspect("level.set", {**chat, "level": "never"}, UNKNOWN_CALLER)
    assert inspect("level", chat)["result"]["level"] == "custom"


def test_a_level_is_saved_whole_or_not_at_all(placed_agent, monkeypatch):
    chat = target(placed_agent["persona_instance_id"])
    inspect("level.set", {**chat, "level": "every"})
    before = inspect("level", chat)["result"]
    with monkeypatch.context() as broken:
        broken.setattr(ChatToolPermissionStore, "set", lambda *_args, **_kw: (_ for _ in ()).throw(OSError("disk full")))
        assert "error" in inspect("level.set", {**chat, "level": "never"})
    assert inspect("level", chat)["result"] == before
    with persona_chat_root_lease(chat["session_id"], observer_kind="test"):  # it is replying
        assert inspect("level.set", {**chat, "level": "never"})["error"]["data"]["reason"] == "conversation_busy"
        assert inspect("level.set", {**chat, "allow_next_reply": True})["result"]["lifted_replies"] == 1
        looks = inspect("level.set", {**chat, "level": "look"})["result"]
    assert (looks["level"], looks["lifted_replies"]) == ("look", 0)
    monkeypatch.setattr("hermes_cli.config.is_managed", lambda: True)
    managed = inspect("level", chat)["result"]
    assert (managed["writable"], managed["locked_by"], managed["levels"]) == (False, "managed", [])
    assert inspect("level.set", {**chat, "level": "never"})["error"]["data"]["reason"] == "setting_managed"
