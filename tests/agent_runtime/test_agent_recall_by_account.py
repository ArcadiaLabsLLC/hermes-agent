"""An agent's own tools read the chats of the account its turn works for, and no other account's: ``session_search``,
``agent_chat_open``, ``agent_chat_threads`` and ``harness_query`` (``chats.sessions.agent_recall``)."""

from __future__ import annotations

import asyncio
import dataclasses
import json
import sqlite3
import uuid

import pytest

from persistence.conversation.messages import NewMessage
from persistence.conversation.sessions import RecentBrowseQuery
from tests.agent_runtime.test_authority_chat_verbs import MINE, OTHER
from tests.agent_runtime.test_authority_turn_policy import persona_turns  # noqa: F401 - the real-authority fixture
from tests.fixtures.storage_seed import seed_session

SECRET = "zanzibar"


def _tool(name, args, chat, **stores):
    """The registered tool as a turn of *chat* calls it."""
    import tools.agent_chat_tool  # noqa: F401 - registers
    import tools.session_search_tool  # noqa: F401 - registers
    from tools.registry import registry

    return json.loads(registry.get_entry(name).handler(args, session_id=chat, current_session_id=chat, **stores))


@pytest.fixture
def chats(tmp_path, monkeypatch):
    """``(agent, store, chat)``: ``chat(name, account, text)`` saves one of the agent's chats in the chat head."""
    from agent_runtime.agents import AgentStore
    from agent_runtime.vocabulary import AgentPersona
    from persistence_assembly import open_persistence, profile_scope
    from tests.agent_runtime.persona_instance_mint import mint_instance

    home = tmp_path / "install"
    home.mkdir()
    for key, value in {"HERMES_HOME": home, "HERMES_HEAD_HOME": home, "HERMES_AGENT_RUNTIME_ROOT": tmp_path / "s"}.items():
        monkeypatch.setenv(key, str(value))
    AgentStore().save(AgentPersona(id="neko", display_name="Neko", role="agent", hermes_profile="neko"))
    agent = mint_instance("neko").id
    with open_persistence(profile_scope(home=home)) as store:
        def chat(name, account, text, **facts):
            sid = f"persona_chat_{agent}_{name:0>12}"
            seed_session(store, sid, "agent_runtime_persona_chat", title=f"{text} {name}", model_config={
                **({"client_scope": account} if account else {}), "persona_id": "neko", "persona_instance_id": agent,
                "mission_chat_root_id": sid, **facts})
            store.messages.append(sid, NewMessage(role="user", content=text))
            store.messages.append(sid, NewMessage(role="assistant", content="noted"))
            return sid

        yield agent, store, chat


def _asks(agent, store, asker, sid, word):
    """Every way in, asked by a turn of *asker* for chat *sid*, whose text holds *word*."""
    lane = {"persona_id": agent, "session_id": sid}
    search = {"db": store, "persistence": store}
    return {
        "open": _tool("agent_chat_open", lane, asker), "open search": _tool("agent_chat_open", {**lane, "query": word}, asker),
        "search": _tool("session_search", {"query": word}, asker, **search),
        "search in": _tool("session_search", {"query": word, "session_id": sid}, asker, **search),
        "search another profile": _tool("session_search", {"query": word, "profile": "default"}, asker, **search),
        "read": _tool("session_search", {"session_id": sid}, asker, **search),
        "scroll": _tool("session_search", {"session_id": sid, "around_message_id":
                                           store.messages.read_transcript(sid)[0].id}, asker, **search),
        "browse": _tool("session_search", {}, asker, **search),
        "sessions": _tool("harness_query", {"question": "sessions", "instance": agent}, asker),
        "roster": _tool("harness_query", {"question": "roster"}, asker),
        "instance": _tool("harness_query", {"question": "instance", "instance": agent}, asker),
    }


def test_an_agent_reads_its_accounts_chats_alone(chats):
    from agent_runtime.agents import PersonaInstanceStore

    agent, store, chat = chats
    mine, theirs, untagged = chat("1", MINE, "hello"), chat("2", OTHER, SECRET), chat("3", None, "lighthouse")
    chat("4", MINE, "lighthouse")
    instance = PersonaInstanceStore().get(agent)
    instance.default_chat_session_id = theirs
    PersonaInstanceStore().write(instance)
    # MUTATION: see ``agent_recall`` and its callers; each way in reddens alone.
    for way, answer in _asks(agent, store, mine, theirs, SECRET).items():
        said = {key: value for key, value in answer.items() if key not in ("query", "error")}
        assert SECRET not in str(said) and theirs not in str(said), way
    assert _tool("agent_chat_threads", {}, mine)["threads"][0]["session_id"] is None
    assert _tool("agent_chat_open", {"persona_id": agent}, mine)["has_thread"] is False
    assert _tool("session_search", {"query": f"{SECRET} 2"}, mine, db=store, persistence=store)["results"] == []  # its title
    # A chat that may not be read is answered as one that does not exist.
    gone = _tool("session_search", {"session_id": "gone"}, mine, db=store, persistence=store)["error"]
    assert _tool("session_search", {"session_id": theirs}, mine, db=store, persistence=store)["error"] \
        == gone.replace("gone", theirs)

    # Its own account's chats and the ones no account owns are all still found.
    assert _tool("harness_query", {"question": "instance", "instance": agent}, mine)["next_models"]["new_dispatch"]
    for way, answer in _asks(agent, store, mine, untagged, "lighthouse").items():
        if way in ("roster", "instance"):  # they name the agent's default chat alone
            continue
        assert answer.get("ok", answer.get("success")) and "lighthouse" in str(answer), (way, answer)
    assert len(_tool("session_search", {"query": "lighthouse"}, mine, db=store, persistence=store)["results"]) == 2
    # This computer's operator, in a chat with no account, reads every chat.
    for way, answer in _asks(agent, store, untagged, theirs, SECRET).items():
        assert theirs in str(answer), way


def test_an_untagged_chat_somebody_else_drives_and_a_paired_installs_chat_read_no_accounts_chat(chats):
    from agent_runtime.chat_turn import turn_authority_scope
    from agent_runtime.vocabulary import UNKNOWN_CALLER

    agent, store, chat = chats
    theirs, untagged = chat("2", OTHER, SECRET), chat("3", None, "lighthouse")
    peer = chat("5", None, "hi", peer_install_id="far")

    def found(asker, word):
        return len(_tool("session_search", {"query": word}, asker, db=store, persistence=store)["results"])

    with turn_authority_scope(UNKNOWN_CALLER, ""):
        assert (found(chat("6", None, "a"), SECRET), found(chat("7", None, "b"), "lighthouse")) == (0, 1)
    assert (found(peer, SECRET), found(peer, "lighthouse")) == (0, 0)
    assert _tool("agent_chat_open", {"persona_id": agent, "session_id": theirs}, peer)["error_kind"] == "foreign_session"
    assert found(untagged, SECRET) == 1


def test_a_run_beside_a_chat_is_nobodys(chats):
    """``/bg``'s row names no chat it came from: it reads itself alone, and no account's agent reads it. So does a helper
    it starts. The person's own terminal's is theirs."""

    agent, store, chat = chats
    mine, theirs, untagged = chat("1", MINE, "hello"), chat("2", OTHER, SECRET), chat("3", None, "lighthouse")

    def run(sid, source, text, **facts):
        seed_session(store, sid, source, title=sid, **facts)
        store.messages.append(sid, NewMessage(role="user", content=text))
        return sid

    beside = run("bg_1a2b3c", "desktop", "pelican")
    helper = run("20261222_helper", "subagent", "pelican", parent_session_id=beside, model_config={"_delegate_from": beside})
    messaged = run("bg_120001_7a8b9c", "telegram", "pelican", chat_id="4711")
    terminals = run("bg_120000_4d5e6f", "cli", "heron")

    def found(asker, word):
        return {row["session_id"] for row in _tool(
            "session_search", {"query": word}, asker, db=store, persistence=store)["results"]}

    for asker in (beside, helper, messaged, "bg_unsaved"):
        assert not found(asker, SECRET) and not found(asker, "lighthouse"), asker
        for sid in (theirs, untagged):
            assert not _tool("session_search", {"session_id": sid}, asker, db=store, persistence=store)["success"], asker
    assert found(mine, "pelican") == set()
    for sid in (beside, helper, messaged):
        assert not _tool("session_search", {"session_id": sid}, mine, db=store, persistence=store)["success"], sid
    assert _tool("session_search", {"session_id": beside}, beside, db=store, persistence=store)["success"]
    assert found(untagged, "pelican") == {beside, messaged}
    assert found(terminals, SECRET) == {theirs} and found(mine, "heron") == {terminals}


def test_another_accounts_chats_do_not_shorten_a_page(chats, monkeypatch):
    from agent_runtime.chats.sessions import agent_chat_list

    monkeypatch.setattr(agent_chat_list, "_WEIGHED", 20)
    _agent, store, chat = chats
    own = {chat(f"a{n}", MINE, "harbour") for n in range(4)}
    for n in range(60):
        chat(f"b{n}", OTHER, "harbour harbour harbour")
    asker = chat("c", MINE, "hello")
    page = _tool("session_search", {"query": "harbour", "limit": 4}, asker, db=store, persistence=store)
    assert {row["session_id"] for row in page["results"]} == own and page["count"] == 4
    page = _tool("session_search", {"limit": 4}, asker, db=store, persistence=store)
    assert {row["session_id"] for row in page["results"]} == own and page["count"] == 4
    assert len(_tool("harness_query", {"question": "sessions", "instance": _agent, "limit": 5}, asker)["sessions"]) == 5


def test_a_chat_whose_record_does_not_read_leaves_the_others_to_browse(chats):
    _agent, store, chat = chats
    # A chat that continues a compressed one makes the browse read its record, the damaged one's too.
    mine, untagged, theirs = chat("1", MINE, "hello"), chat("3", None, "lighthouse"), chat("2", OTHER, SECRET)
    damaged, older = chat("4", MINE, "harbour"), chat("5", MINE, "older part")
    store.sessions.end(older, "compression")
    with sqlite3.connect(store.scope.profile_dir / "state.db", timeout=20) as db:
        db.execute("UPDATE sessions SET model_config='{not json', parent_session_id=? WHERE id=?", (older, damaged))

    def browsed(asker):
        page = _tool("session_search", {}, asker, db=store, persistence=store)
        assert page["success"], page
        return {row["session_id"] for row in page["results"]}

    with pytest.raises(Exception, match="malformed JSON"):
        store.sessions.list_recent_sessions(RecentBrowseQuery(limit=10))
    assert untagged in browsed(mine) and not browsed(mine) & {damaged, theirs}
    assert {mine, theirs} <= browsed(untagged) and damaged not in browsed(untagged)


def test_an_old_chat_that_runs_is_listed_for_its_own_account_alone(chats, monkeypatch):
    from agent_runtime.chats.sessions import agent_chat_list, instance_history
    from agent_runtime.chats.sessions.persona_chat_history.summary import LiveChats

    agent, _store, chat = chats
    theirs, mine = chat("1", OTHER, SECRET), chat("2", MINE, "old")
    asker = [chat(f"a{n}", MINE, "hello") for n in range(5)][0]
    running = frozenset({theirs, mine})
    monkeypatch.setattr(agent_chat_list, "_WEIGHED", 2)
    monkeypatch.setattr(instance_history, "live_chats", lambda: LiveChats(running, {}, running))

    def listed(account_chat):
        rows = _tool("harness_query", {"question": "sessions", "instance": agent, "limit": 3}, account_chat)["sessions"]
        assert len({row["session_id"] for row in rows}) == len(rows)
        return {row["session_id"]: row["runtime_state"] for row in rows}

    assert listed(asker).get(mine) == "busy" and theirs not in listed(asker)
    assert listed(theirs) == {theirs: "busy"}


def test_sessions_that_cannot_be_read_are_said_so(chats, monkeypatch):
    from agent_runtime.chats.sessions import instance_history

    agent, _store, chat = chats
    mine = chat("1", MINE, "hello")

    def unread(*_a, **_k):
        raise instance_history.InstanceHistoryRefused("session_db_unavailable")

    monkeypatch.setattr(instance_history, "_account_page", unread)
    answer = _tool("harness_query", {"question": "sessions", "instance": agent}, mine)
    assert (answer["ok"], answer["error"]) == (False, "session_db_unavailable") and "sessions" not in answer


@pytest.mark.timeout(180)  # a real gateway start and its turns
def test_a_new_chats_turn_finds_nothing_of_the_other_account_or_its_branch(persona_turns, monkeypatch):  # noqa: F811
    """On the session authority, the turn the other account had refused with a file included."""
    from agent_runtime.chat_turn.engine import authority_policy
    from tests.agent_runtime.persona_instance_mint import mint_instance

    authority, model, _persona = persona_turns
    monkeypatch.setenv("HERMES_HEAD_HOME", str(authority.home.parent.parent))
    agent = mint_instance("neko").id

    def stamp(account):
        async def go(session_id):
            rpc, _ = await authority.client()
            await rpc("plugin.eternia-harness.chat_owner.stamp", session_id=session_id, persona_instance_id=agent,
                      client_scope=account)
        return go

    theirs = authority.turn(f"the word is {SECRET}", before=stamp(OTHER)).session_id
    (authority.home / "doc.txt").write_text("the code is quetzal\n", encoding="utf-8")

    def refuse(refusal):
        raise refusal("refused")

    with monkeypatch.context() as patch:
        patch.setattr(authority_policy, "_refuse_without_the_harness_guard", refuse)
        authority.turn(f"read @file:{authority.home / 'doc.txt'}", session_id=theirs)

    async def branch():
        rpc, _ = await authority.client()
        at = await rpc("session.resume", session_id=theirs)
        return (await rpc("session.mutate", session_id=theirs, request_id=uuid.uuid4().hex, payload={},
                          operation="branch", expected_revision=at["revision"],
                          expected_generation=at["execution_generation"]))["branched_session_id"]

    branched = authority.run(branch())
    asked = [("session_search", {"query": SECRET}), ("session_search", {"query": "quetzal"}), ("session_search", {})] + [
        (tool, {"persona_id": agent, "session_id": sid} if tool == "agent_chat_open" else {"session_id": sid})
        for tool in ("agent_chat_open", "session_search") for sid in (theirs, branched)]
    for account, leaks in ((MINE, False), (OTHER, True)):
        for tool, args in asked:
            model.script = [{"tool": tool, "args": args}, {"text": "ok"}]
            authority.turn("look", before=stamp(account))
            said = next(str(m["content"]) for m in model.requests[-1]["messages"] if m["role"] == "tool")
            told = any(mark in said for mark in ("the word is", "the code is", '"link": "@session:neko/' + theirs))
            assert told is leaks, (account[:1], tool, args, said[:400])


@pytest.mark.timeout(180)  # a real gateway start and its turns
def test_an_agents_lists_name_its_accounts_chats_and_a_background_run_leaves_nothing(persona_turns, monkeypatch):  # noqa: F811
    """On the session authority. ``/bg`` beside an agent's chat is refused there (``test_side_runs``): what was asked of it
    is not found from the other account's either."""
    from agent_runtime.agents import PersonaInstanceStore
    from tests.agent_runtime.persona_instance_mint import mint_instance

    authority, model, _persona = persona_turns
    monkeypatch.setenv("HERMES_HEAD_HOME", str(authority.home.parent.parent))
    agent = mint_instance("neko").id

    def stamp(account):
        async def go(session_id):
            rpc, _ = await authority.client()
            await rpc("plugin.eternia-harness.chat_owner.stamp", session_id=session_id, persona_instance_id=agent,
                      client_scope=account)
        return go

    async def beside(session_id, text):
        rpc, transport = await authority.client()
        await rpc("session.resume", session_id=session_id)
        task = (await rpc("prompt.background", session_id=session_id, text=text))["task_id"]
        for _ in range(1200):
            await asyncio.sleep(0.05)
            if any((frame.get("params") or {}).get("type") == "background.complete" for frame in transport.events):
                return task
        raise AssertionError("the background run did not end")

    def told():
        return str([m["content"] for m in model.requests[-1]["messages"] if m["role"] == "tool"])

    theirs = authority.turn(f"the word is {SECRET}", before=stamp(OTHER)).session_id
    mine = authority.turn("hello", before=stamp(MINE)).session_id
    # The agent's own list and its thread list name its account's chats here too, and no other's.
    store = PersonaInstanceStore()
    for account, own, other in ((MINE, mine, theirs), (OTHER, theirs, mine)):
        store.write(dataclasses.replace(store.get(agent), default_chat_session_id=own))
        for tool, args in (("harness_query", {"question": "sessions", "instance": agent}), ("agent_chat_threads", {})):
            model.script = [{"tool": tool, "args": args}, {"text": "ok"}]
            authority.turn("look", before=stamp(account))
            assert own in told() and '"message_count": 2' in told() and other not in told(), (tool, told()[:600])
    left = authority.run(beside(theirs, "the word is pelican"))
    for args in ({"query": "pelican"}, {"session_id": left}):
        model.script = [{"tool": "session_search", "args": args}, {"text": "ok"}]
        authority.turn("look", before=stamp(MINE))
        assert "success" in told() and "the word is" not in told(), args
