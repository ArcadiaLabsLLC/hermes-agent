"""An agent's older chat, in the chat head's store, moves into its own profile's and runs on the session authority,
its account and goal with it (``old_chats.adopt_chat``, ``plugin.eternia-harness.chat_owner.adopt``)."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import sqlite3
import threading
import types
import uuid
from contextlib import closing
from pathlib import Path

import pytest

from agent_runtime import rpc_methods  # noqa: F401 - registers the methods
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.test_authority_chat_verbs import MINE, OTHER, _call, _reason


@pytest.fixture
def older(persona_turns, monkeypatch):  # noqa: F811
    """Two older chats of agent ``neko`` in the chat head: :data:`MINE`'s and a retired copy's."""
    from agent_runtime.agents import PersonaInstanceStore
    from persistence.conversation.messages import NewMessage
    from persistence_assembly import open_persistence, profile_scope
    from tests.agent_runtime.persona_instance_mint import mint_instance
    from tests.fixtures.storage_seed import seed_session

    head = Path(os.environ["HERMES_HOME"])
    monkeypatch.setenv("HERMES_HEAD_HOME", str(head))
    seat = mint_instance("neko")
    seats = [seat, dataclasses.replace(seat, id=f"{seat.id}_copy")]
    PersonaInstanceStore().write(seats[1])
    chats = [f"persona_chat_{seat.id}_{uuid.uuid4().hex[:12]}" for seat in seats]  # an owner remembers a chat by its id
    with open_persistence(profile_scope(home=head)) as db:
        for seat, chat in zip(seats, chats):
            seed_session(db, chat, "agent_runtime_persona_chat", model_config={
                "client_scope": MINE, "persona_id": "neko", "persona_instance_id": seat.id,
                "mission_chat_root_id": chat})
            db.messages.append(chat, NewMessage(role="user", content="remember the lighthouse"))
            db.messages.append(chat, NewMessage(role="assistant", content="I will"))
    PersonaInstanceStore().retire(seats[1].id, reason="test")
    yield head, chats
    with closing(sqlite3.connect(head / "state.db", timeout=20)) as db, db:  # the file's owner goes on: its next test starts afresh
        for table, column in (("messages", "session_id"), ("sessions", "id")):
            db.execute(f"DELETE FROM {table} WHERE {column} GLOB 'persona_chat_*'")


@pytest.mark.timeout(60)  # a real gateway start and three turns
def test_an_older_chat_moves_whole_while_its_owner_works_and_goes_on_there(persona_turns, older):  # noqa: F811
    from agent_runtime.chats import PersonaChatBusyError, persona_chat_root_lease
    from agent_runtime.old_chats import adopt_chat
    from gateway.owner_identity import host_owner_subject
    from hermes_cli.profiles import create_profile, get_profile_dir
    from lineage_adoption import adopt_session_lineage
    from persistence.conversation.messages import NewMessage
    from persistence_assembly import open_persistence, profile_scope
    from tests.fixtures.storage_seed import seed_session

    authority, model, _persona = persona_turns
    head, (chat, retired) = older
    assert "result" in _call("runtime.chat.goal.set", session_id=chat, goal="ship it", client_scope=MINE)
    create_profile("other", no_alias=True, no_skills=True)
    assert not adopt_chat(get_profile_dir("other"), chat) and not adopt_chat(authority.home, "gone")

    # A turn of the chat holds its lease: nothing moves under it.
    with persona_chat_root_lease(retired):
        with pytest.raises(PersonaChatBusyError), pytest.MonkeyPatch.context() as patch:
            patch.setattr("agent_runtime.old_chats.legacy_adoption._WAIT_S", 0.0)
            adopt_chat(authority.home, retired)

    # A move cut short, then a message written to the head's copy: it comes over too.
    with (open_persistence(profile_scope(home=authority.home)) as store,
          open_persistence(profile_scope(home=head)) as donor):
        grown = "persona_chat_grown_0123456789ab"
        seed_session(donor, grown, "persona_chat", model_config={
            **donor.sessions.get(retired).model_config, "mission_chat_root_id": grown})
        adopt_session_lineage(store, donor, grown, retire_donor=False)
        donor.messages.append(grown, NewMessage(role="user", content="written later"))

    # The profile's owner is in the middle of another chat's turn, and two callers ask at once.
    release = threading.Event()
    model.script = [{"text": "slow", "held": release}]
    turn = threading.Thread(target=lambda: answers.append(authority.turn("take your time").outcome))
    answers, moved = [], []
    turn.start()
    callers = [threading.Thread(target=lambda: moved.append(adopt_chat(authority.home, chat))) for _ in range(2)]
    [caller.start() for caller in callers]
    [caller.join(30) for caller in callers]
    assert moved == [True, True] and turn.is_alive()
    release.set()
    turn.join(60)
    assert answers == ["completed"]

    async def adopt():
        rpc, _ = await authority.client()
        return [await rpc("plugin.eternia-harness.chat_owner.adopt") for _ in range(2)]

    # The list's call takes the retired copy's chat too, and nothing twice.
    first, again = authority.run(adopt())
    assert set(first.pop("adopted")) == {retired, grown} and first == {"waiting": {}, "left": 0}
    assert again == {"adopted": [], "waiting": {}, "left": 0}
    with open_persistence(profile_scope(home=authority.home)) as store:
        assert [row.content for row in store.messages.read_transcript(grown)] == ["written later"]

    authority.identity = {"provider": "local", "user_id": host_owner_subject()}  # this computer's own Eternia
    model.script = [{"text": "the lighthouse"}]
    answers.append(authority.turn("what was it?", session_id=chat).outcome)
    assert answers == ["completed"] * 2 and "remember the lighthouse" in str(model.requests[-1]["messages"])
    assert _call("runtime.chat.goal.status", session_id=chat, client_scope=MINE)["result"]["goal"]["goal"] == "ship it"
    for session_id in (chat, retired):
        assert "result" in _call("runtime.persona.chat.get", session_id=session_id, client_scope=MINE)
        assert _reason(_call("runtime.persona.chat.get", session_id=session_id, client_scope=OTHER)) \
            == "session_not_found"


@pytest.mark.timeout(90)  # a real gateway start and twelve turns
def test_an_older_chat_of_an_agent_that_names_no_model_goes_on_with_its_model_rule(persona_turns, shared_owner, monkeypatch):  # noqa: F811
    """Base names no model: its chats run the install's, except one a person picked a model for. An effort picked alone
    is kept, and leaves the chat following."""
    from agent_runtime.old_chats import adopt_chat, settled_effort
    from agent_runtime.upstream_doors import session_next_run
    from gateway.owner_identity import host_owner_subject
    from hermes_cli.harness_parts.init_commands import init_harness_store
    from hermes_cli.profiles import get_profile_dir
    from persistence.conversation.messages import NewMessage
    from persistence_assembly import open_persistence, profile_scope
    from tests.agent_runtime.persona_instance_mint import mint_instance
    from tests.agent_runtime.session_owner import _signed_in
    from agent_runtime.chats.sessions.persona_chat_identity import PERSONA_CHAT_SESSION_SOURCE
    from tests.fixtures.storage_seed import seed_session

    (_neko, model, _persona), head = persona_turns, Path(os.environ["HERMES_HOME"])
    monkeypatch.setenv("HERMES_HEAD_HOME", str(head))
    (head / "config.yaml").write_text(
        _signed_in(model) + f"providers:\n  other:\n    base_url: {model.base_url}\n    api_key: k\n", encoding="utf-8")
    init_harness_store()
    home, seat = get_profile_dir("base"), mint_instance("base").id
    gone = "http://127.0.0.1:9/v1"  # the endpoint that billed the last reply, which serves nothing now
    pick = {"mission_control_chat_model_override": {"provider": "other", "model": "picked", "source": "operator"}}
    chats = {}

    def older(db, number, *, root=None, billed=None, **config):
        chat = f"persona_chat_{seat}_0123456789{number:02d}"
        seed_session(db, chat, PERSONA_CHAT_SESSION_SOURCE, parent_session_id=root, model=billed, model_config={
            "client_scope": MINE, "persona_id": "base", "persona_instance_id": seat,
            "mission_chat_root_id": root or chat, **config})
        db.messages.append(chat, NewMessage(role="user", content=f"part {number}"))
        if billed:
            db.usage.set_billing_route(chat, provider="custom", base_url=gone)
        return chat

    for place, store in enumerate((head, home)):  # an old chat lies in the chat head's store or its profile's own
        with open_persistence(profile_scope(home=store)) as db:
            first = place * 10
            chats |= {("never answered", place): older(db, first + 1),
                      ("answered", place): older(db, first + 2, billed="old-model"),
                      ("picked", place): older(db, first + 3, billed="picked", **pick),
                      ("effort", place): older(db, first + 6, billed="old-model", mission_control_chat_model_override={
                          "reasoning_effort": "high", "source": "operator"}),
                      ("persistent", place): older(db, first + 7, billed="old-model", mission_control_chat_model_override={
                          "reasoning_effort": "persistent", "source": "operator"}),
                      ("compressed", place): older(db, first + 4, billed="old-model")}
            db.sessions.end(chats["compressed", place], "compression")
            older(db, first + 5, root=chats["compressed", place], billed="old-model")
    authority = shared_owner.serve(home)
    authority.identity = {"provider": "local", "user_id": host_owner_subject()}

    ran = {}
    for name, chat in chats.items():  # one after another: at once they take twice as long
        assert adopt_chat(home, chat)
        assert authority.turn("go on", session_id=chat).outcome == "completed", name
        ran[name] = model.requests[-1]["model"], model.requests[-1].get("reasoning_effort")
    assert ran == {name: ("picked" if name[0] == "picked" else "test-model",
                          # MUTATION: drop the seam in legacy_bot_chat_launch and the effort is the agent's.
                          "high" if name[0] == "effort" else ran["answered", 0][1]) for name in chats}
    assert ran["answered", 0][1] != "high" and "part 15" in str(model.requests[-1]["messages"])

    (head / "config.yaml").write_text((head / "config.yaml").read_text().replace("test-model", "next-model"))
    chat = chats["effort", 0]
    assert authority.turn("and now", session_id=chat).outcome == "completed"
    assert (model.requests[-1]["model"], model.requests[-1]["reasoning_effort"]) == ("next-model", "high")

    async def reset():
        rpc, _ = await authority.client()
        now = await rpc("session.resume", session_id=chat)
        return await rpc("session.mutate", session_id=chat, request_id="reset", operation="reasoning",
                         expected_revision=now["revision"], expected_generation=now["execution_generation"], payload={"effort": None})

    authority.run(reset())
    assert authority.turn("and then", session_id=chat).outcome == "completed"
    assert model.requests[-1].get("reasoning_effort") == ran["answered", 0][1]
    for config in ("{torn", {"old_engine_effort": "high"}, {"old_engine_settled": True},
                   {"old_engine_settled": True, "old_engine_effort": "loud"},
                   {"old_engine_settled": True, "old_engine_effort": "persistent"}):
        assert settled_effort(config) == {}

    # "persistent" is one kind of model's alone: on test-model the chat took its agent's (above), on one that has it it stays.
    with open_persistence(profile_scope(home=home)) as db:
        kept = older(db, 8, billed="old-model", mission_control_chat_model_override={
            "reasoning_effort": "persistent", "source": "operator"})
    (home / "config.yaml").write_text("model:\n  provider: openai-codex\n  default: gpt-6.3-astra\n", encoding="utf-8")

    async def opened():
        rpc, _ = await authority.client()
        await rpc("session.resume", session_id=kept)

    authority.run(opened())
    with open_persistence(profile_scope(home=home)) as db:
        assert session_next_run(db, kept)[1:] == ("gpt-6.3-astra", "persistent")


def test_a_finished_chat_the_old_engine_left_hidden_is_shown_once(tmp_path, monkeypatch):
    from agent_runtime.old_chats.legacy_adoption import adopt_legacy_chats_rpc
    from agent_runtime.chats.sessions.persona_chat_identity import PERSONA_CHAT_SESSION_SOURCE
    from hermes_cli.harness_parts.init_commands import init_harness_store
    from hermes_cli.profiles import get_profile_dir
    from persistence.conversation.messages import NewMessage
    from persistence_assembly import open_persistence, profile_scope
    from tests.agent_runtime.persona_instance_mint import mint_instance
    from tests.agent_runtime.session_owner import _install
    from tests.fixtures.storage_seed import seed_session

    head = _install(tmp_path, monkeypatch)
    monkeypatch.setenv("HERMES_HEAD_HOME", str(head))
    init_harness_store()
    home, seat = get_profile_dir("base"), mint_instance("base").id
    kinds = ["finished", "still empty", "a discussion's member", "archived", "only a hidden note", "not an agent's chat"]
    shown = {}
    for place, store in enumerate((head, home)):
        with open_persistence(profile_scope(home=store)) as db:
            for number, kind in enumerate(kinds):
                chat = f"persona_chat_{seat}_01234567{place}{number:03d}"
                config = {"client_scope": MINE, "persona_id": "base", "persona_instance_id": seat,
                          "mission_chat_root_id": chat, "independent_conversation": True}
                if kind == "a discussion's member":
                    del config["independent_conversation"]
                source = "gui" if kind == "not an agent's chat" else PERSONA_CHAT_SESSION_SOURCE
                seed_session(db, chat, source, archived=kind == "archived", hidden=True,
                             model_config={} if source == "gui" else config)
                if kind != "still empty":
                    db.messages.append(chat, NewMessage(
                        role="user", content="hello", display_kind="hidden" if kind == "only a hidden note" else None))
                shown[chat] = kind == "finished"
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("HERMES_HOME", str(home))
        assert adopt_legacy_chats_rpc({})["waiting"] == {}
        with open_persistence(profile_scope(home=home)) as db:
            visible = {chat: row is not None and not row.hidden for chat in shown if (row := db.sessions.get(chat))}
            assert {chat for chat, seen in visible.items() if seen} == {chat for chat, due in shown.items() if due}
            again = next(chat for chat, due in shown.items() if due)
            db.sessions.set_hidden(again, True)
        adopt_legacy_chats_rpc({})
        with open_persistence(profile_scope(home=home)) as db:
            assert db.sessions.get(again).hidden  # hidden since: by a person, and it stays so


def _old_chat(home, seat, number, *, persona="neko", turns=1, account=MINE, **kept):
    """An old engine's chat in the store at *home*, with *turns* questions and answers."""
    from persistence.conversation.messages import NewMessage
    from persistence_assembly import open_persistence, profile_scope
    from tests.fixtures.storage_seed import seed_session

    chat = f"persona_chat_{seat}_{number:012d}"
    with open_persistence(profile_scope(home=home)) as db:
        seed_session(db, chat, "agent_runtime_persona_chat", model_config={
            "source": "agent_runtime_persona_chat", "client_scope": account, "persona_id": persona,
            "persona_instance_id": seat, "mission_chat_root_id": chat}, **kept)
        for turn in range(turns):
            db.messages.append(chat, NewMessage(role="user", content=f"question {turn}"))
            db.messages.append(chat, NewMessage(role="assistant", content=f"answer {turn}"))
    return chat


@pytest.fixture
def owner_here(persona_turns):  # noqa: F811
    from gateway.owner_identity import host_owner_subject

    authority, model, _persona = persona_turns
    authority.identity = {"provider": "local", "user_id": host_owner_subject()}
    return authority, model


@pytest.mark.timeout(60)  # a real gateway start and four turns
def test_a_chat_opened_before_anyone_listed_it_is_settled_by_its_owner(owner_here, older):  # noqa: F811
    """No way in gets ahead of the move: by its id, by its title, in either store."""
    from persistence_assembly import open_persistence, open_persistence_reader, profile_scope

    authority, model = owner_here
    head, (chat, _retired) = older
    seat = chat.removeprefix("persona_chat_").rpartition("_")[0]
    titled = _old_chat(authority.home, seat, 7, title="Lighthouse")

    async def resume(**by):
        rpc, _ = await authority.client()
        return await rpc("session.resume", **by)

    assert authority.run(resume(session_id=titled, title="Lighthouse"))["session_id"] == titled
    assert authority.turn("what was it?", session_id=chat).outcome == "completed"
    assert "remember the lighthouse" in str(model.requests[-1]["messages"])
    with open_persistence_reader(authority.home) as db:
        for settled in (chat, titled):
            assert db.sessions.get(settled).model_config["old_engine_settled"]
    # One the session authority ran before it was ever settled is found by what its metadata says.
    with open_persistence(profile_scope(home=authority.home)) as db:
        from persistence.conversation.sessions import ReplaceSessionConfig

        row = db.sessions.get(chat)
        assert row.source != "agent_runtime_persona_chat"
        kept = {key: value for key, value in row.model_config.items()
                if key not in ("old_engine_settled", "follow_profile_config")} | {"source": "agent_runtime_persona_chat"}
        db.sessions.replace_session_config(chat, ReplaceSessionConfig(model_config=kept, model=None))
    assert authority.turn("and then?", session_id=chat).outcome == "completed"
    with open_persistence_reader(authority.home) as db:
        assert db.sessions.get(chat).model_config["follow_profile_config"] is True


@pytest.mark.timeout(60)  # a real gateway start and a turn
def test_turns_an_older_engine_wrote_after_the_move_come_over(owner_here, older):  # noqa: F811
    """A person went back to the older engine, which goes on writing where the agent's record says: the head."""
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.old_chats import adopt_chat, adopt_legacy_chats
    from persistence.conversation.messages import NewMessage
    from persistence_assembly import open_persistence, profile_scope

    authority, model = owner_here
    head, (chat, _retired) = older
    seat = next(item for item in PersonaInstanceStore().list_all() if item.id in chat)
    PersonaInstanceStore().patch_fields(seat.id, chat_head_home=str(head), chat_head_kind=None)
    assert adopt_chat(authority.home, chat)
    # Every chat of the agent left the head, so nothing writes there for it any more.
    moved = PersonaInstanceStore().get(seat.id)
    assert (moved.chat_head_kind, Path(moved.chat_head_home)) == ("per_profile", authority.home)

    assert authority.turn("said here", session_id=chat).outcome == "completed"
    with open_persistence(profile_scope(home=head)) as db:
        db.sessions.reopen(chat)
        db.messages.append(chat, NewMessage(role="user", content="said on the older engine"))
        db.messages.append(chat, NewMessage(role="assistant", content="heard there"))
        db.sessions.end(chat, "tui_shutdown")
    assert chat in adopt_legacy_chats(authority.home)["adopted"]
    assert authority.turn("and now?", session_id=chat).outcome == "completed"
    asked = str(model.requests[-1]["messages"])
    assert [asked.count(words) for words in ("remember the lighthouse", "said here", "said on the older engine",
                                             "heard there")] == [1, 1, 1, 1]
    assert adopt_legacy_chats(authority.home) == {"adopted": [], "waiting": {}, "left": 0}


@pytest.fixture
def two_stores(tmp_path, monkeypatch):
    """``(head, profile home, chats)``: three old chats of agent ``base``, one of them already in its profile."""
    from hermes_cli.harness_parts.init_commands import init_harness_store
    from hermes_cli.profiles import get_profile_dir
    from tests.agent_runtime.persona_instance_mint import mint_instance
    from tests.agent_runtime.session_owner import _install

    head = _install(tmp_path, monkeypatch)
    monkeypatch.setenv("HERMES_HEAD_HOME", str(head))
    init_harness_store()
    home, seat = get_profile_dir("base"), mint_instance("base").id
    return head, home, [_old_chat(store, seat, number, persona="base")
                        for number, store in enumerate((head, head, home))]


def _counts(home):
    with sqlite3.connect(home / "state.db") as db:
        return [db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in ("sessions", "messages")]


def test_the_first_settle_is_made_behind_one_whole_backup(two_stores):
    """Two callers at once, a turn running, and a chat made while the copy goes on."""
    import json
    import stat

    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.chats import persona_chat_root_lease
    from agent_runtime.old_chats import adopt_legacy_chats
    from agent_runtime.old_chats import switch_backup

    head, home, chats = two_stores
    seat = PersonaInstanceStore().list_all()[0]
    assert not (head / "backups").exists()
    copied, during = switch_backup._copy_store, []

    def copy(source, partial, name):
        if not during:  # the records are copied by now: this chat's record is not in them, and the store may have it
            during.append(_old_chat(home, f"{seat.id}_late", 9, persona="base"))
            PersonaInstanceStore().write(dataclasses.replace(seat, id=f"{seat.id}_late", default_chat_session_id=during[0]))
        return copied(source, partial, name)

    answers = []
    with pytest.MonkeyPatch.context() as patch, persona_chat_root_lease(chats[2]):
        patch.setattr(switch_backup, "_copy_store", copy)
        patch.setattr("agent_runtime.old_chats.legacy_adoption._WAIT_S", 0.0)
        callers = [threading.Thread(target=lambda: answers.append(adopt_legacy_chats(home))) for _ in range(2)]
        [caller.start() for caller in callers]
        [caller.join(60) for caller in callers]
    assert len(during) == 1 and {chat for answer in answers for chat in answer["adopted"]} == set(chats[:2]), answers
    assert {reason for answer in answers for reason in answer["waiting"].values()} == {"session_busy"}

    folder = head / "backups" / "chat-backup-before-switch"
    manifest = json.loads((folder / "manifest.json").read_text())
    files = {item["path"]: item for item in manifest["files"]}
    assert files["state.db"]["chats"] == 2 and files["state.db"]["messages"] == 4  # as they were before the move
    assert files["profiles/base/state.db"]["integrity_check"] == "ok"
    named = {json.loads((folder / path).read_text()).get("default_chat_session_id")
             for path in files if path.startswith("agent-runtime/persona_instances/")}
    assert during[0] not in named  # no copied record names a chat the copy may lack
    assert {stat.S_IMODE(path.stat().st_mode) for path in folder.rglob("*")} == {0o600, 0o700}
    assert {path.name for path in folder.parent.iterdir()} <= {folder.name, f"{folder.name}.lock"}

    made = (folder / "manifest.json").stat().st_mtime_ns
    assert adopt_legacy_chats(home)["waiting"] == {}
    assert (folder / "manifest.json").stat().st_mtime_ns == made  # one per namespace, never made again


@pytest.mark.parametrize("fault", ["backup_no_space", "backup_failed", "an empty copy", "backup_busy", "killed"])
def test_a_backup_that_is_not_whole_settles_nothing(two_stores, monkeypatch, fault):
    from agent_runtime.old_chats import ChatNotAdopted, adopt_chat, adopt_legacy_chats
    from agent_runtime.old_chats import switch_backup
    from agent_runtime.vocabulary import hold_file_lock
    from persistence.sqlite.admin import _backup

    head, home, chats = two_stores
    before, folder = (_counts(head), _counts(home)), head / switch_backup.FOLDER
    copies, reason, entered = _backup._safe_copy_db, fault, []
    with pytest.MonkeyPatch.context() as patch:
        if fault == "backup_no_space":
            patch.setattr("shutil.disk_usage", lambda _path: types.SimpleNamespace(free=5))
        elif fault == "backup_failed":
            patch.setattr(_backup, "_safe_copy_db", lambda *_a, **_k: False)
        elif fault == "an empty copy":  # it opens and passes the integrity check
            def empty(source, target, **options):
                assert copies(source, target, **options)
                with sqlite3.connect(target) as db:
                    db.execute("DELETE FROM messages")
                return True
            patch.setattr(_backup, "_safe_copy_db", empty)
            reason = "backup_failed"
        elif fault == "backup_busy":
            patch.setattr(switch_backup, "_WAIT_S", 0.0)
            folder.parent.mkdir()
            held, done = threading.Event(), threading.Event()

            def hold():
                with hold_file_lock(folder.with_name(f"{folder.name}.lock"), timeout_seconds=0):
                    held.set()
                    done.wait(30)
            entered = [threading.Thread(target=hold)]
            entered[0].start()
            assert held.wait(10)
        elif fault == "killed":  # it left its folder with no manifest; the next caller starts over
            (folder / "agent-runtime").mkdir(parents=True)
            folder.with_name(f"{folder.name}.partial").mkdir()
            assert len(adopt_legacy_chats(home)["adopted"]) == 2 and (folder / "manifest.json").is_file()
            return
        answer = adopt_legacy_chats(home)
        assert (answer["adopted"], answer["waiting"], answer["left"]) == ([], {}, 3)
        assert answer["refused"]["reason"] == reason and ("needed" in answer["refused"]) is (fault == "backup_no_space")
        with pytest.raises(ChatNotAdopted) as refused:
            adopt_chat(home, chats[0])
        assert refused.value.reason == reason
        if entered:
            done.set()
            entered[0].join(10)
    assert (_counts(head), _counts(home)) == before and not (folder / "manifest.json").exists()
    assert len(adopt_legacy_chats(home)["adopted"]) == 2  # and the next call does it


#: What a chat's metadata may hold that lets no account read it, and whether the owner check can read it at all.
_NOBODYS = {"broken": ("{torn", False), "a list": ("[1]", False), "a word": ('"x"', False), "null": ("null", False),
            "no digest": ({"client_scope": "me"}, False), "a later part": ("{torn", False),
            "a monitor's": ({"lens_monitor_id": "m1"}, True), "an install's": ({"peer_install_id": "p1"}, True),
            "an old episode": ({"independent_conversation": True}, True)}


@pytest.mark.parametrize("place", ["head", "profile"])
def test_a_chat_that_does_not_read_stays_nobodys(two_stores, place):
    """In either store and in any part: no account lists, opens, searches or reads it, before or after its settling,
    and one whose metadata does not read is refused by name and left as it is."""
    from agent_runtime.old_chats import ChatNotAdopted, adopt_chat, adopt_legacy_chats
    from agent_runtime.chats.sessions.conversation_owner import ConversationOwnerError
    from agent_runtime.old_chats.legacy_adoption import _settle_before_opening
    from agent_runtime.chat_settings.persona_chat_session import persist_chat_model_override
    from agent_runtime.install_roots import ensure_install_identity, roots
    from agent_runtime.vocabulary import LENS_EPISODE_FINISH_REASON_PREFIX
    from persistence.core.errors import AuthorityRefusal
    from persistence_assembly import open_persistence, profile_scope
    from tests.fixtures.storage_seed import seed_session

    head, home, chats = two_stores
    store, seat = head if place == "head" else home, chats[0].removeprefix("persona_chat_").rpartition("_")[0]
    marked, chat_of, part_of = {}, {}, {}
    for number, (kind, (stored, _readable)) in enumerate(_NOBODYS.items(), 100):
        chat = chat_of[kind] = part_of[kind] = _old_chat(store, seat, number, persona="base")
        if kind == "a later part":
            part_of[kind] = f"{chat}_two"
            with open_persistence(profile_scope(home=store)) as db:
                db.sessions.end(chat, "compression")
                seed_session(db, part_of[kind], "agent_runtime_persona_chat", parent_session_id=chat, model_config={})
        if isinstance(stored, dict):
            stored = json.dumps({"persona_id": "base", "persona_instance_id": seat, "mission_chat_root_id": chat, **stored})
        marked[kind] = stored
    with closing(sqlite3.connect(store / "state.db")) as db, db:
        db.executemany("UPDATE sessions SET model_config=? WHERE id=?", [(marked[kind], part_of[kind]) for kind in marked])
        db.execute("UPDATE messages SET finish_reason=? WHERE session_id=? AND role='user'",
                   [f"{LENS_EPISODE_FINISH_REASON_PREFIX}e1", chat_of["an old episode"]])
    unread = {chat_of[kind]: kind for kind, (_stored, readable) in _NOBODYS.items() if not readable}

    def rows():
        with closing(sqlite3.connect(store / "state.db")) as db:
            return [db.execute("SELECT * FROM sessions WHERE id IN (?,?)", [chat, part_of[kind]]).fetchall()
                    for chat, kind in unread.items()]

    install = ensure_install_identity(roots.store_root()).install_id

    def nobody_reads():
        for account in (MINE, OTHER):
            listed = json.dumps(_call("runtime.operator.conversation.list", install_id=install, client_scope=account).get(
                "result", {}).get("conversations", []))
            for kind, chat in chat_of.items():
                assert chat not in listed or kind == "a later part", kind
                item = part_of[kind]
                for verb, more in (("persona.chat.get", {}), ("prompt_context.chat", {"persona_instance_id": seat})):
                    reply = _call(f"runtime.{verb}", session_id=item, client_scope=account, **more)
                    assert "error" in reply, (kind, verb, account, reply)

    before = rows()
    nobody_reads()
    for _ in range(2):
        answer = adopt_legacy_chats(home)
        assert answer["waiting"] == dict.fromkeys(unread, "chat_unreadable") and answer["left"] == len(unread)
        nobody_reads()
    assert set(adopt_legacy_chats(home)["adopted"]) == set()  # the others are there
    assert all(adopt_chat(home, other) for other in chats)
    assert rows() == before
    for chat, kind in unread.items():
        with pytest.raises(ChatNotAdopted, match="chat_unreadable"):
            adopt_chat(home, chat)
        for named in {chat, part_of[kind]}:
            with pytest.raises(AuthorityRefusal, match="chat_unreadable"):
                _settle_before_opening(types.SimpleNamespace(profile_id=home), named)
        with open_persistence(profile_scope(home=store)) as db, pytest.raises(ConversationOwnerError):
            persist_chat_model_override(session_db=db, session_id=part_of[kind], override={"model": "picked"})
    assert rows() == before


@pytest.mark.parametrize("record", ["agents/mika.json", "persona_instances/personainst_mika_1.json"])
def test_an_agent_record_that_does_not_read_holds_back_its_own_chats_alone(two_stores, record):
    from agent_runtime.agents import AgentStore, PersonaInstanceStore
    from agent_runtime.old_chats import ChatNotAdopted, adopt_chat, adopt_legacy_chats
    from agent_runtime.install_roots import roots
    from agent_runtime.vocabulary import AgentPersona

    head, home, chats = two_stores
    seat = PersonaInstanceStore().list_all()[0]
    AgentStore().save(AgentPersona(id="mika", display_name="Mika", role="agent", hermes_profile="mika"))
    PersonaInstanceStore().write(dataclasses.replace(seat, id="personainst_mika_1", persona_id="mika"))
    held = _old_chat(head, "personainst_mika_1", 9, persona="mika")
    (roots.store_root() / record).write_text("{torn", encoding="utf-8")
    assert adopt_legacy_chats(home) == {
        "adopted": [chats[1], chats[0]], "waiting": {held: "agent_unreadable"}, "left": 1}
    assert adopt_legacy_chats(home) == {"adopted": [], "waiting": {held: "agent_unreadable"}, "left": 1}
    with pytest.raises(ChatNotAdopted, match="agent_unreadable"):
        adopt_chat(home, held)


def test_the_newest_or_the_named_chats_are_settled_first(two_stores):
    from agent_runtime.old_chats import adopt_legacy_chats

    _head, home, chats = two_stores
    assert adopt_legacy_chats(home, limit=1) == {"adopted": [chats[1]], "waiting": {}, "left": 2}
    with pytest.MonkeyPatch.context() as patch:  # one that is named is looked up alone, however many there are
        patch.setattr("agent_runtime.old_chats.legacy_adoption._legacy_chats", None)
        assert adopt_legacy_chats(home, only=[chats[2]]) == {"adopted": [], "waiting": {}}
    assert adopt_legacy_chats(home)["adopted"] == [chats[0]]


@pytest.mark.timeout(60)  # a real gateway start
def test_what_waited_is_shown_until_it_was(persona_turns, older):  # noqa: F811
    """Messages the old engine queued and never sent, in a chat the switch moved: its account alone is answered them,
    and what was not shown is answered again."""
    from agent_runtime.old_chats import adopt_chat
    from agent_runtime.install_roots import roots
    from gateway.owner_identity import host_owner_subject
    from persistence.conversation.messages import NewMessage
    from persistence_assembly import open_persistence, profile_scope

    authority, _model, _persona = persona_turns
    head, (chat, _retired) = older
    with open_persistence(profile_scope(home=head)) as db:
        db.messages.append(chat, NewMessage(role="user", content="which one?", platform_message_id="asked"))
        db.messages.append(chat, NewMessage(role="assistant", content="I asked you"))
    store = roots.store_root()
    (store / "operator_files").mkdir(parents=True, exist_ok=True)
    (store / "operator_files" / "ab.name.json").write_text(json.dumps({"name": "plan.pdf"}), encoding="utf-8")
    (queue := store / "chat_root_send_queue" / roots.safe_path_token(chat)).mkdir(parents=True)
    for seq, (cmid, args) in enumerate({
        "one": {"message": "first", "requested_by": "gateway_device", "files": ["sha256:ab.pdf"],
                "course_credential": "never told", "surface_prompt": "never told"},
        "two": {"message": "second"}, "asked": {"message": "which one?"},  # its turn had begun
        "schedule-1": {"message": "daily", "requested_by": "schedule:daily"},
    }.items(), 1):  # as the old engine wrote them
        (queue / f"{hashlib.sha256(cmid.encode()).hexdigest()}.json").write_text(json.dumps({
            "schema_version": 1, "root_session_id": chat, "client_message_id": cmid, "seq": seq, "state": "queued",
            "attempts": 0, "args": args, **dict.fromkeys(("queued_at", "updated_at"), f"2026-12-01T10:00:0{seq}Z")}),
            encoding="utf-8")
    (torn := queue / "torn.json").write_text("{", encoding="utf-8")
    accepted = store / "mission_chat_steer" / torn.parent.name / "accepted"
    accepted.mkdir(parents=True)
    (accepted / "s.json").write_text(json.dumps(
        {"client_message_id": "s", "message": "also this", "accepted_at": 4102444800.0}), encoding="utf-8")
    journal = store / "mission_chat_turns" / f"x_{hashlib.sha256(chat.encode()).hexdigest()[:12]}.json"
    journal.parent.mkdir(exist_ok=True)
    journal.write_text(json.dumps({"asked": {"client_message_id": "asked", "auxiliary_result": {
        "clarify": {"question": "red or blue?", "choices": ["red", "blue"]}}}}), encoding="utf-8")
    assert adopt_chat(authority.home, chat)
    authority.identity = {"provider": "local", "user_id": host_owner_subject()}  # this computer's own Eternia

    async def ask(verb, scope=MINE, **more):
        rpc, _ = await authority.client()
        await rpc("session.resume", session_id=chat)
        return await rpc("plugin.eternia-harness.chat_owner." + verb, session_id=chat, client_scope=scope, **more)

    with pytest.raises(Exception, match="session_not_found"):
        authority.run(ask("waited", OTHER))
    told = authority.run(ask("waited"))
    assert [(item["id"], item["text"], item["attachments"]) for item in told["waited"]] == [
        ("one", "first", [{"name": "plan.pdf"}]), ("two", "second", []), ("s", "also this", [])]
    assert all(item["queued_at"] for item in told["waited"]) and "never told" not in json.dumps(told)
    assert told["others"] == [{"kind": "schedule", "ids": ["schedule-1"]}] and told["unreadable"] == ["file:torn.json"]
    assert told["question"] == {"id": "asked", "text": "red or blue?", "choices": ["red", "blue"]}

    for _ in range(2):  # the answer to the first call may be lost
        authority.run(ask("waited_shown", ids=["one", "s", "schedule-1", "file:torn.json", "asked"]))
    left = authority.run(ask("waited"))
    assert [item["id"] for item in left["waited"]] == ["two"]
    assert (left["others"], left["unreadable"], left["question"]) == ([], [], None)
    authority.run(ask("waited_shown", ids=["two"]))
    # Nothing waits in the chat any more, and nothing was deleted.
    assert not torn.parent.exists() and len(list((store / "chat_waited_shown" / torn.parent.name).iterdir())) == 7


def test_a_new_agents_chat_is_no_old_one(two_stores, monkeypatch):
    """The chat a placed agent starts with has nothing to bring over, so no page says it was held up; opening it by name
    settles it, and one with words in it is still brought over by the page."""
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.chats import persona_chat_root_lease
    from agent_runtime.old_chats.legacy_adoption import adopt_legacy_chats_rpc
    from persistence_assembly import open_persistence, profile_scope

    _head, home, _chats = two_stores
    monkeypatch.setenv("HERMES_HOME", str(home))
    assert len(adopt_legacy_chats_rpc({})["adopted"]) == 2
    new = _old_chat(home, PersonaInstanceStore().list_all()[0].id, 9, persona="base", turns=0)
    with persona_chat_root_lease(new):  # whoever holds it
        assert adopt_legacy_chats_rpc({}) == {"adopted": [], "waiting": {}, "left": 0}
    assert adopt_legacy_chats_rpc({"session_ids": [new]})["waiting"] == {}
    with open_persistence(profile_scope(home=home)) as db:
        assert db.sessions.get(new).model_config["old_engine_settled"] is True


@pytest.mark.parametrize("said", [True, False], ids=["settling", "not said yet"])
def test_a_chat_settled_by_its_opening_is_not_said_to_be_held_up(two_stores, monkeypatch, said):
    """The page that meets it counts it as still to do, without waiting for it."""
    from agent_runtime.chats import persona_chat_root_lease
    from agent_runtime.chats.sessions.persona_chat_continuity.lease import _lease_paths
    from agent_runtime.old_chats.legacy_adoption import adopt_legacy_chats_rpc

    _head, home, chats = two_stores
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setattr("agent_runtime.old_chats.legacy_adoption.time.sleep", lambda _s: pytest.fail("the page waited"))
    with persona_chat_root_lease(chats[0], observer_kind="adoption"):
        if not said:
            _lease_paths(chats[0])[1].unlink()
        assert adopt_legacy_chats_rpc({}) == {"adopted": [chats[1]], "waiting": {}, "left": 1}
    assert adopt_legacy_chats_rpc({}) == {"adopted": [chats[0]], "waiting": {}, "left": 0}


def test_a_page_of_old_chats_never_waits_for_a_running_one(two_stores, monkeypatch):
    """The page goes on to the chats behind it; opening the running one by name is refused soon."""
    from agent_runtime.chats import PersonaChatBusyError, persona_chat_root_lease
    from agent_runtime.old_chats import adopt_chat
    from agent_runtime.old_chats.legacy_adoption import adopt_legacy_chats_rpc

    _head, home, chats = two_stores
    monkeypatch.setenv("HERMES_HOME", str(home))
    with persona_chat_root_lease(chats[1]):
        waited = [0.0]  # what the calls themselves wait, on a clock that only their waiting moves
        monkeypatch.setattr("agent_runtime.old_chats.legacy_adoption.time", types.SimpleNamespace(
            monotonic=lambda: waited[0], sleep=lambda seconds: waited.append(waited.pop() + seconds)))
        # MUTATION: count the busy one and the page moves nothing.
        assert adopt_legacy_chats_rpc({"limit": 1}) == {
            "adopted": [chats[0]], "waiting": {chats[1]: "session_busy"}, "left": 2}
        with pytest.raises(PersonaChatBusyError):
            adopt_chat(home, chats[1])
        assert waited[0] < 2  # both calls together; a move that goes on is waited for five times as long
    assert adopt_legacy_chats_rpc({"limit": 1})["adopted"] == [chats[1]]
