"""A branch of a chat a person limited is limited from its first turn, whoever made it: Eternia's "Branch from here", and
upstream's own branch, which Eternia stamps. Read where the turn reads its tools and how it asks."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent_runtime.chat_settings import SessionControlStore, turn_approval_policy
from agent_runtime.chat_tools import ChatToolPermissionStore, resolve_chat_lane_bundle
from agent_runtime.chat_turn import ProfileRunnerError
from agent_runtime.turn_run.authority_policy import _claimed
from agent_runtime.upstream_doors import transcript_rows
from persistence.conversation.messages import NewMessage
from persistence.conversation.sessions import NewSession
from tests.agent_runtime.chat_seed import chat_store
from tests.agent_runtime.placed_agent import OWNER, PERSONA, chat_head, placed_agent, qa_persona  # noqa: F401  (fixtures)
from tests.agent_runtime.test_operator_session_inspection import inspect, target

WRITES = "terminal"
_found = importlib.util.spec_from_file_location(
    "_eternia_harness_stamps", Path(__file__).resolve().parents[2] / "plugins" / "eternia-harness" / "__init__.py")
PLUGIN = importlib.util.module_from_spec(_found)
_found.loader.exec_module(PLUGIN)


@pytest.fixture
def db():
    with chat_store() as store:
        yield store


@pytest.fixture
def chat(placed_agent, db, monkeypatch):  # noqa: F811
    # The stamp runs in the agent's own profile, which this agent has none of.
    monkeypatch.setattr("agent_runtime.plugin_doors.harness.profile_agent", lambda _home, seat: (PERSONA, seat), raising=False)
    monkeypatch.setattr("agent_runtime.agents.profile_agent", lambda _home, seat: (PERSONA, seat), raising=False)
    chat = {**target(placed_agent["persona_instance_id"]), "client_scope": OWNER}
    for role, text in (("user", "the lighthouse"), ("assistant", "done")):
        db.messages.append(chat["session_id"], NewMessage(role=role, content=text))
    return chat


def first_turn(persona, branch):
    """``(whether it may use the terminal, how it asks)`` as the branch's next turn is resolved."""
    bundle = resolve_chat_lane_bundle(persona, session_id=branch)
    return WRITES not in bundle.blocked_tool_names, turn_approval_policy(branch).mode


def eternias(db, chat):
    ask = {**chat, "action": "branch", "row_id": transcript_rows(db, chat["session_id"])[0]["id"]}
    plan = inspect("history.preview", ask)["result"]
    reply = inspect("history.apply", {**ask, "preview_token": plan["preview_token"], "operation_id": "branch-of-a-limited-chat"})
    return reply["result"]["result_session_id"] if "result" in reply else reply["error"]["data"]["reason"]


def made_by_upstream(db, origin, **row):
    """The row ``/branch`` and ``session.mutate`` write: they name the origin's last row and nothing of whose it is."""
    branch = f"local-{len(origin)}-{origin[-6:]}"
    db.sessions.create(NewSession(session_id=branch, **{"source": "gui", **row}, model_config={"_branched_from": origin}))
    db.messages.append(branch, NewMessage(role="user", content="the lighthouse"))
    return branch


def stamp(chat, branch):
    return PLUGIN.stamp_chat_owner_rpc(
        {"persona_instance_id": chat["persona_instance_id"], "client_scope": OWNER}, session_id=branch)


def upstreams(db, chat):
    db.sessions.end(chat["session_id"], "compression")
    db.sessions.create(NewSession(session_id="later-part", source="gui", parent_session_id=chat["session_id"],
                                  model_config=db.sessions.get(chat["session_id"]).model_config))
    middle = made_by_upstream(db, "later-part")  # nobody opened it: its own branch is held as the first chat
    branch = made_by_upstream(db, middle)
    stamp(chat, branch)
    return branch


def begins(db, branch, source=None):
    """What a turn does with its chat before anything else: the chat, or the code it is refused with."""
    seen = {}
    try:
        return _claimed(seen, SimpleNamespace(session_id=branch, source=source), db)
    except ProfileRunnerError:
        return seen["notice"]["code"]


def unstamped(db, chat):
    branch = made_by_upstream(db, made_by_upstream(db, chat["session_id"]))  # a branch of a branch, neither opened
    assert begins(db, branch).instance_id == chat["persona_instance_id"]
    return branch


@pytest.mark.parametrize("branched", [eternias, upstreams, unstamped])
def test_a_branch_is_limited_as_its_chat_is(placed_agent, qa_persona, chat, db, branched):  # noqa: F811
    store, here = ChatToolPermissionStore(), {"persona_id": PERSONA, "session_id": chat["session_id"]}
    SessionControlStore().update(here["session_id"], "approval_mode", "off")
    store.set(**here, mode="read_only", reason="test")
    store.set(**here, mode="unbounded", reason="the next reply", turns_remaining=1)  # the lift is this chat's alone
    branch = branched(db, chat)
    assert first_turn(qa_persona, branch) == (False, "off")
    assert store.get(**here).mode == "unbounded", "the chat itself was changed"


@pytest.mark.parametrize("branched", [eternias, upstreams, unstamped])
def test_a_branch_of_a_chat_nobody_limited_has_no_limit(placed_agent, qa_persona, chat, db, branched):  # noqa: F811
    branch = branched(db, chat)
    assert first_turn(qa_persona, branch)[0]
    assert ChatToolPermissionStore().get(persona_id=PERSONA, session_id=branch) is None


def test_a_branch_of_upstreams_is_limited_once(qa_persona, chat, db):  # noqa: F811
    store, origin = ChatToolPermissionStore(), chat["session_id"]
    store.set(persona_id=PERSONA, session_id=origin, mode="read_only", reason="test")
    branch = made_by_upstream(db, origin)
    store.set(persona_id=PERSONA, session_id=branch, mode="unbounded", reason="the person's own")
    stamp(chat, branch)
    assert first_turn(qa_persona, branch)[0]  # what the person chose for it stays
    store.set(persona_id=PERSONA, session_id=origin, mode="bounded", reason="later")
    before = store.path.read_bytes()
    stamp(chat, branch)
    assert store.path.read_bytes() == before


@pytest.mark.parametrize("damaged", ["levels", "approvals"])
def test_a_branch_whose_chats_limits_do_not_read_is_limited(qa_persona, chat, db, damaged):  # noqa: F811
    controls = SessionControlStore()
    controls.update(chat["session_id"], "approval_mode", "off")
    path = controls._path(chat["session_id"]) if damaged == "approvals" else ChatToolPermissionStore().path
    path.write_text("{", encoding="utf-8")
    branch = made_by_upstream(db, chat["session_id"])
    stamp(chat, branch)
    assert not first_turn(qa_persona, branch)[0]
    assert path.read_text(encoding="utf-8") == "{"


def own(db, chat):
    return db.sessions.get(chat).model_config


def test_no_turn_of_a_branch_runs_before_its_limits_stand(qa_persona, chat, db, monkeypatch):  # noqa: F811
    store = ChatToolPermissionStore()
    store.set(persona_id=PERSONA, session_id=chat["session_id"], mode="read_only", reason="test")
    branch, whole = made_by_upstream(db, chat["session_id"]), store.path.read_bytes()
    store.path.write_text("{", encoding="utf-8")
    assert begins(db, branch) == "permissions_unreadable" and not first_turn(qa_persona, branch)[0]
    store.path.write_bytes(whole)
    with monkeypatch.context() as gone:
        gone.setattr("agent_runtime.agents.profile_agent", lambda *_about: None)
        assert begins(db, branch) == "retired_persona_instance"
    assert "persona_instance_id" not in own(db, branch)
    begins(db, branch)
    assert own(db, branch)["client_scope"] == OWNER and not first_turn(qa_persona, branch)[0]
    # Once: what the person chooses after it stays, and the next turn writes nothing.
    store.set(persona_id=PERSONA, session_id=branch, mode="unbounded", reason="the person's own")
    monkeypatch.setattr("agent_runtime.chat_binding.stamp_chat_owner", lambda *_a, **_k: pytest.fail("stamped again"))
    for ordinary in (branch, chat["session_id"]):
        begins(db, ordinary)
    assert first_turn(qa_persona, branch)[0]


def test_a_branch_stamped_while_the_limits_do_not_read_gets_them_after(qa_persona, chat, db):  # noqa: F811
    store = ChatToolPermissionStore()
    store.set(persona_id=PERSONA, session_id=chat["session_id"], mode="read_only", reason="test")
    branch, whole = made_by_upstream(db, chat["session_id"]), store.path.read_bytes()
    store.path.write_text("{", encoding="utf-8")
    stamp(chat, branch)
    store.path.write_bytes(whole)
    begins(db, branch)
    assert not first_turn(qa_persona, branch)[0]


def test_a_branch_is_stamped_as_what_it_is(chat, db, monkeypatch):
    db.sessions.patch_model_config(chat["session_id"], {"client_scope": None, "peer_install_id": "their-install"})
    branch = made_by_upstream(db, chat["session_id"])
    begins(db, branch)
    assert (own(db, branch)["peer_install_id"], own(db, branch).get("client_scope")) == ("their-install", None)
    # In an app: that app's, by who wrote there, also when its next turn is sent from elsewhere.
    monkeypatch.setattr("agent_runtime.chat_binding.whose_outside", lambda _home, source: None if source is None else {
        "persona_instance_id": "another", "client_scope": "b" * 64, "title": "Telegram",
        "channel_source": source.platform.value, "channel_sender": source.user_id, "channel_key": str(source.chat_id)})
    guests = made_by_upstream(db, branch, source="telegram", user_id="ana", chat_id="7")
    begins(db, guests)
    held = own(db, guests)
    assert (held["channel_source"], held["channel_sender"], held["channel_key"]) == ("telegram", "ana", "7")
    assert (held["persona_instance_id"], held["peer_install_id"]) == (chat["persona_instance_id"], "their-install")


def test_a_branch_whose_chats_approvals_do_not_read_keeps_its_level(qa_persona, chat, db):  # noqa: F811
    """Talk only and Look only are not one inside the other: such a branch reads no file, and keeps no note."""
    controls = SessionControlStore()
    controls.update(chat["session_id"], "approval_mode", "off")
    ChatToolPermissionStore().set(persona_id=PERSONA, session_id=chat["session_id"], mode="talk_only", reason="test")
    controls._path(chat["session_id"]).write_text("{", encoding="utf-8")
    branch = made_by_upstream(db, chat["session_id"])
    stamp(chat, branch)
    blocked = resolve_chat_lane_bundle(qa_persona, session_id=branch).blocked_tool_names
    assert {"read_file", "memory", WRITES} <= set(blocked) and "session_search" not in blocked
