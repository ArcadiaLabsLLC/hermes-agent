"""A phone's chats go into the copy on its owner's computer and come back on a new phone, through the calls Eternia
makes on the phone: ``pack``, ``give``, ``take`` and ``bring_back``. The agents' own files are
``test_phone_copies_agents``; the computer's store is ``test_device_copies``."""

from __future__ import annotations

import base64
import json
import shutil
import sqlite3
import time
from contextlib import closing

import pytest

from agent import redact
from agent_runtime.agent_lifecycle import place_agent_seat
from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.devices import pack_note
from agent_runtime.phone_copies import pieces
from agent_runtime.phone_copies.chats import take_back_chats
from agent_runtime.serve_methods import RpcContext, serve_rpc
from hermes_cli.profiles import get_profile_dir
from persistence.conversation.messages import NewMessage
from persistence.conversation.sessions import NewSession
from persistence.housekeeping.maintenance import PruneCriteria
from persistence_assembly import open_persistence, profile_scope
from tests._downstream.state_db_scope import open_test_store
from tests.agent_runtime.chat_seed import stored_chat
from tests.agent_runtime.test_paired_account_writes import ACCOUNT, _in_namespace, _paired
from tests.agent_runtime.test_phone_copies_agents import _start, _use

MINE, OTHER = "a" * 64, "b" * 64
KEY = "Zk39fjQpd83LmcXa92bTTq81Zk39"
CONSOLE = RpcContext(connection_key="op")


def ask(verb, context=CONSOLE, **params):
    frame = serve_rpc.handle_request(
        {"jsonrpc": "2.0", "id": 1, "method": "runtime.device_copy." + verb, "params": {"client_scope": MINE, **params}}, context)
    return frame["result"] if "result" in frame else frame["error"]["data"]


def _file(sha256):
    data, size = b"", 1
    while len(data) < size:
        piece = ask("give", sha256=sha256, offset=len(data))
        data, size = data + base64.b64decode(piece["data"]), piece["size"]
    return data


def _packed(previous=None):
    """``(the answer of pack, the hash of its list, {hash: bytes}, {key: item}, the removed keys)``."""
    answer = ask("pack", previous=previous)
    said = json.loads(_file(answer["list"]))
    files = {sha: _file(sha) for sha in {item["sha256"] for item in said["items"]} | {answer["list"]}}
    return answer, files, {item["key"]: item for item in said["items"]}, said["removed"]


def _taken(files):
    for sha, data in files.items():
        assert ask("take", sha256=sha, size=len(data), offset=0, data=base64.b64encode(data).decode()) == {"have": len(data)}


def _back(sha, **more):
    return {row["key"]: row["outcome"] for row in ask("bring_back", list=sha, **more)["taken"]}


@pytest.fixture(scope="module")
def homes(tmp_path_factory):
    """Made once: a phone with one agent and five chats of it, and a new phone; ``(folder, {name: chat id}, the agent)``."""
    folder = tmp_path_factory.mktemp("phones")
    with pytest.MonkeyPatch.context() as patch:
        _use(patch, folder / "new")
        _start()
        _use(patch, folder / "old")
        _start()
        return folder, *_seeded()


def _seeded():
    seat = place_agent_seat({"persona_id": "neko_supervisor", "workspace_id": "ws_default", "position": [1, 1],
                             "idempotency_key": "k"}).result["persona_instance_id"]
    chats = {name: f"persona_chat_{seat}_{number:012x}" for number, name in enumerate(
        ["long", "kept", "gone", "swept", "theirs"], 1)}
    with open_persistence(profile_scope(home=get_profile_dir("neko")), eager=True) as db:
        _chat_a_while(db, chats, seat)
    PersonaInstanceStore().patch_fields(seat, default_chat_session_id=chats["long"])
    return chats, seat


def _chat_a_while(db, chats, seat):
    for name, chat in chats.items():
        stored_chat(db, chat, "neko_supervisor", title=name, client_scope=OTHER if name == "theirs" else MINE,
                    messages=[("user", f"hello {name}"), ("assistant", "yes"), ("user", "more"), ("assistant", "done")])
    long = chats["long"]
    db.messages.append(long, NewMessage(role="assistant", content="", tool_calls=[{"id": "c1", "type": "function", "function": {
        "name": "terminal", "arguments": json.dumps({"command": f"DEPLOY_API_KEY={KEY} ./go"})}}]))
    db.messages.append(long, NewMessage(role="tool", content=f"sent with {KEY[:4]}, api_key={KEY}", tool_call_id="c1"))
    taken_back = [row.as_wire_row()["id"] for row in db.maintenance.export_session_lineage(long).segments[0].messages][3]
    assert db.messages.deactivate_message(long, taken_back)
    db.sessions.patch_model_config(long, {"api_key": KEY, "channel_key": "telegram:12345:abc9f8e7d6c5"})
    db.sessions.end(long, "compression")
    db.sessions.create(NewSession(session_id="after-the-compaction", source="persona_chat", parent_session_id=long,
                                  model_config={"mission_chat_root_id": long, "persona_instance_id": seat, "client_scope": MINE}))
    db.messages.append("after-the-compaction", NewMessage(role="user", content="and on"))


@pytest.fixture
def phone(homes, tmp_path, monkeypatch):
    """``(the store of the phone's chats, {name: chat id}, the agent)``, on a copy of the phone."""
    folder, chats, seat = homes
    shutil.copytree(folder / "old", tmp_path / "old")
    _use(monkeypatch, tmp_path / "old")
    return open_test_store(db_path=get_profile_dir("neko") / "state.db"), chats, seat


@pytest.fixture
def new_phone(homes, tmp_path, monkeypatch):
    def use():
        shutil.copytree(homes[0] / "new", tmp_path / "new")
        _use(monkeypatch, tmp_path / "new")
    return use


def _said(store, chat):
    lineage = store.maintenance.export_session_lineage(chat, include_compacted=True, include_inactive=True)
    rows = [message.as_wire_row() for part in lineage.segments for message in part.messages]
    return [(row["role"], row["content"], row["active"], row["timestamp"]) for row in rows]


def test_a_new_phone_gets_its_chats_back_whole(phone, new_phone):
    db, chats, seat = phone
    answer, files, items, _removed = _packed()
    keys = {f"chat:{chats[name]}" for name in ("long", "kept", "gone", "swept")}
    # Another account's chat on this phone is nobody's business here.
    assert {key for key in items if key.startswith("chat:") and key[5:] in chats.values()} == keys and answer["chats"] == 5
    assert not [sha for sha, data in files.items() if KEY.encode() in data]
    assert [(row["title"], row["why"]) for row in answer["left_out"]] == [("long", "key_blanked")]
    assert answer["left_out"][0]["part"] == "3"  # what it was told, what was answered, and its settings
    assert _packed()[0]["list"] == answer["list"]  # nothing changed, nothing is sent again
    before = {name: _said(db, chats[name]) for name in ("long", "kept")}

    new_phone()
    damaged = items[f"chat:{chats['kept']}"]["sha256"]
    whole = files.pop(damaged)
    _taken(files)
    assert ask("take", sha256=damaged, size=len(whole), offset=0,
               data=base64.b64encode(whole[:-1] + b"?").decode())["detail"] == "hash"
    first = _back(answer["list"])
    assert first[f"chat:{chats['kept']}"] == "damaged"
    assert {first[key] for key in keys} == {"damaged", "restored"} and first[f"agent:{seat}"] == "restored"
    _taken({damaged: whole})
    second = _back(answer["list"])  # it goes on: no doubles, only what was not here
    assert {key: second[key] for key in keys} == {key: "restored" if first[key] == "damaged" else "already_here" for key in keys}

    new = open_test_store(db_path=get_profile_dir("neko") / "state.db")
    assert _said(new, chats["kept"]) == before["kept"]
    long = _said(new, chats["long"])
    assert [row for row in long if row[1] and "[REDACTED]" not in row[1]] == [
        row for row in before["long"] if row[1] and KEY not in row[1]]
    assert len(long) == len(before["long"]) and 0 in {row[2] for row in long}
    calls = [calls for message in new.maintenance.export_session_lineage(chats["long"]).segments[0].messages
             if (calls := message.as_wire_row().get("tool_calls"))]
    assert json.loads(calls[0][0]["function"]["arguments"]) == {"command": "DEPLOY_API_KEY=[REDACTED] ./go"}
    assert PersonaInstanceStore().get(seat).default_chat_session_id == chats["long"]
    settings = json.loads(new.maintenance.export_session_lineage(chats["long"]).segments[0].session.model_config)
    assert (settings["api_key"], settings["channel_key"]) == ("[REDACTED]", "telegram:12345:abc9f8e7d6c5")
    ask("clear")
    assert ask("give", sha256=damaged)["reason"] == "file_not_found"


@pytest.mark.parametrize("source", ["local", "desktop"])
def test_a_chat_that_came_back_opens_on_another_phone(phone, new_phone, source):
    from gateway.session_local_migration import legacy_row
    from session_rules.legacy_local import validate_legacy_row

    db, _chats, seat = phone
    chat = "local-" + "4e" * 32
    db.sessions.create(NewSession(session_id=chat, source=source, user_id="uid:10217", model_config={
        "client_scope": MINE, "persona_id": "neko_supervisor", "persona_instance_id": seat, "mission_chat_root_id": chat}))
    db.messages.append(chat, NewMessage(role="user", content="what does it cost?"))
    answer, files, _items, _removed = _packed()

    new_phone()
    _taken(files)
    assert _back(answer["list"])[f"chat:{chat}"] == "restored"
    with closing(open_test_store(db_path=get_profile_dir("neko") / "state.db")) as new:
        validate_legacy_row("neko", legacy_row(new.sessions.get(chat)), subject="uid:10305")


def test_an_unchanged_clean_chat_is_not_checked_again(phone, monkeypatch):
    """Only exactly what was found clean, by the check as it is now, goes in unchecked."""
    _db, chats, _seat = phone
    seen, scrub = [], pieces.scrub_secret_values
    monkeypatch.setattr(pieces, "scrub_secret_values", lambda text: seen.append(text) or scrub(text))

    def checked():
        seen.clear()
        _answer, files, items, _removed = _packed()
        held = files[items[f"chat:{chats['kept']}"]["sha256"]].decode()
        return {name for name in ("long", "kept", "gone") if f"hello {name}" in seen}, held

    def says(words):
        with closing(sqlite3.connect(get_profile_dir("neko") / "state.db")) as raw, raw:
            raw.execute("UPDATE messages SET content=? WHERE session_id=? AND (content='more' OR content LIKE '% tail')",
                        (words, chats["kept"]))

    assert checked()[0] == {"long", "kept", "gone"}
    assert checked()[0] == {"long"}  # a chat that held a key is looked through every time
    ask("clear")
    says(f"api_key={KEY} tail")  # changed in place: no more messages than before
    asked, held = checked()
    assert asked == {"long", "kept"} and KEY not in held
    says("made-Up4Tail9zz8yy7 tail")
    assert checked()[0] == {"long", "kept"} and "made-Up4Tail9zz8yy7" in checked()[1]
    redact.register_redaction_patterns([r"made-[A-Za-z0-9]{8,}"], source="test")
    try:
        asked, held = checked()  # the check learned a new kind of key
        assert asked == {"long", "kept", "gone"} and "made-Up4Tail9zz8yy7" not in held
    finally:
        redact._reset_plugin_redaction_patterns()
    says('pass"word tail')
    assert 'pass\\"word' in checked()[1]
    redact.register_vault_redaction_value('pass"word')  # a password that is in use now
    try:
        assert 'pass\\"word' not in checked()[1]
    finally:
        redact.clear_vault_redaction_values()
    assert all(len(name) == 64 for name in json.loads(pack_note()))


def test_a_chat_of_another_account_does_not_come_back(phone, new_phone):
    _db, chats, _seat = phone
    answer, files, _items, _removed = _packed()
    new_phone()
    _taken(files)
    said = _back(answer["list"], client_scope=OTHER)
    assert {outcome for key, outcome in said.items() if key[5:] in chats.values()} == {"other_account"}


def test_only_a_deletion_is_a_deletion(phone, tmp_path):
    """What the last copy holds and this phone lacks leaves the copy only when its deletion was written down here."""
    db, chats, _seat = phone
    first, files, before, _removed = _packed()
    media = str(tmp_path)
    db.sessions.delete(chats["gone"], media_root=media)
    db.sessions.end(chats["swept"], "done")
    swept = db.maintenance.prune_sessions(None, criteria=PruneCriteria(started_before=time.time() + 9, title_like="swept"), media_root=media)
    assert chats["swept"] in swept.deleted_ids
    with closing(sqlite3.connect(get_profile_dir("neko") / "state.db")) as raw, raw:
        raw.execute("DELETE FROM messages WHERE session_id=? AND role='assistant'", (chats["kept"],))

    answer, _files, items, removed = _packed(first["list"])
    assert removed == [f"chat:{chats['gone']}"]
    # A chat that does not read whole is named and stands in the copy as it was, never as what is left of it.
    for name in ("kept", "swept"):
        assert items[f"chat:{chats[name]}"] == before[f"chat:{chats[name]}"]
    assert {(row["title"], row["why"]) for row in answer["left_out"]} == {
        ("long", "key_blanked"), ("kept", "unreadable"), ("kept", "kept_from_before"), ("swept", "kept_from_before")}
    # Brought back to this same phone, the copy undoes no deletion; the store holds a swept chat's id back too.
    _taken(files)
    said = _back(first["list"])
    assert [said[f"chat:{chats[name]}"] for name in ("long", "gone", "swept")] == ["already_here", "deleted_here", "deleted_here"]


def test_a_chat_file_that_is_not_one_chat_writes_nothing(phone, new_phone):
    """The files come from another computer: no row of one hangs itself on, or stands in for, another chat."""
    _db, chats, _seat = phone
    _answer, files, items, _removed = _packed()
    key = f"chat:{chats['long']}"
    good = json.loads(files[items[key]["sha256"]])
    new_phone()
    kept = chats["kept"]
    for first, second in [({}, {"parent_session_id": kept}), ({"id": kept}, {"parent_session_id": kept}), ({"messages": "none"}, {})]:
        bad = json.loads(json.dumps(good))
        bad["parts"][0].update(first)
        bad["parts"][1].update(second)
        assert [row.outcome for row in take_back_chats({key: json.dumps(bad).encode()}, MINE)] == ["damaged"]
    assert not list(get_profile_dir("neko").glob("state.db"))


@pytest.mark.parametrize("broken", ["lost", "damaged", "profile"])
def test_a_phone_that_lost_its_chats_keeps_them_in_the_copy(phone, broken):
    db, _chats, _seat = phone
    first, _files, before, _removed = _packed()
    db.close()
    store = get_profile_dir("neko") / "state.db"
    if broken == "profile":  # and the agent, whose files are gone too, stands in the copy as it was
        shutil.rmtree(store.parent)
    for path in store.parent.glob("state.db*"):
        path.unlink()
    if broken == "damaged":
        store.write_bytes(b"not a store" * 500)
        assert ask("pack", previous=first["list"])["reason"] == "store_damaged"
        return
    answer, _files, items, removed = _packed(first["list"])
    assert items == before and removed == []
    assert ("Neko Mission Lead", "unreadable") in {(row["title"], row["why"]) for row in answer["left_out"]} or broken == "lost"


def test_a_chat_too_big_to_come_back_is_named_when_it_is_packed(phone):
    db, chats, _seat = phone
    db.messages.append(chats["kept"], NewMessage(role="user", content="a long text " * (450 << 10)))
    answer, _files, items, _removed = _packed()
    assert answer["too_big"] == ["kept"] and f"chat:{chats['kept']}" in items


def test_only_this_phones_own_eternia_packs_and_brings_back(phone, monkeypatch):
    _in_namespace(monkeypatch, ACCOUNT)
    device = _paired(MINE)
    listed = ask("pack")["list"]
    for verb, params in {"pack": {}, "give": {"sha256": listed}, "take": {"sha256": listed, "size": 1, "offset": 0, "data": "eA=="},
                         "bring_back": {"list": listed}, "clear": {}}.items():
        assert "reason" in ask(verb, device, **params), verb
    assert ask("give", sha256=listed)["size"]


def test_what_hermes_itself_tells_an_agent_holds_no_key():
    """It is in every chat: one word that reads as a key there names every chat as one that held a password."""
    from agent_runtime.phone_copies.pieces import blanked
    from agent_runtime.turn_context import mission_chat_prompts as prompts

    for text in (prompts.mission_chat_operative_rules(), prompts.LEAN_OPERATIVE_RULES, prompts.MISSION_CHAT_WORKSPACE_AGENTS_PREAMBLE):
        assert blanked(text) == text
