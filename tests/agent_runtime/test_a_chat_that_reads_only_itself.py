"""A chat that may read no chat but its own asks inside itself: no other chat's words, no shared store, and no reading
through everybody else's first. A chat whose store does not open is such a chat."""

from __future__ import annotations

import json
import sqlite3
from types import SimpleNamespace

from agent_runtime.shared_chats import recall_session_search
from persistence.conversation.messages import NewMessage
from tests.agent_runtime.asking_agent import asker, recorded_owner, teammates  # noqa: F401  (fixtures)
from tests.agent_runtime.test_agent_recall_by_account import MINE, OTHER, _tool, chats  # noqa: F401  (fixture)
from tests.agent_runtime.test_workspace_chat_recall import _recall, _search, world  # noqa: F401  (fixture)
from tests.fixtures.storage_seed import seed_session


class _Asked:
    """*part* of a store, noting what each search was narrowed to and every browse of the whole store."""

    def __init__(self, part, asked):
        self._part, self._asked = part, asked

    def __getattr__(self, name):
        def call(*args, **kwargs):
            if name == "search_messages":
                self._asked.append(kwargs.get("session_ids") or [kwargs.get("compacted_in_session")])
            elif name == "list_recent_sessions":
                self._asked.append([None])
            return getattr(self._part, name)(*args, **kwargs)
        return call


def test_a_chat_that_reads_only_itself_asks_inside_itself(chats):  # noqa: F811
    _agent, store, chat = chats
    others = {chat(f"b{n}", OTHER if n % 2 else None, "harbour zanzibar") for n in range(4)}
    earlier = chat("1", None, "harbour pelican", peer_install_id="far")
    store.sessions.end(earlier, "compression")
    now = seed_session(store, "persona_chat_later", "agent_runtime_persona_chat", parent_session_id=earlier,
                       model_config={"_compressed_from": earlier})
    store.messages.append(now, NewMessage(role="user", content="and the harbour again"))
    asked = []
    watched = SimpleNamespace(sessions=_Asked(store.sessions, asked), search=_Asked(store.search, asked),
                              messages=store.messages, lineage=store.lineage)

    def found(asker, **args):
        page = json.loads(recall_session_search(limit=10, current_session_id=asker, persistence=watched, **args))
        assert page["success"], page
        return {row["session_id"] for row in page["results"]}

    # What it said before it was compressed is still found, by a word every chat holds too.
    assert found(now, query="harbour") == found(now, query="pelican") == {earlier}
    assert found(now, query="harbour", session_id=now) == {earlier}
    assert found(now, query="zanzibar") == found(now, query="zanzibar", role_filter="tool,user") == set()
    assert found(now) == set() and found(now, profile="default", query="zanzibar") == set()
    assert asked and all(set(ids) <= {earlier, now} for ids in asked), asked

    # This computer's operator finds all it found, this chat included.
    operator = chat("9", None, "hello")
    assert found(operator, query="zanzibar") == others
    assert found(operator, query="pelican") == {earlier}
    assert others | {now} <= found(operator)


def test_a_branch_compressed_twice_finds_its_middle_part(chats):  # noqa: F811
    _agent, store, chat = chats
    before = chat("1", None, "harbour", peer_install_id="far")
    parts = [f"persona_chat_part_{n}" for n in range(3)]
    for part, parent, link, word in zip(parts, (before, *parts), ("_branched_from", "_compressed_from", "_compressed_from"),
                                        ("walnut", "pelican", "heron")):
        seed_session(store, part, "agent_runtime_persona_chat", parent_session_id=parent, model_config={link: parent})
        store.messages.append(part, NewMessage(role="user", content=f"the {word} plan"))
        if part != parts[-1]:
            store.sessions.end(part, "compression")

    def found(word, **args):
        page = json.loads(recall_session_search(query=word, current_session_id=parts[-1], persistence=store, **args))
        return {row["session_id"] for row in page["results"]}

    for word, part in zip(("walnut", "pelican"), parts):
        assert found(word) == found(word, session_id=parts[-1]) == {part}, word
    assert found("harbour") == set()  # the chat it branched from is another


def _breaks(profile):
    """A store of *profile* that is there and does not open."""
    from hermes_cli.profiles import get_profile_dir

    home = get_profile_dir(profile)
    home.mkdir(parents=True, exist_ok=True)
    (home / "state.db").write_bytes(b"no database" * 1000)


def test_a_store_that_does_not_open_narrows_a_reader(chats):  # noqa: F811
    from agent_runtime.agents import PersonaInstanceStore

    agent, store, chat = chats
    untagged, mine = chat("3", None, "lighthouse"), chat("1", MINE, "hello")
    unsaved, default = f"persona_chat_{agent}_elsewhere", f"persona_chat_{agent}_default"
    instance = PersonaInstanceStore().get(agent)
    instance.default_chat_session_id = default
    PersonaInstanceStore().write(instance)

    def reads():
        page = _tool("session_search", {"query": "lighthouse"}, unsaved, db=store, persistence=store)
        return {row["session_id"] for row in page["results"]}

    assert reads() == {untagged}  # a chat no store holds yet is its operator's
    _breaks("broken")
    assert reads() == set()  # it may be in there, and a paired install's
    # The teammate's chat may be in there too, or the asking one: told as not read, never as empty or somebody else's.
    for who, args in ((mine, {}), (mine, {"session_id": default}), (unsaved, {"session_id": untagged})):
        told = _tool("agent_chat_open", {"persona_id": agent, **args}, who)
        assert (told["ok"], told["error_kind"]) == (False, "session_db_unavailable"), told
        assert "NOT an empty thread" in told["error"] and "has_thread" not in told


def test_a_teammates_chat_that_does_not_open_is_said_so(asker, teammates):  # noqa: F811
    """A request goes into no chat that could not be checked, and opens no second thread beside it."""
    from agent_runtime.agents import PersonaInstanceStore

    target = PersonaInstanceStore().get("personainst_dev_agent_2")
    target.default_chat_session_id = thread = f"persona_chat_{target.id}_bbbbbbbbbbbb"
    PersonaInstanceStore().write(target)
    _breaks("broken")
    for args in ({"new_session": False}, {"session_id": thread}):
        told = asker.send(target.id, **args)
        assert told["ok"] is False and "could not be read just now" in told["error"], told
    assert asker.sent_nothing()


def test_the_operator_finds_a_chat_that_does_not_say_whose_it_is(chats):  # noqa: F811
    from agent_runtime.chat_history import recall_reader

    _agent, store, chat = chats
    operator, mine, peer = chat("1", None, "hello"), chat("2", MINE, "hello"), chat("3", None, "hi", peer_install_id="far")
    unreadable, adopted = chat("4", None, "harbour"), chat("5", OTHER, "harbour")
    store.sessions.end(adopted, "adopted_by_profile")
    with sqlite3.connect(store.scope.profile_dir / "state.db", timeout=20) as db:
        db.execute("UPDATE sessions SET model_config='{not json' WHERE id=?", (unreadable,))
    asked = {unreadable, adopted, "not_saved_yet"}

    def finds(asker):
        page = json.loads(recall_session_search(query="harbour", current_session_id=asker, persistence=store))
        return {row["session_id"] for row in page["results"]}, recall_reader(asker).readable(asked)

    assert finds(operator) == ({unreadable, adopted}, asked)
    for other in (mine, peer):
        assert finds(other) == (set(), frozenset()), other


def test_a_chat_that_reads_only_itself_never_asks_a_shared_store(world):  # noqa: F811
    from persistence_assembly import open_persistence, profile_scope

    _recall(True)
    link = f"@workspace:{world.workspace_id}/chat_s"
    assert "deploy runbook" in json.dumps(_search(world, query="pineapple")) and _search(world, session_id=link)["success"]
    with open_persistence(profile_scope()) as own:
        own.sessions.patch_model_config("cur", {"peer_install_id": "far"})
    found = _search(world, query="pineapple")
    assert found["results"] == [] and "shared_stores_searched" not in found
    assert _search(world, session_id=link)["success"] is False
