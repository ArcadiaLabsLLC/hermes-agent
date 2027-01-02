"""A chat that may read no chat but its own asks inside itself: no other chat's words, no shared store, and no reading
through everybody else's first. A chat whose store does not open is such a chat."""

from __future__ import annotations

import json
from types import SimpleNamespace

from agent_runtime.shared_chats import recall_session_search
from persistence.conversation.messages import NewMessage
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


def test_a_store_that_does_not_open_narrows_a_reader(chats):  # noqa: F811
    from agent_runtime.chat_history import chat_in_lane
    from hermes_cli.profiles import get_profile_dir

    agent, store, chat = chats
    untagged, mine = chat("3", None, "lighthouse"), chat("1", MINE, "hello")
    asker, default = f"persona_chat_{agent}_elsewhere", f"persona_chat_{agent}_default"

    def reads():
        page = _tool("session_search", {"query": "lighthouse"}, asker, db=store, persistence=store)
        return {row["session_id"] for row in page["results"]}

    def opens():
        return chat_in_lane(default, handle=agent, default_session=default, asker=mine, peer=False)

    assert reads() == {untagged} and opens()  # a chat no store holds yet is its operator's, or not used yet
    home = get_profile_dir("broken")
    home.mkdir(parents=True)
    (home / "state.db").write_bytes(b"no database" * 1000)
    # Either chat may be in there, and another's: a paired install's, another account's.
    assert reads() == set() and not opens()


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
