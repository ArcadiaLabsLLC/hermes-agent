"""Native catalog isolation and stable paging through the actual RPC dispatcher."""

from persistence.conversation.sessions import NewSession
from persistence.conversation.messages import NewMessage
from contextlib import closing
import json
from pathlib import Path

import pytest

from tests.agent_runtime.peer_calls._bound_computer import caller_context
from agent_runtime.serve_methods import serve_rpc
from agent_runtime.install_roots import roots
from agent_runtime.agents import persona_instances_dir
from agent_runtime.vocabulary import LOCAL_CONSOLE, UNKNOWN_CALLER
from agent_runtime.install_roots import ensure_install_identity
from agent_runtime.upstream_doors import session_db_execute_write
from tests.agent_runtime.chat_seed import chat_store, stored_chat
from tests.agent_runtime.recorded_owner import recorded_owner  # noqa: F401  (fixture)
from tests.agent_runtime.placed_agent import (  # noqa: F401  (fixtures)
    OTHER, OWNER, PERSONA, chat_head, placed_agent, qa_persona)


def _write_sql(db, sql, params):
    """One raw row edit in upstream's writer transaction: the fixture state no public verb makes
    (a row without its owner stamps). Since v0.23.6 ``SessionDB`` has no ``_write_sql``."""
    session_db_execute_write(db, lambda conn: conn.execute(sql, params))


def create(instance, _key, owner=OWNER, persona=PERSONA):
    """A new chat of the agent, in the store its chats are in; the agent's current one now."""
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.chat_binding import bind_chat
    from agent_runtime.vocabulary import CHAT_HEAD_KIND_PER_PROFILE, persona_chat_session_id_for

    store, seat = PersonaInstanceStore(), instance["persona_instance_id"]
    held = store.get(seat)
    own = held.chat_head_kind == CHAT_HEAD_KIND_PER_PROFILE
    with closing(chat_store(Path(held.chat_head_home) if own else None)) as db:
        chat = stored_chat(db, persona_chat_session_id_for(seat), persona, client_scope=owner)
    bind_chat(store, persona_id=persona, persona_instance_id=seat, session_id=chat)
    return chat


def read_history(*, caller=LOCAL_CONSOLE, **params):
    install = ensure_install_identity(roots.store_root()).install_id
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": "history",
        "method": "runtime.operator.conversation.list", "params": {
            "install_id": install, "client_scope": OWNER, **params}},
        caller_context(caller))


def test_filter_precedes_page_bound_and_cursor_survives_new_conversations(placed_agent):
    seeded = {row["session_id"] for row in read_history(all_accounts=True)["result"]["conversations"]}
    own = {create(placed_agent, str(i)) for i in range(3)}
    others = {create(placed_agent, str(i), OTHER) for i in range(7)}
    legacy = create(placed_agent, "legacy", None)
    page = read_history(limit=1)["result"]
    first = page["conversations"][0]
    assert first["session_id"] in own
    assert first["client_scope"] == OWNER and first["available"]
    assert first["persona_instance_id"] == placed_agent["persona_instance_id"]
    found = [first["session_id"]]
    # Concurrent creation cannot shift offset-based pages and repeat a row.
    newest = create(placed_agent, "newest")
    cursor = page["next_cursor"]
    while cursor:
        page = read_history(limit=1, before=cursor)["result"]
        found.extend(row["session_id"] for row in page["conversations"])
        cursor = page["next_cursor"]
    assert len(found) == len(set(found)) and set(found) == own
    rows = read_history(all_accounts=True)["result"]["conversations"]
    assert {row["session_id"] for row in rows} == seeded | own | others | {legacy, newest}
    assert {row.get("client_scope") for row in rows} == {OWNER, OTHER, None}
    with closing(chat_store()) as db:
        db.messages.append(first["session_id"], NewMessage(role="user", content="Keep this history"))
    refreshed = read_history()["result"]["conversations"]
    assert next(row for row in refreshed if row["session_id"] == first["session_id"])["message_count"] == 1
    assert all("messages" not in row for row in refreshed)
    # A removed agent leaves readable history, never a replacement attachment.
    instance_path = persona_instances_dir() / (placed_agent["persona_instance_id"] + ".json")
    instance_path.unlink()
    retired = read_history()["result"]["conversations"]
    assert {row["session_id"] for row in retired} == own | {newest}
    assert all(not row["available"] for row in retired)
    assert all(row["persona_instance_id"] == placed_agent["persona_instance_id"] for row in retired)


def test_history_requires_console_and_cursors_cannot_cross_account_or_install(placed_agent):
    create(placed_agent, "one")
    create(placed_agent, "two")
    for params in ({}, {"all_accounts": True}):
        assert "error" in read_history(caller=UNKNOWN_CALLER, **params)
    cursor = read_history(limit=1)["result"]["next_cursor"]
    for changed in ({"client_scope": OTHER}, {"all_accounts": True}):
        result = read_history(before=cursor, **changed)
        assert result["error"]["data"]["reason"] == "invalid_history_cursor"
    assert read_history(install_id="other")["error"]["data"]["reason"] == "installation_changed"
    assert read_history(client_scope=None)["error"]["data"]["reason"] == "invalid_client_scope"
    assert read_history(before="[0]")["error"]["data"]["reason"] == "invalid_history_cursor"


def test_unowned_history_without_metadata_requires_all_accounts(placed_agent):
    session = create(placed_agent, "unassigned", None)
    with closing(chat_store()) as db:
        _write_sql(db, "UPDATE sessions SET model_config=NULL WHERE id=?", (session,))
    assert session not in {row["session_id"] for row in read_history()["result"]["conversations"]}
    rows = read_history(all_accounts=True)["result"]["conversations"]
    row = next(row for row in rows if row["session_id"] == session)
    assert row.get("client_scope") is None
    assert row["persona_instance_id"] == placed_agent["persona_instance_id"]
    assert row["available"]


def test_instance_filter_precedes_page_bound_and_scopes_the_cursor(placed_agent):
    """RT-CONVERSATION-LIST-INSTANCE-FILTER: a per-agent list pages the directory."""

    instance = placed_agent["persona_instance_id"]
    own = {create(placed_agent, f"own-{i}") for i in range(3)}
    foreign = {create(placed_agent, f"foreign-{i}") for i in range(4)}
    minted_only = create(placed_agent, "minted-only")
    with closing(chat_store()) as db:
        for session in foreign:
            _write_sql(db, "UPDATE sessions SET model_config=json_set(model_config,'$.persona_instance_id',?)"
                           " WHERE id=?", ("personainst_someone_else", session))
        _write_sql(db, "UPDATE sessions SET model_config=json_remove(model_config,'$.persona_instance_id')"
                       " WHERE id=?", (minted_only,))
    page = read_history(limit=1, persona_instance_id=instance)["result"]
    found = [row["session_id"] for row in page["conversations"]]
    cursor = page["next_cursor"]
    while cursor:
        page = read_history(limit=1, persona_instance_id=instance, before=cursor)["result"]
        found.extend(row["session_id"] for row in page["conversations"])
        cursor = page["next_cursor"]
    assert len(found) == len(set(found)) and set(found) == own | {minted_only}
    other = read_history(persona_instance_id="personainst_someone_else")["result"]["conversations"]
    assert {row["session_id"] for row in other} == foreign
    cursor = read_history(limit=1, persona_instance_id=instance)["result"]["next_cursor"]
    assert read_history(before=cursor)["error"]["data"]["reason"] == "invalid_history_cursor"
    for bad in (7, "", "x" * 201):
        assert read_history(persona_instance_id=bad)["error"]["data"]["reason"] == "invalid_history_query"


def test_persona_filter_precedes_page_bound_and_survives_an_instance_restamp(placed_agent):
    """RT-CONVERSATION-LIST-PERSONA-FILTER: membership is persona-wide, not the bind stamp."""

    own = {create(placed_agent, f"persona-own-{i}") for i in range(2)}
    restamped = create(placed_agent, "persona-restamped")
    unstamped = create(placed_agent, "persona-unstamped")
    foreign = {create(placed_agent, f"persona-foreign-{i}") for i in range(3)}
    with closing(chat_store()) as db:
        _write_sql(db, "UPDATE sessions SET model_config=json_set(model_config,'$.persona_instance_id',?)"
                       " WHERE id=?", ("personainst_rebound_elsewhere", restamped))
        _write_sql(db, "UPDATE sessions SET model_config=json_remove(model_config,'$.persona_id')"
                       " WHERE id=?", (unstamped,))
        for session in foreign:
            _write_sql(db, "UPDATE sessions SET model_config=json_set(model_config,'$.persona_id',?)"
                           " WHERE id=?", ("someone_else", session))
    page = read_history(limit=1, persona_id=PERSONA)["result"]
    found = [row["session_id"] for row in page["conversations"]]
    cursor = page["next_cursor"]
    while cursor:
        page = read_history(limit=1, persona_id=PERSONA, before=cursor)["result"]
        found.extend(row["session_id"] for row in page["conversations"])
        cursor = page["next_cursor"]
    assert len(found) == len(set(found)) and set(found) == own | {restamped, unstamped}
    # Positive control: the instance stamp alone would have dropped the re-stamped chat.
    by_instance = read_history(persona_instance_id=placed_agent["persona_instance_id"])["result"]
    assert restamped not in {row["session_id"] for row in by_instance["conversations"]}
    other = read_history(persona_id="someone_else")["result"]["conversations"]
    assert {row["session_id"] for row in other} == foreign
    cursor = read_history(limit=1, persona_id=PERSONA)["result"]["next_cursor"]
    assert read_history(before=cursor)["error"]["data"]["reason"] == "invalid_history_cursor"
    for bad in (7, "", "x" * 201):
        assert read_history(persona_id=bad)["error"]["data"]["reason"] == "invalid_history_query"


def test_a_store_file_without_its_schema_lists_no_conversations(placed_agent):
    """RT-CONVERSATION-LIST-FRESH-STORE-NO-SESSIONS-TABLE (seen live 3/3 on fresh
    namespaces: handler error "no such table: sessions"). *Killing mutation:*
    ``chat_session_db._store_exists`` back to ``is_file()`` — the list attaches
    the bare file and fails."""
    from agent_runtime.chats.sessions import chat_session_db

    db_path = chat_session_db.chat_session_db_path()
    for leftover in (db_path, db_path.with_name(db_path.name + "-wal"), db_path.with_name(db_path.name + "-shm")):
        leftover.unlink(missing_ok=True)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db_path.touch()

    answer = read_history(all_accounts=True)

    assert "error" not in answer, answer
    assert answer["result"]["conversations"] == []


def test_each_row_says_whether_the_asking_client_may_open_it(placed_agent):
    """``openable`` is the open path's own answer (``require_session_owner``), row by row: an untagged
    (``legacy``, command-line) chat opens for a scoped client, another account's does not (row
    ``RT-PKG-A-MESSAGE-SENT-FROM-ETERNIA-INTO-A-CHAT-MADE-FROM-THE-COMMAND-LINE-GOES-THROUGH``; killing
    mutation: refuse an owner ``None`` in ``require_session_owner`` -> the legacy row reads False, red)."""

    own, other, legacy = create(placed_agent, "own"), create(placed_agent, "other", OTHER), create(placed_agent, "legacy", None)
    rows = {row["session_id"]: row for row in read_history(all_accounts=True)["result"]["conversations"]}
    assert (rows[own]["openable"], rows[other]["openable"], rows[legacy]["openable"]) == (True, False, True)
    assert all(row["openable"] for row in read_history()["result"]["conversations"])
    # The flag agrees with what the chat itself answers the client.
    for session in (own, other, legacy):
        read = serve_rpc.handle_request({"jsonrpc": "2.0", "id": "chat", "method": "runtime.persona.chat.get",
                                         "params": {"session_id": session, "client_scope": OWNER}})
        assert ("result" in read) is rows[session]["openable"], (session, read)
    # An unscoped operator keeps its authority over every row, as the open path does.
    install = ensure_install_identity(roots.store_root()).install_id
    unscoped = serve_rpc.handle_request({"jsonrpc": "2.0", "id": "history",
        "method": "runtime.operator.conversation.list", "params": {"install_id": install, "all_accounts": True}},
        serve_rpc.RpcContext(caller=LOCAL_CONSOLE))["result"]["conversations"]
    assert {own, other, legacy} <= {row["session_id"] for row in unscoped}
    assert all(row["openable"] for row in unscoped)


def _computer(grant):
    from agent_runtime.vocabulary import CALLER_COMPUTER, RpcCaller

    return RpcCaller(kind=CALLER_COMPUTER, transport="gateway", connection_key="lane-1",
                     computer_id="cmp-1", computer_grant=grant)


def test_an_account_computer_cannot_list_another_account_even_on_all_accounts(placed_agent):
    """Removing the principal override exposes the other account before paging."""
    foreign = create(placed_agent, "other-phone", OTHER)
    phone_chat = create(placed_agent, "phone")
    for caller in (LOCAL_CONSOLE, _computer("account")):
        rows = {row["session_id"]: row for row in read_history(caller=caller, all_accounts=True)["result"]["conversations"]}
        assert (foreign in rows) == (caller == LOCAL_CONSOLE)
        assert rows[phone_chat]["client_scope"] == OWNER and rows[phone_chat]["readable"], caller
    for retired in ("look", "chat"):
        page = read_history(caller=_computer(retired), all_accounts=True)
        assert page["error"]["data"]["reason"] == "scope_denied", (retired, page)


def test_readable_is_the_gates_answer_for_the_history_read():
    """``readable`` is asked of the front-door gate for ``runtime.persona.chat.history``, never a constant.

    MUTATION: answer ``True`` in ``row_readable_by`` and the unknown caller reads.
    """

    from agent_runtime.rpc_methods.instance_history import row_readable_by

    assert row_readable_by(LOCAL_CONSOLE) and row_readable_by(_computer("account"))
    assert not row_readable_by(_computer("look")) and not row_readable_by(_computer("chat"))
    assert not row_readable_by(UNKNOWN_CALLER)


def test_a_search_finds_a_chat_on_a_page_never_loaded(placed_agent):
    """``query`` is upstream's stored ``session.list`` rule (title or id across the compression chain,
    punctuation-stripped), applied before the page bound and held by the cursor (Eternia
    MC-FU-A-CHAT-HISTORY-SEARCH-FINDS-A-CHAT-ON-A-PAGE-NOT-YET-LOADED)."""
    target = create(placed_agent, "target")
    rest = [create(placed_agent, str(i)) for i in range(4)]
    with closing(chat_store()) as db:
        # The chat was compressed: its title lives on the session the compression rotated it into.
        db.sessions.end(target, "compression")
        db.sessions.create(
            NewSession(session_id="w1122h-tip", source="tool_compression_tip", parent_session_id=target)
        )
        db.sessions.set_title("w1122h-tip", "Quarterly AN-94 review")
        db.sessions.set_title(rest[0], "Grocery list")
    # Unsearched, the target is the oldest: a one-row first page never shows it.
    assert read_history(limit=1)["result"]["conversations"][0]["session_id"] != target
    found, cursor, params = [], None, {"limit": 1, "query": "an94"}
    while True:
        page = read_history(**params, **({"before": cursor} if cursor else {}))["result"]
        found.extend(row["session_id"] for row in page["conversations"])
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert found == [target]
    by_id = read_history(query=target[-8:].upper())["result"]["conversations"]
    assert [row["session_id"] for row in by_id] == [target]
    assert read_history(query="no such chat")["result"]["conversations"] == []
    # A search's cursor pages only that search, and an unsearched cursor is not a search's.
    first = read_history(limit=1, query="r")["result"]
    assert first["next_cursor"]
    assert read_history(limit=1, query="grocery", before=first["next_cursor"])["error"]["data"][
        "reason"] == "invalid_history_cursor"
    plain = read_history(limit=1)["result"]["next_cursor"]
    assert read_history(limit=1, query="r", before=plain)["error"]["data"][
        "reason"] == "invalid_history_cursor"
    for bad in ("", "   ", "x" * 201, 7):
        assert read_history(query=bad)["error"]["data"]["reason"] == "invalid_history_query"


def test_a_chat_used_today_is_on_the_first_page_however_old(placed_agent):
    """The page is cut by when a chat was last talked in, also in the part a compression rotated it into; a chat only
    opened and left stays where it was, and so does one whose branch was talked in. A chat used between two pages is
    never on both."""
    used, rotated, left, branched, plain = (create(placed_agent, str(i)) for i in range(5))
    with closing(chat_store()) as db:
        for made, chat in enumerate((used, rotated, left, branched, plain)):
            _write_sql(db, "UPDATE sessions SET started_at=? WHERE id=?", (1_700_000_000 + made, chat))
        for chat, said_at in ((used, 1_800_000_000), (rotated, 1_700_000_010), (left, 1_700_000_020)):
            db.messages.append(chat, NewMessage(role="user", content="hello", timestamp=said_at))
        db.sessions.touch_activity(left)
        db.sessions.end(left, "viewer_left")
        for chat, part, facts in ((rotated, "part", {}), (branched, "branch", {"_branched_from": branched})):
            db.sessions.end(chat, "compression")
            db.sessions.create(NewSession(session_id=part, source="gui", parent_session_id=chat, model_config=facts))
            db.messages.append(part, NewMessage(role="user", content="go on", timestamp=1_790_000_000))
    listed = [used, rotated, left, plain, branched]
    rows = read_history()["result"]["conversations"]
    assert [row["session_id"] for row in rows] == listed
    assert [row["updated_at"] for row in rows] == sorted((row["updated_at"] for row in rows), reverse=True)
    assert [row["session_id"] for row in read_history(limit=1)["result"]["conversations"]] == [used]

    first = read_history(limit=2)["result"]
    with closing(chat_store()) as db:
        db.messages.append("part", NewMessage(role="user", content="again", timestamp=1_800_000_001))
    rest = read_history(before=first["next_cursor"])["result"]["conversations"]
    assert [row["session_id"] for row in first["conversations"] + rest] == listed


def test_a_stopped_answer_is_a_fact_of_the_row(placed_agent):
    """Hermes' own account of where a stop landed is nobody's words; what the agent had written is, and so is what a
    person wrote after it. A long run of tool steps does not hide the last words. Stopped before a word counts too."""
    from agent.agent_runtime_helpers_placeholders import hidden_interrupt_placeholder_row

    stopped, partly, after, long, empty, unsaid, unsaid_after = (create(placed_agent, str(i)) for i in range(7))
    mark, tool = {"finish_reason": "interrupted", "display_metadata": {"interrupted": True}}, NewMessage(
        role="tool", content="{}", tool_call_id="t")
    steps = [NewMessage(role="user", content="look"), NewMessage(role="assistant", content=""), tool]
    before_a_word = NewMessage(**hidden_interrupt_placeholder_row())  # what upstream stores then
    account = "Operation interrupted: waiting for model response (2.2s elapsed)."
    with closing(chat_store()) as db:
        for chat, last in ((stopped, [NewMessage(role="assistant", content=account, **mark)]),
                           (partly, [NewMessage(role="assistant", content="I found", **mark)]),
                           (after, [NewMessage(role="assistant", content=account, **mark),
                                    NewMessage(role="user", content="go on")]), (long, [tool] * 250),
                           (unsaid, [before_a_word]),
                           (unsaid_after, [before_a_word, NewMessage(role="user", content="go on")])):
            db.messages.append_batch(chat, [*steps, *last])
    rows = {row["session_id"]: (row["last_message_preview"], row.get("last_stopped"), row["has_messages"])
            for row in read_history()["result"]["conversations"]}
    assert rows == {stopped: ("look", True, True), partly: ("I found", True, True), after: ("go on", None, True),
                    long: ("look", None, True), empty: ("No messages yet.", None, False),
                    unsaid: ("look", True, True), unsaid_after: ("go on", None, True)}


def test_a_chat_that_moves_while_the_list_is_read_stays_on_it(placed_agent, monkeypatch):
    """The move takes every old chat to its agent's own store. A list read meanwhile, page by page, archived or by a
    word, shows each chat once: one whose page is still to come, one on the page being read, one already shown."""
    from agent_runtime.chat_history import instance_history
    from hermes_cli.profiles import create_profile, get_profile_dir
    from lineage_adoption import adopt_session_lineage
    from persistence_assembly import open_persistence, profile_scope

    create_profile("mover", no_alias=True, no_skills=True)
    page_read, moving = instance_history._history_page, []

    def move_one_after(db, **page):
        rows = page_read(db, **page)
        if moving:
            with (open_persistence(profile_scope(home=get_profile_dir("mover"))) as own,
                  closing(chat_store()) as head):
                adopt_session_lineage(own, head, moving.pop(), retire_donor=True)
        return rows

    with open_persistence(profile_scope(home=get_profile_dir("mover"))) as own:  # there before the first chat moves
        own.sessions.create(NewSession(session_id="its-own", source="gui"))
    monkeypatch.setattr(instance_history, "_history_page", move_one_after)
    for name, asked in (("plain", {}), ("archived", {"archived_only": True}), ("lantern", {"query": "lantern"})):
        for order in (sorted, lambda chats: sorted(chats)[::-1]):  # the move meets the reader, and runs ahead of it
            chats = {create(placed_agent, f"{name}{order is sorted}{i}") for i in range(4)}
            with closing(chat_store()) as db:
                for at, chat in enumerate(sorted(chats)):
                    _write_sql(db, "UPDATE sessions SET started_at=?, archived=?, title=? WHERE id=?",
                               (5000 + at, int(name == "archived"), f"{name} {chat}", chat))
            moving[:], found, cursor = order(chats), [], None
            while cursor or not found:
                page = read_history(limit=1, **asked, **({"before": cursor} if cursor else {}))["result"]
                found += [row["session_id"] for row in page["conversations"] if row["session_id"] in chats]
                cursor = page["next_cursor"]
            assert not moving and sorted(found) == sorted(chats), name


def test_a_chat_that_moves_while_it_is_opened_is_found(placed_agent, monkeypatch):
    """The answer "no such chat" means a new one to its callers: whose chat it is, where its goal is written, and whether another
    account's agent may be bound to it. It is never the answer for a chat on its way, nor for a store that did not open."""
    from contextlib import contextmanager

    from agent_runtime.chats import chat_agent, chat_session_db, chat_store_home
    from agent_runtime.chat_history import chat_owner_refusal
    from agent_runtime.chats.sessions.chat_record import ChatNotFound
    from hermes_cli.profiles import create_profile, get_profile_dir
    from lineage_adoption import adopt_session_lineage
    from persistence_assembly import open_persistence, profile_scope

    create_profile("mover", no_alias=True, no_skills=True)
    home, read_scope = get_profile_dir("mover"), chat_session_db.chat_session_db_read_scope
    with open_persistence(profile_scope(home=home)) as own:
        own.sessions.create(NewSession(session_id="its-own", source="gui"))
    moving, reads, shut = [], [], []

    @contextmanager
    def move_after_its_own_store(scope):
        reads.append(scope.head_home)
        if scope.head_home in shut:
            yield None
            return
        with read_scope(scope) as db:
            yield db
        if moving and scope.head_home == home:
            with (open_persistence(profile_scope(home=home)) as own, closing(chat_store()) as head):
                adopt_session_lineage(own, head, moving.pop(), retire_donor=True)

    monkeypatch.setattr(chat_session_db, "chat_session_db_read_scope", move_after_its_own_store)
    seat = placed_agent["persona_instance_id"]
    for name, ask, told in (
            ("agent", chat_agent, seat), ("home", chat_store_home, home),
            ("account", lambda chat: chat_owner_refusal(chat, OTHER)["error_kind"], "conversation_owner_changed")):
        chat = create(placed_agent, name)
        moving.append(chat)
        assert ask(chat) == told and not moving, name

    reads.clear()
    assert chat_agent("local-nobodys") is None and len(reads) == len(set(reads))  # each store asked once
    shut.append(home)
    for ask in (chat_agent, chat_store_home):
        with pytest.raises(ChatNotFound, match="session_db_unavailable"):
            ask("local-nobodys")


def test_an_old_chat_that_runs_or_waits_is_on_the_first_page(placed_agent, monkeypatch):
    """After the page's own rows, with its cursor as it was, and only for the page and the account it is for."""
    from agent_runtime.chat_history.live_chats import LiveChats

    runs, waits, last = (create(placed_agent, str(i)) for i in range(3))
    theirs = create(placed_agent, "theirs", OTHER)
    plain = read_history(limit=1)["result"]
    assert [row["session_id"] for row in plain["conversations"]] == [last]
    live = LiveChats(frozenset({runs, waits, theirs, last, "gone"}), {waits: "question"}, frozenset({runs, theirs}))
    monkeypatch.setattr("agent_runtime.chat_history.instance_history.live_chats", lambda: live)

    page = read_history(limit=1)["result"]
    assert [row["session_id"] for row in page["conversations"]] == [last, waits, runs]
    assert page["next_cursor"] == plain["next_cursor"]
    assert [row["clarify_token"] for row in page["conversations"]] == [None, "question", None]
    assert page["conversations"][2].keys() == page["conversations"][0].keys()
    for asked in ({"before": page["next_cursor"]}, {"query": waits}, {"archived_only": True}):
        assert runs not in {row["session_id"] for row in read_history(limit=1, **asked)["result"]["conversations"]}
    assert not {runs, waits} & {row["session_id"] for row in read_history(
        limit=1, persona_instance_id="personainst_other")["result"]["conversations"]}


def test_a_chat_that_waits_for_a_yes_says_so_in_the_list(placed_agent, recorded_owner):  # noqa: F811
    """A command waits for the person's yes: no question, so no token, and the row says it waits until the turn is over."""

    chat = create(placed_agent, "asks")

    def said():
        [row] = read_history()["result"]["conversations"]
        return row["runtime_state"], row.get("waiting"), row["clarify_token"]

    recorded_owner.start(chat)
    seen = [said()]
    recorded_owner.ask(chat, "rm -rf build", kind="approval")
    seen.append(said())
    recorded_owner.end(chat)
    assert [*seen, said()] == [("busy", None, None), ("busy", True, None), ("cold", None, None)]


def own_profile(persona_id):
    from dataclasses import replace

    from hermes_cli.profiles import get_profile_dir

    from agent_runtime.agents import AgentStore

    home = get_profile_dir(persona_id)
    home.mkdir(parents=True)
    (home / "config.yaml").write_text("{}\n")
    AgentStore().save(replace(AgentStore().get(persona_id), hermes_profile=persona_id))


def test_a_silent_owners_agents_and_chats_are_not_said_to_be_idle(placed_agent, monkeypatch):
    """Another Hermes that starts or is stuck: the lists do not wait for it and say "not known"."""
    from agent_runtime.store import OwnerChat, OwnerWork, session_owner
    from tests.agent_runtime.placed_agent import WORKSPACE, rpc

    own_profile("qa")
    chat = create(placed_agent, "1")
    said, waited = [OwnerWork(answered=False)], []

    def work(root=None, *, within=2.0):
        waited.append(within)
        return said[0]

    monkeypatch.setattr(session_owner, "owner_work", work)

    def shown():
        waited.clear()
        row, = rpc("runtime.persona.instance.list", {"workspace_id": WORKSPACE})["result"]["persona_instances"]
        chats = {row["runtime_state"] for row in read_history()["result"]["conversations"]}
        return row["working"], row["status"], chats, max(waited) < 1

    assert shown() == (None, "unknown", {"unknown"}, True)
    said[0] = OwnerWork((OwnerChat("base", Path("/nowhere"), chat),))
    assert shown()[1:3] == ("idle", {"busy"})  # the made-up store names no agent


@pytest.mark.parametrize("broken", [{"client_scope": "abc"}, {"client_scope": 7}, {"persona_instance_id": ["x"]},
                                    {"persona_id": {"a": 1}}, {"mission_chat_root_id": None, "workspace_id": []}])
def test_a_chat_whose_record_does_not_read_leaves_the_others_listed(placed_agent, broken):
    """Whoever asks, for one account or for all: its words are nobody's to see."""
    good, bad = create(placed_agent, "good"), create(placed_agent, "bad")
    with closing(chat_store()) as db:
        db.messages.append(bad, NewMessage(role="user", content="secret words"))
        config = {**db.sessions.get(bad).model_config, **broken}
        _write_sql(db, "UPDATE sessions SET model_config=?, title='secret title' WHERE id=?", (json.dumps(config), bad))
    for asked in ({}, {"all_accounts": True}, {"client_scope": OTHER, "all_accounts": True}):
        answer = read_history(**asked)
        assert "result" in answer, answer
        rows = {row["session_id"]: row for row in answer["result"]["conversations"]}
        assert good in rows
        if "client_scope" in broken:
            assert bad not in rows and "secret" not in json.dumps(answer)


def test_the_list_asks_each_store_once(placed_agent, monkeypatch):
    """Further chats cost the store no further question; only a chat with something said is asked for its last words."""
    from agent_runtime.upstream_doors.plain_reader import _OneConnection

    asked, connect = [], _OneConnection._connect

    def traced(self, **how):
        conn = connect(self, **how)
        conn.set_trace_callback(asked.append)
        return conn

    monkeypatch.setattr(_OneConnection, "_connect", traced)

    def questions():
        asked.clear()
        rows = read_history()["result"]["conversations"]
        return len(rows), len([sql for sql in asked if sql.lstrip().startswith(("SELECT", "WITH"))])

    chats = [create(placed_agent, "first")]
    shown, few = questions()
    chats += [create(placed_agent, str(i)) for i in range(4)]
    assert (shown, few > 0) == (1, True) and questions() == (5, few)
    with closing(chat_store()) as db:
        for chat in chats:
            db.messages.append(chat, NewMessage(role="user", content="hello"))
    shown, spoken = questions()
    assert shown == 5 and spoken - few <= 2 * 5


def test_a_list_says_a_storys_level_and_opens_no_chat_for_it(placed_agent, monkeypatch):  # noqa: F811
    """One whose mark does not read is listed as it is run: as a story."""
    stories = [create(placed_agent, key) for key in ("story", "odd")]
    plain = create(placed_agent, "plain")
    with closing(chat_store(None)) as db:
        for chat, story in zip(stories, (True, "perhaps"), strict=True):
            db.sessions.patch_model_config(chat, {"story": story})
    # MUTATION: leave ``story`` out of the row's question and this raises: each row opens its chat.
    monkeypatch.setattr("agent_runtime.chat_tools.tool_permissions._is_story", lambda _chat: pytest.fail("opened a chat"))
    modes = {row["session_id"]: row["permission_mode"] for row in read_history()["result"]["conversations"]}
    assert [modes[chat] for chat in (*stories, plain)] == ["talk_only", "talk_only", "unbounded"]
