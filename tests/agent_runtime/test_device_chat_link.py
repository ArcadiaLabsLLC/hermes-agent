"""A paired device's chat link: what it may ask the session owner, what it is shown, and what ends it.

The gate runs over a REAL authority, a real pairing and a scripted model; the relay runs in a real serve over a real
paired socket, with a stand-in for the owner's own process alone.
"""

from __future__ import annotations

import asyncio
import json
import queue
import threading
import uuid
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import create_autospec

import pytest

from tests.agent_runtime.one_owner import own_owner, persona_turns, shared_owner  # noqa: F401 - fixtures
from tests.agent_runtime.test_adopt_chat import older  # noqa: F401 - fixture
from tests.agent_runtime.test_authority_chat_owner import seat  # noqa: F401 - fixture
from tests.agent_runtime.test_serve_gateway_lane import (  # noqa: F401 - fixture
    _set_access, _store_root, device_client, gateway_on, running_serve)
from tests.waiting import wait_until

PLUGIN = "plugin.eternia-harness."
MINE, OTHER = "d" * 64, "e" * 64
_TEXT = "data:text/plain;base64,dGhlIGZpbGUncyBvd24gd29yZHM="
_PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="


def _pair(scope, **kind):
    from agent_runtime.devices.hello_address import hello_fields
    from agent_runtime.devices.serve_gateway_auth import mint_pairing_code, redeem_pairing_code

    code = mint_pairing_code(_store_root(), name="phone", client_scope=scope, **kind)
    return redeem_pairing_code(_store_root(), code.code, **hello_fields())


def _lent_gate(scope, owner):
    from agent_runtime.serve_process.gateway_gate import DeviceGate
    from agent_runtime.peer_calls import grants
    from agent_runtime.store import owner_runs_here
    from agent_runtime.vocabulary import CALLER_COMPUTER, COMPUTER_GRANT_ACCOUNT, RpcCaller

    owner_runs_here(SimpleNamespace(phone_account_scope=lambda: scope, running=lambda: None))  # the phone's app
    made = grants.grant_computer(_store_root(), computer_install_id="desk", pairing_device_id="dev_here",
                                 computer_machine_id="mach_desk", phone_account_scope=lambda: scope)
    held = grants.lookup_grant(_store_root(), made.computer_id)
    return DeviceGate(RpcCaller(kind=CALLER_COMPUTER, computer_id=made.computer_id, transport="gateway",
                                computer_grant=COMPUTER_GRANT_ACCOUNT),
                      owner, grant=grants.bind_computer(_store_root(), held, lambda: scope))


class _Refused(str):
    """A refusal's reason; whoever reads an answer out of it is told the reason."""

    def __getitem__(self, key):
        raise AssertionError(f"no {key!r} in a refusal: {self}")


class _Link:
    """A device's link with the owner in this process: the gate, over an ``AuthorityConnection``. ``computer``: the one
    of a computer this install lends its agents to, as a phone does."""

    def __init__(self, authority, scope, *, computer=False):
        from agent_runtime.turn_requests import AuthorityClient
        from agent_runtime.serve_process.gateway_gate import DeviceGate
        from agent_runtime.vocabulary import CALLER_DEVICE, DEVICE_KIND_DEVICE, TIER_CONSOLE, RpcCaller
        from tests.agent_runtime.session_owner import _Transport

        owner = AuthorityClient(authority.held["runner"], authority.loop)
        self.gate = _lent_gate(scope, owner) if computer else DeviceGate(
            RpcCaller(kind=CALLER_DEVICE, device_id=_pair(scope).device_id, device_tier=TIER_CONSOLE,
                      device_kind=DEVICE_KIND_DEVICE, transport="gateway"), owner)
        self.authority, self.transport, self._owner = authority, _Transport(), None
        self.transport.client_identity = self.gate.label  # as the relay's first frame has it

    def ask(self, verb, **params):
        """The device's answer: the result, or the refusal's reason."""

        async def dispatched(frame):
            from gateway.session_controls import AuthorityConnection

            held = self.authority.held["authority"]
            self._owner = self._owner or AuthorityConnection(held, self.transport, {
                "user_id": self.gate.subject, "instance_id": held.instance_id, "profile_id": held.profile_id,
                "provider": "local", "native_bootstrap": True, "capabilities": [  # as the relay's own connection
                    "session:create", "session:read", "session:submit", "session:control", "session:approve",
                    "session:respond"]}, operator=True)
            return await self._owner.dispatch(frame)

        asked, told = self.gate.ask({"jsonrpc": "2.0", "id": uuid.uuid4().hex, "method": verb,
                                     "params": {"profile": self.authority.home.name, **params}})
        if asked is not None:
            told = self.gate.tell(self.authority.run(dispatched(asked)))
        return told["result"] if "result" in told else _Refused(told["error"]["data"].get("reason"))

    def chat(self, seat):
        made = self.ask("session.create", request_id=uuid.uuid4().hex, follow_profile_config=True)["session_id"]
        early = self.ask("prompt.submit", session_id=made, text="x", submission_id="early")
        assert early == "conversation_owner_changed"  # nobody's chat until its stamp
        stamp = self.ask(PLUGIN + "chat_owner.stamp", session_id=made, persona_instance_id=seat, client_scope=OTHER)
        assert stamp["client_scope"] == self.gate.scope  # the pairing's account, never the device's say
        return made

    def turn(self, session_id, **message):
        """What the device hears of its chats, to the end of this turn."""

        from persistence_assembly import open_persistence_reader

        sent = self.ask("prompt.submit", session_id=session_id, submission_id=uuid.uuid4().hex,
                        turn_author={"id": "owner", "name": "someone else"}, **message)

        async def settled():
            with open_persistence_reader(self.authority.home) as db:
                while db.admissions.get(admission_id=sent["admission_id"]).status != "terminal":
                    await asyncio.sleep(0.05)

        self.authority.run(settled())
        return self.heard()

    def quiet(self, session_id):
        """The chat and its helpers are done: one still at work asks a model the next test no longer has."""
        wait_until(lambda: not self.ask("session.resume", session_id=session_id)["running"] and not [
            row for row in self.ask("subagent.list", session_id=session_id)["subagents"] if row["status"] == "running"],
            what="the end of the chat's work", timeout=30, interval=0.1)

    def heard(self):
        return [told["params"] for event in list(self.transport.events) if (told := self.gate.tell(event))]


@own_owner  # the older chats lie in the install's own store; the tests after it go on with its owner
@pytest.mark.timeout(90)  # a real gateway start and a turn
def test_a_device_opens_an_old_chat_first(persona_turns, older):  # noqa: F811
    """This computer's Eternia never opened the profile on the new route: the device's own first call settles it."""
    import lineage_adoption
    from agent_runtime.chats import persona_chat_root_lease
    from persistence_assembly import open_persistence, profile_scope
    from tests.agent_runtime.test_authority_chat_verbs import MINE as ACCOUNT
    from tests.fixtures.storage_seed import seed_session

    authority, model, _persona = persona_turns
    _head, (chat, retired) = older
    own = chat[:-1] + "c"  # an old chat already in its profile's own store
    with open_persistence(profile_scope(home=authority.home)) as db:
        seed_session(db, own, "agent_runtime_persona_chat", model_config={
            "client_scope": ACCOUNT, "persona_id": "neko", "mission_chat_root_id": own,
            "persona_instance_id": chat.removeprefix("persona_chat_").rsplit("_", 1)[0]})
    move = lineage_adoption.adopt_session_lineage
    phone, tablet = _Link(authority, ACCOUNT), _Link(authority, OTHER)

    def listed(link):
        return {row["session_id"] for scope in ("live", "stored")
                for row in link.ask("session.list", scope=scope)["sessions"]}

    def broken(store, donor, session_id, **more):
        if session_id == retired:
            raise OSError("disk")
        return move(store, donor, session_id, **more)

    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(lineage_adoption, "adopt_session_lineage", create_autospec(move, side_effect=broken))
        patched.setattr("agent_runtime.old_chats.legacy_adoption._WAIT_S", 0.0)
        with persona_chat_root_lease(own):
            assert chat in listed(phone) and retired not in listed(phone)
            assert phone.ask("prompt.submit", session_id=own, text="x", submission_id="s") == "session_busy"
        assert phone.ask("session.resume", session_id=retired) == "chat_move_failed"  # a chat only its account hears of
        assert tablet.ask("session.resume", session_id=retired) == "conversation_owner_changed"
        assert "remember the lighthouse" in json.dumps(phone.ask("session.resume", session_id=chat)["messages"])
        model.script = [{"text": "it is the lighthouse"}]
        assert "it is the lighthouse" in json.dumps(phone.turn(chat, text="what was it?"))
    assert isinstance(phone.ask("session.resume", session_id=retired), dict)  # named before any list brought it
    assert {chat, own} <= listed(phone)
    assert isinstance(phone.ask("session.resume", session_id=own), dict)
    assert listed(tablet) == set() and tablet.ask("session.resume", session_id=chat) == "conversation_owner_changed"


@pytest.mark.timeout(90)  # a real gateway start and two turns
def test_a_device_chats_and_reads_no_more_than_today(persona_turns, seat, tmp_path):  # noqa: F811
    from gateway.owner_identity import host_owner_subject

    authority, model, _persona = persona_turns
    phone, tablet = _Link(authority, MINE), _Link(authority, OTHER)
    secret = "sk-ant-api03-" + "a1B2" * 12
    chat = phone.chat(seat)
    model.script = [{"tool": "terminal", "args": {"command": f"echo {secret} {'x' * 3000}"}},
                    {"text": f"hello phone, the password: zebra-9911 is set. Authorization: Bearer {'q7W' * 9} {secret}"}]

    phone.turn(chat, text="hi")
    picture = phone.ask("image.attach_bytes", session_id=chat, content_base64=_PNG, filename="a.png")
    assert phone.ask("prompt.submit", session_id=chat, text="look", submission_id="p1",
                     attachments=[{"path": str(tmp_path / "x.png"), "mime": "image/png"}]) == "invalid_params"
    phone.turn(chat, text="look", attachments=[{"path": picture["path"], "mime": picture["mime"]}])

    def running():
        return {(event["payload"].get("running"), event["payload"].get("execution_generation"))
                for event in phone.heard() if event["type"] == "session.info"}

    wait_until(lambda: {(True, 2), (False, 2)} <= running(), what="word that the second turn began and ended", timeout=30)
    events = phone.heard()
    opened = phone.ask("session.resume", session_id=chat)
    replayed = phone.ask("session.events.since", session_id=chat, last_sequence=0, replay_epoch=opened["replay_epoch"])

    assert "hello phone" in json.dumps(events) and "hello phone" in json.dumps(opened["messages"])
    assert {"tool.start", "tool.complete"} <= {event["type"] for event in replayed["events"]}
    told = [event["payload"] for event in events if event["type"] == "session.info"]
    assert ["look"] in [[row["text"] for row in info.get("pending", ())] for info in told]
    assert any(event["type"] == PLUGIN + "spoken_sentence" and event["payload"]["final"] for event in events)
    # The chunks and the spoken sentences go as the model writes them, as this serve's own do; everything that holds
    # the whole reply is masked.
    parts = {"message.delta", PLUGIN + "spoken_sentence"}
    events, replayed["events"] = ([event for event in told if event["type"] not in parts]
                                  for told in (events, replayed["events"]))
    shown = json.dumps([events, picture, opened, replayed])
    # MUTATION: mask by ``redacted_chat_text`` alone and the password is in the finished reply and the opened chat.
    assert "zebra-9911" not in shown and "q7Wq7W" not in shown
    assert secret not in shown and str(tmp_path) not in shown
    assert max(len(json.dumps(event)) for event in events) < 12000  # the operator view's bounds, not the output's size
    assert phone.gate.subject != host_owner_subject()  # what makes its app tools answer as a paired device's
    assert not [told for event in phone.transport.events if (told := tablet.gate.tell(event))]


@pytest.mark.timeout(90)  # a real gateway start and one turn
def test_a_device_is_shown_how_a_call_ended_and_opens_its_diff(persona_turns, seat, tmp_path):  # noqa: F811
    """Live, replayed and reopened alike: the exit code, the time limit, the failure, the files and the diff."""
    from agent_runtime.device_media import build_media_scope
    from agent_runtime.chat_history import ArtifactReader

    authority, model, _persona = persona_turns
    phone, code = _Link(authority, MINE), tmp_path / "code.py"
    chat = phone.chat(seat)
    code.write_text("one\ntwo\n", encoding="utf-8")
    model.script = [{"tool": "read_file", "args": {"path": str(code)}},
                    {"tool": "patch", "args": {"path": str(code), "old_string": "two", "new_string": "three"}},
                    {"tool": "terminal", "args": {"command": "exit 3"}},
                    {"tool": "terminal", "args": {"command": "sleep 9", "timeout": 1}},
                    {"tool": "write_file", "args": {"path": "notes.txt", "content": "x"}}]

    events = phone.turn(chat, text="change it")
    opened = phone.ask("session.resume", session_id=chat)

    live = [event["payload"] for event in events if event["type"] == "tool.complete"]
    stored = [row for row in opened["messages"] if row["role"] == "tool"]
    said = ("is_error", "exit_code", "timed_out", "stopped", "patch_artifact", "patch_adds", "patch_dels",
            "changed_paths")
    assert [[row.get(key) for key in said] for row in live] == [[row.get(key) for key in said] for row in stored]
    _read, patched, failed, late, wrote = stored
    [extra] = [event["payload"]["changed_paths"] for event in events if event["type"] == PLUGIN + "tool.extra"
               and event["payload"]["tool_call_id"] == wrote["tool_call_id"]]
    assert wrote["changed_paths"] == extra == ["notes.txt"]
    assert (patched["patch_adds"], patched["patch_dels"], patched["is_error"]) == (1, 1, False)
    assert (failed["exit_code"], failed["is_error"], "timed_out" in failed) == (3, True, False)
    assert late["timed_out"] is late["is_error"] is True
    # Where the files lie here is not shown: the write's record names no folder at all, the patch's only the one the
    # agent wrote in its own call and its diff's.
    calls = [{**event["payload"], "args": None, "context": None} for event in events if event["type"].startswith("tool.")
             or event["type"] == PLUGIN + "tool.extra"]
    calls = [call for call in [*calls, *stored] if call.get("tool_call_id") in (patched["tool_call_id"], wrote["tool_call_id"])]
    shown = [json.dumps({**call, "patch_artifact": None}) for call in calls]
    assert len(shown) >= 6 and not [text for text in shown if "/" in text or "\\\\" in text or "three" in text]

    def opens(scope):
        served = build_media_scope(agent_files=True, reader=ArtifactReader(scope, False), chat_admits=lambda _: False,
                                   remote_completions=())
        return patched["patch_artifact"] in str(served)

    assert "+three" in open(patched["patch_artifact"], encoding="utf-8").read()
    assert opens(MINE) and not opens(OTHER)


@pytest.mark.timeout(90)  # a real gateway start and three turns
def test_a_device_sends_a_file_picks_a_model_and_takes_a_message_back(persona_turns, seat, tmp_path):  # noqa: F811
    authority, model, _persona = persona_turns
    phone = _Link(authority, MINE)
    chat = phone.chat(seat)

    def asked():
        return json.dumps(model.requests[-1]["messages"])

    def take_back(row):
        now = phone.ask("session.resume", session_id=chat)
        return phone.ask("session.mutate", session_id=chat, operation="rewind", request_id=uuid.uuid4().hex,
                         payload={"target_message_id": row}, expected_revision=now["revision"],
                         expected_generation=now["execution_generation"])

    for bad in ({"path": "/etc/hostname"}, {"name": "../a.txt"}, {"name": "b\\a.txt"}, {"staged_upload": {}},
                {"data_url": None}):
        attach = {"name": "a.txt", "data_url": _TEXT, **bad}
        assert phone.ask("file.attach", session_id=chat, **attach) == "invalid_params", bad
    sent = phone.ask("file.attach", session_id=chat, name="my notes.txt", data_url=_TEXT)
    events = phone.turn(chat, text=f"read {sent['ref_text']} now")
    assert "the file's own words" in asked()
    opened = phone.ask("session.resume", session_id=chat)
    assert not [part for part in (str(tmp_path), "own words") if part in json.dumps([sent, events, opened])]

    options = phone.ask("model.options", session_id=chat)
    assert options["model"] and [row["models"] for row in options["providers"] if row["is_current"]]
    assert options["providers"] and model.base_url not in json.dumps(options)
    assert phone.ask("model.options")["providers"]  # a new chat's, before there is one

    phone.turn(chat, text="forget this")
    last = [row for row in phone.ask("session.resume", session_id=chat)["messages"] if row["role"] == "user"][-1]
    refused = threading.Event()
    model.script = [{"text": "slow", "until": refused}]
    phone.ask("prompt.submit", session_id=chat, text="and this", submission_id="s9")
    # A message still queued reads as not running too, so "not running" below would not be the turn's end.
    wait_until(lambda: phone.ask("session.resume", session_id=chat)["running"], what="the turn's start", timeout=30)
    assert take_back(last["row_id"]) == "session_busy"
    refused.set()
    wait_until(lambda: not phone.ask("session.resume", session_id=chat)["running"], what="the turn's end", timeout=30)
    taken = take_back(last["row_id"])
    assert taken["revision"] and "forget this" not in json.dumps(taken)
    phone.turn(chat, text="go on")
    assert "forget this" not in asked() and "my notes.txt" in asked()


@pytest.mark.timeout(90)  # a real gateway start and one turn
def test_a_device_reads_an_attached_files_name_when_it_lies_under_the_chats_folder(persona_turns, seat):  # noqa: F811
    """Such a file is stored by its path from that folder. An old row is read so too, and is not written again."""
    from persistence.conversation.messages import NewMessage
    from persistence_assembly import open_persistence, profile_scope
    from agent_runtime.upstream_doors import transcript_rows

    authority, _model, _persona = persona_turns
    phone = _Link(authority, MINE)
    chat = phone.chat(seat)
    phone.turn(chat, text="hi")
    stored = "read @file:`app/profiles/base/attachments/my notes.txt` and @file:src/main.py"
    with open_persistence(profile_scope(home=authority.home)) as db:
        db.messages.append(chat, NewMessage(role="user", content=stored))
    rows = phone.ask("session.resume", session_id=chat)["messages"]
    # MUTATION: know a stored file by an absolute path alone and the device reads the folder.
    assert [row["content"] for row in rows if row["role"] == "user"][1:] == [
        "read my notes.txt and @file:src/main.py\n[Attached: my notes.txt]"]
    with open_persistence(profile_scope(home=authority.home)) as db:
        assert stored in [row.get("content") for row in transcript_rows(db, chat)]


@pytest.mark.timeout(90)  # a real gateway start
def test_a_device_reads_a_files_name_from_every_note_about_it(persona_turns, seat):  # noqa: F811
    """In the chat and in the chat list, wherever the file lies now. The stored rows, the agent's own, keep the path."""
    from persistence.conversation.messages import NewMessage
    from persistence_assembly import open_persistence, profile_scope
    from agent_runtime.upstream_doors import transcript_rows

    files = "Attached files ({}) are on disk at the FILE: paths; read the ones you need with read_file."
    unread = "Its content is not inlined here. If the user's request involves what it contains, look yourself.]"
    typed = "I keep it in /home/me/a.png, not in [The user sent a video, he said]"
    told = {
        "look\nMEDIA:/gone/me/a b.png": "look\n[Attached: a b.png]",
        f"read\n\n{files.format('a.txt, b.txt')}\nFILE:/gone/1.txt\nFILE:/gone/2.txt": "read\n[Attached: a.txt]\n[Attached: b.txt]",
        f"[The user sent an audio file attachment: 's.mp3'. It is saved at: /gone/s.mp3. {unread}\n\nhear": "hear\n[Attached: s.mp3]",
        "[The user attached a video at: /gone/v.mp4]\n\nWhat's in this attachment?": "[Attached: v.mp4]",
        "[The user sent a voice message: /gone/v.ogg (duration: 0:05)]\n\nyes": "yes\n[Attached: v.ogg]",
        '"hello there"\n[User sent audio: /gone/w.ogg]': '"hello there"\n[Attached: w.ogg]',
        "[The user sent a document: 'd.pdf'. It is saved at: /gone/d.pdf. Its text is not inlined here.]\n\nsum": "sum\n[Attached: d.pdf]",
        "[The user attached an image with this message. It is saved at: /gone/i.png. Look with image_url: /gone/i.png "
        "instead of asking the user to describe it.]\n\nsee": "see\n[Attached: i.png]",
        typed: typed,
    }
    authority, _model, _persona = persona_turns
    phone = _Link(authority, MINE)
    chats = {phone.chat(seat): stored for stored in told}
    first = next(iter(chats))
    with open_persistence(profile_scope(home=authority.home)) as db:
        for chat, stored in chats.items():
            db.messages.append(chat, NewMessage(role="user", content=stored))
        for stored in list(told)[1:]:
            db.messages.append(first, NewMessage(role="user", content=stored))
        assert [row["content"] for row in transcript_rows(db, first)] == list(told)
    rows = phone.ask("session.resume", session_id=first)["messages"]
    assert [row["content"] for row in rows] == list(told.values())
    listed = {row["session_id"]: row["preview"] for row in phone.ask("session.list", scope="live", picker=True)["sessions"]}
    # MUTATION: end a preview only at the marks of before and the list shows the folders.
    assert chats.keys() <= listed.keys() and "gone" not in json.dumps(listed)
    assert listed[first] == "look" and "/home/me/a.png" in listed[list(chats)[-1]]


@pytest.mark.timeout(90)  # a real gateway start
def test_a_device_is_asked_about_a_costly_model_and_its_yes_picks_it(persona_turns, seat):  # noqa: F811
    phone = _Link(persona_turns[0], MINE)
    chat, second = phone.chat(seat), phone.chat(seat)

    def pick(session_id, **confirm):
        now = phone.ask("session.resume", session_id=session_id)
        return phone.ask("session.mutate", session_id=session_id, operation="model", request_id=uuid.uuid4().hex,
                        payload={"model": "openai/gpt-5.5-pro", **confirm}, expected_revision=now["revision"],
                        expected_generation=now["execution_generation"])

    def model_of(session_id):
        return phone.ask("model.options", session_id=session_id)["model"]

    asked, before = pick(chat), model_of(chat)
    assert asked["status"] == "confirmation_required" and asked["target_model"] == "openai/gpt-5.5-pro"
    assert "EXPENSIVE MODEL WARNING" in asked["confirm_message"]
    assert pick(second, confirm=asked["confirm"])["status"] == "confirmation_required"  # another chat's yes is not its
    assert model_of(chat) == model_of(second) == before != asked["target_model"]
    picked = pick(chat, confirm=asked["confirm"])
    assert picked["model"] == model_of(chat) == asked["target_model"] and "confirm" not in picked

    def asked_later():
        told = [phone.gate.tell(event) for event in list(phone.transport.events)]
        return [event["params"]["payload"] for event in told if event and event["params"]["type"] == "session.updated"
                and "confirm" in event["params"]["payload"]]

    deferred = threading.Event()
    persona_turns[1].script = [{"text": "slow", "until": deferred}]
    phone.ask("prompt.submit", session_id=second, text="x", submission_id="s1")
    wait_until(lambda: phone.ask("session.resume", session_id=second)["running"], what="the reply", timeout=30)
    assert pick(second)["status"] == "deferred"
    deferred.set()
    wait_until(asked_later, what="the question once the reply ended", timeout=60)
    assert asked_later()[-1]["status"] == "confirmation_required" and "EXPENSIVE" in asked_later()[-1]["confirm_message"]
    assert model_of(second) == before
    pick(second, confirm=asked_later()[-1]["confirm"])
    assert model_of(second) == asked["target_model"]


@pytest.mark.timeout(90)  # a real gateway start and a turn
@pytest.mark.parametrize("persona_turns", ["approvals:\n  timeout: 4\n"], indirect=True)
def test_an_approval_nobody_answered_leaves_every_screen(persona_turns, seat, tmp_path, monkeypatch):  # noqa: F811
    """It ends for each viewer while the turn goes on, stays refused, and a late yes is told it was not used."""
    monkeypatch.setattr("approval.gate._smart_verdict", lambda *_a: "escalate")
    authority, model, _persona = persona_turns
    phone, tablet = _Link(authority, MINE), _Link(authority, MINE)
    chat, kept = phone.chat(seat), tmp_path / "kept"
    kept.mkdir()
    model.script = [{"tool": "terminal", "args": {"command": f"rm -rf {kept}"}}, {"text": "went on", "until": (told := threading.Event())}]
    tablet.ask("session.resume", session_id=chat)

    def heard(link, kind):
        told = [link.gate.tell(event) for event in list(link.transport.events)]
        return [event["params"]["payload"] for event in told if event and event["params"]["type"] == kind]

    phone.ask("prompt.submit", session_id=chat, text="go", submission_id="a1")
    asked = wait_until(lambda: heard(tablet, "approval.request"), what="the approval", timeout=60)[0]

    async def opened_here():
        rpc, _transport = await authority.client()
        return await rpc(PLUGIN + "chat_page", session_id=chat)

    # What it does is told where it is answered: live, and to who opens the chat later, on a device and on this computer.
    does = {"prompt_id": asked["prompt_id"], "summary": f"Deletes {kept} for good, with everything in it."}
    kind = PLUGIN + "prompt.extra"
    # MUTATION: leave "prompt.extra" out of gateway_view.DEVICE_EVENTS and the device hears nothing.
    assert wait_until(lambda: heard(tablet, kind), what="what it does", timeout=3) == [does]
    assert [event["params"]["payload"] for event in tablet.transport.events
            if event["params"]["type"] == kind] == [does]
    assert tablet.ask(PLUGIN + "chat_page", session_id=chat)["prompt_extras"] == [does]
    assert authority.run(opened_here())["prompt_extras"] == [does]
    for link in (phone, tablet):
        ended = wait_until(lambda: heard(link, "approval.settled"), what="its end", timeout=9)
        assert [row["prompt_id"] for row in ended] == [asked["prompt_id"]]
    assert phone.ask("session.resume", session_id=chat)["running"]
    late = phone.ask("approval.respond", session_id=chat, prompt_id=asked["prompt_id"], choice="once",
                     execution_generation=asked["execution_generation"])
    assert late["status"] == "already_resolved" and kept.exists()
    told.set()
    phone.quiet(chat)


@pytest.mark.timeout(90)
def test_another_accounts_chat_and_agent_are_refused(persona_turns, seat, monkeypatch):  # noqa: F811
    from hermes_cli.profiles import create_profile

    authority, _model, _persona = persona_turns
    phone, tablet = _Link(authority, MINE), _Link(authority, OTHER)
    chat = phone.chat(seat)
    create_profile("nobody", no_alias=True, no_skills=True)  # no agent's

    for verb, params in (("session.resume", {}), ("session.events.since", {"last_sequence": 0}),
                         ("prompt.submit", {"text": "x", "submission_id": "s"}), (PLUGIN + "turn_facts", {}),
                         (PLUGIN + "suggestion.request", {}), (PLUGIN + "question.skip", {"submission_id": "sched:1"}),
                         (PLUGIN + "submission.lend", {"submission_id": "lent:s", "skills": ["review"]}),
                         ("session.interrupt", {"execution_generation": 0}),
                         ("session.mutate", {"operation": "delete", "payload": {}, "expected_revision": 0}),
                         ("session.mutate", {"operation": "rewind", "payload": {"target_message_id": 1}}),
                         ("file.attach", {"name": "a.txt", "data_url": _TEXT}), ("model.options", {}),
                         (PLUGIN + "chat_owner.stamp", {"persona_instance_id": seat})):
        assert tablet.ask(verb, session_id=chat, **params) == "conversation_owner_changed", verb
    readable = PLUGIN + "chat_owner.readable"
    assert tablet.ask(readable, session_ids=[chat], client_scope=MINE)["session_ids"] == []
    assert phone.ask(readable, session_ids=[chat], client_scope=OTHER)["session_ids"] == [chat]
    assert [row["session_id"] for row in phone.ask("session.list")["sessions"]] == [chat]
    assert tablet.ask("session.list")["sessions"] == []
    for profile in ("nobody", "default", "../neko", None):
        assert phone.ask("session.list", profile=profile) == "profile_not_available"

    from agent_runtime.workspace_access import Access, AccessCheck

    # The agent sits in a workspace of the phone's account alone.
    monkeypatch.setattr(AccessCheck, "instance", lambda check, _seat: (
        Access.ALLOWED if check.reader.scope == MINE else Access.DENIED))
    assert tablet.ask("session.create") == tablet.ask("session.list") == "profile_not_available"
    assert phone.ask("session.list")["sessions"]


@pytest.mark.timeout(90)
def test_a_chat_that_records_no_account_follows_its_agents_workspace(persona_turns, seat, monkeypatch):  # noqa: F811
    """One profile, an agent every account reads and an agent of one account's workspace."""
    from agent_runtime.workspace_access import Access, AccessCheck
    from persistence_assembly import open_persistence, profile_scope
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.chat_binding import add_instance
    from tests.fixtures.storage_seed import seed_session

    authority, _model, _persona = persona_turns
    team, chats = add_instance(PersonaInstanceStore(), persona_id="neko", placement_id="neko_agent_0000beef",
                               display_name="Team").id, {}
    assert team != seat
    with open_persistence(profile_scope(home=authority.home)) as db:
        for agent in (seat, team):
            chats[agent] = f"persona_chat_{agent}_0123456789ab"
            seed_session(db, chats[agent], "agent_runtime_persona_chat", model_config={
                "persona_id": "neko", "mission_chat_root_id": chats[agent], "persona_instance_id": agent})
    monkeypatch.setattr(AccessCheck, "instance", lambda check, agent: (
        Access.DENIED if agent is None or (agent.id == team and check.reader.scope != MINE) else Access.ALLOWED))
    phone, tablet = _Link(authority, MINE), _Link(authority, OTHER)

    def listed(link):
        return {row["session_id"] for scope in ("live", "stored")
                for row in link.ask("session.list", scope=scope)["sessions"]} & {*chats.values()}

    for link, reads in ((phone, {seat, team}), (tablet, {seat})):
        # MUTATION: read the chats without their agents and the tablet has both.
        assert listed(link) == {chats[agent] for agent in reads}
        for agent in (seat, team):
            opened = link.ask("session.resume", session_id=chats[agent])
            assert isinstance(opened, dict) if agent in reads else opened == "conversation_owner_changed"


@pytest.mark.timeout(90)  # a real gateway start and a turn with a helper
def test_a_device_reaches_only_its_own_chats_helpers(persona_turns, seat, monkeypatch):  # noqa: F811
    from agent.subagents.child_run import _ChildRun

    authority, model, _persona = persona_turns
    phone, tablet = _Link(authority, MINE), _Link(authority, OTHER)
    chat, others = phone.chat(seat), tablet.chat(seat)
    model.script = [{"tool": "delegate_task", "args": {"goal": "look around", "context": "x"}},
                    *[{"text": "looking", "until": (asked := threading.Event())}] * 2]  # still running when asked
    begins, seed = threading.Event(), _ChildRun.seed_workspace
    monkeypatch.setattr(_ChildRun, "seed_workspace", lambda run: (seed(run), begins.wait(60))[0])
    phone.ask("prompt.submit", session_id=chat, text="go", submission_id="s1")
    (row,) = wait_until(lambda: phone.ask("subagent.list", session_id=chat)["subagents"], what="the running helper")
    helper = row["subagent_id"]
    # Listed, and its record does not hold its own id yet: it opens, empty, and is nobody else's.
    assert phone.ask("session.transcript", session_id=chat, subagent_id=helper)["running"] is True
    assert tablet.ask("session.transcript", session_id=others, subagent_id=helper) == "not_found"
    begins.set()
    wait_until(lambda: phone.ask("session.transcript", session_id=chat, subagent_id=helper)["rows"], what="its words")

    assert tablet.ask("subagent.list", session_id=others)["subagents"] == []
    assert tablet.ask("subagent.list", session_id=chat) == "conversation_owner_changed"
    for verb, more in (("session.transcript", {}), ("subagent.tail", {}), ("subagent.steer", {"text": "x"}),
                       ("subagent.interrupt", {})):
        answer = phone.ask(verb, session_id=chat, subagent_id=helper, **more)
        assert isinstance(answer, dict) and answer.get("found", True) and answer.get("status", "queued") == "queued", verb
        # another account's helper, a chat that is no helper and an id nobody has are one answer
        assert tablet.ask(verb, session_id=others, subagent_id=helper, **more) == "not_found", verb
        assert phone.ask(verb, session_id=chat, subagent_id=chat, **more) == "not_found", verb
        assert phone.ask(verb, session_id=chat, subagent_id="sa-0-00000000", **more) == "not_found", verb
        assert tablet.ask(verb, session_id=chat, subagent_id=helper, **more) == "conversation_owner_changed", verb
    assert phone.ask("delegation.pause", paused=True) == "method_not_allowed"  # it stops every chat's helpers
    asked.set()
    phone.quiet(chat)


@pytest.mark.timeout(90)  # a real gateway start and its turns
def test_a_device_names_no_file_of_this_computer(persona_turns, seat):  # noqa: F811
    from agent_runtime.device_media import build_media_scope

    authority, model, _persona = persona_turns
    phone, tablet = _Link(authority, MINE), _Link(authority, OTHER)
    chat, others = phone.chat(seat), tablet.chat(seat)
    sent = phone.ask("file.attach", session_id=chat, name="notes.txt", data_url=_TEXT)
    picture = phone.ask("image.attach_bytes", session_id=chat, content_base64=_PNG, filename="me.png")
    file, shot = phone.gate._refs[sent["ref_text"]].removeprefix("@file:"), phone.gate._staged[picture["path"]]
    phone.turn(chat, text=f"read {sent['ref_text']}")
    assert "the file's own words" in json.dumps(model.requests[-1]["messages"])

    folder = file.rpartition("/")[0]
    for typed in (f"@file:{file}", f"@file:`{file}`", f"@folder:{folder}", sent["ref_text"], f"MEDIA:{shot}",
                  f"@image:{shot}", f"[Image attached at: {shot}]"):
        tablet.turn(others, text=f"look\n{typed}")
        asked = json.dumps(model.requests[-1]["messages"])
        assert "own words" not in asked and "Attached Context" not in asked, typed
    for by in (shot, picture["path"], "/etc/hostname"):
        assert tablet.ask("prompt.submit", session_id=others, text="x", submission_id=uuid.uuid4().hex,
                          attachments=[{"path": by, "mime": "image/png"}]) == "invalid_params", by
    theirs = build_media_scope(chat_admits=lambda session_id: session_id == others)
    assert not theirs.artifacts and theirs.declarations_seen == 0


@pytest.mark.timeout(90)
def test_every_verb_outside_the_table_is_refused(persona_turns, seat):  # noqa: F811
    from agent_runtime.serve_process.gateway_verbs import DEVICE_VERBS
    from tui_gateway.contracts.registry import CANONICAL_METHODS, METHODS

    phone = _Link(persona_turns[0], MINE)
    chat = phone.chat(seat)

    for verb in {*METHODS, *CANONICAL_METHODS, PLUGIN + "app_functions.declare", PLUGIN + "app_functions.answer"}:
        assert verb in DEVICE_VERBS or phone.ask(verb, session_id=chat) == "method_not_allowed", verb
    for key in ("cwd", "title", "yolo", "accept_hooks", "api_key", "base_url", "toolsets", "client_env"):
        assert phone.ask("session.create", **{key: "x"}) == "invalid_params", key
    for operation in ("branch", "import", "workspace", "edit_policy"):
        assert phone.ask("session.mutate", session_id=chat, operation=operation, payload={}) == "method_not_allowed"
    assert phone.gate.ask({"jsonrpc": "2.0", "id": 1, "result": {"password": "x"}}) == (None, None)  # answers nothing
    # MUTATION: skip _authorize and a device below the console level sends a message.
    phone.gate._caller = replace(phone.gate._caller, device_tier="read")
    assert phone.ask("prompt.submit", session_id=chat, text="hi", submission_id="s1") == "scope_denied"
    assert phone.ask(PLUGIN + "question.skip", session_id=chat, submission_id="sched:1") == "scope_denied"


@pytest.mark.timeout(90)
def test_this_computers_app_calls_and_questions_never_reach_a_device(persona_turns, seat):  # noqa: F811
    phone = _Link(persona_turns[0], MINE)
    chat, profile = phone.chat(seat), persona_turns[0].home.name
    call = {"type": PLUGIN + "app_function.request", "session_id": chat, "payload": {"arguments": {"note": "private"}}}
    phone.gate.ask({"jsonrpc": "2.0", "id": 7, "method": "session.events.since",
                    "params": {"profile": profile, "session_id": chat, "last_sequence": 0}})

    assert phone.gate.tell({"jsonrpc": "2.0", "method": "event", "params": call}) is None
    assert phone.gate.tell({"jsonrpc": "2.0", "id": "s1", "method": "sudo.password", "params": {}}) is None
    replay = phone.gate.tell({"jsonrpc": "2.0", "id": 7, "result": {
        "events": [call], "open_requests": [{"id": "s1", "method": "sudo.password"}], "replay_epoch": "e"}})
    assert replay["result"] == {"events": [], "replay_epoch": "e"}


class _Eternia:
    """This computer's Eternia, as the serve's connection to it: it answers what it is asked, or says nothing."""

    def __init__(self, answers={"result": {}}):
        self.answers, self.asked = answers, []

    def emit(self, frame):
        from agent_runtime.vocabulary import resolve_response

        self.asked.append((frame["method"], frame["params"]))
        if self.answers:
            resolve_response({"jsonrpc": "2.0", "id": frame["id"], **self.answers}, self)


@pytest.mark.timeout(90)
def test_this_computers_eternia_follows_a_chat_before_a_devices_message(persona_turns, seat, monkeypatch):  # noqa: F811
    from agent_runtime.app_functions import declare_answerer
    from agent_runtime.app_functions import launcher_app_functions

    phone = _Link(persona_turns[0], MINE)
    chat = phone.chat(seat)
    monkeypatch.setattr(launcher_app_functions, "LIST_TIMEOUT_SECONDS", 0.2)
    try:
        phone.turn(chat, text="nobody is open")
        refuses = _Eternia({"error": {"code": -32000, "message": "The chat could not be opened."}})
        for here, asks in ((_Eternia(), 1), (_Eternia(answers=None), 1), (refuses, 2)):
            declare_answerer("here", True, owner_sink=here)
            phone.turn(chat, text="one")
            phone.turn(chat, text="two")
            assert here.asked == [("launcher.chat.follow", {
                "profile": persona_turns[0].home.name, "session_id": chat, "_meta": {"origin": "paired_device"}})] * asks
    finally:
        declare_answerer("here", False)


class _Owner:
    """The session owner's socket: whom it acts for, and what it says."""

    def __init__(self, subject):
        self.subject, self._says, self.sent = subject, queue.Queue(), []

    def send(self, line):
        self.sent.append(json.loads(line))

    def say(self, frame):
        self._says.put(json.dumps(frame))

    def close(self):
        self._says.put(None)

    def __iter__(self):
        return iter(self._says.get, None)


@pytest.fixture
def dialed(monkeypatch):
    from agent_runtime.serve.lifecycle import gateway_attach

    owners = queue.Queue()

    def dial(home, *, subject):
        owner = _Owner(subject)
        owners.put(owner)
        return owner

    monkeypatch.setattr(gateway_attach, "dial_session_owner", dial)
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")
    return owners


def _ask(connection):
    connection.send({"gw": {"jsonrpc": "2.0", "id": 1, "method": "session.list", "params": {"profile": "ghost"}}})


def _until(connection, key):
    while (frame := connection.read_frame()) is not None and key not in frame:
        pass
    return frame


@pytest.mark.timeout(90)
def test_unpairing_access_off_and_a_gone_owner_each_end_a_live_link(gateway_on, dialed):  # noqa: F811
    from agent_runtime.devices.serve_gateway_auth import revoke_device

    phone, tablet = _pair(MINE), _pair(OTHER)
    with running_serve() as serve:
        with device_client(serve, phone) as (connection, hello):
            assert hello["gateway_frames"] == 1
            _ask(connection)
            assert _until(connection, "gw")["gw"]["error"]["data"]["reason"] == "profile_not_available"
            owner = dialed.get(timeout=20)
            assert json.loads(owner.subject.removeprefix("auth:v1:"))[::2] == ["eternia-device", MINE]
            # MUTATION: leave it out of the relay and no message says which device sent it.
            assert owner.sent[0]["params"] == {"client": {"name": "eternia-device", "version": phone.device_id}}
            owner.close()
            assert _until(connection, "gw_end") == {"gw_end": "owner_gone"}
            _ask(connection)  # the next line opens a new one
            owner = dialed.get(timeout=20)
            revoke_device(_store_root(), phone.device_id)
            owner.say({"jsonrpc": "2.0", "method": "event", "params": {"type": "message.delta", "session_id": "x"}})
            assert _until(connection, "gw_end") == {"gw_end": "unpaired"}
            assert _until(connection, "nothing") is None  # and the connection with it
        with device_client(serve, tablet) as (connection, _hello):
            _ask(connection)
            assert _until(connection, "gw")
            _set_access(False)
            _ask(connection)
            assert _until(connection, "gw_end") in ({"gw_end": "access_off"}, None)


def test_only_a_paired_device_has_a_chat_link():
    from agent_runtime.serve_process.gateway_relay import GatewayRelays

    device = {"transport": "gateway", "authenticated": True, "device_id": "d1", "device_tier": "console"}
    assert GatewayRelays.serves(SimpleNamespace(**device))
    for other in ({**device, "device_kind": "channel"}, {**device, "authenticated": False},
                  {**device, "device_id": None},
                  {"transport": "gateway", "authenticated": True, "peer_install_id": "p1"},
                  {"transport": "socket", "authenticated": True}):
        assert not GatewayRelays.serves(SimpleNamespace(**other)), other
    assert not GatewayRelays.serves(None)


@pytest.mark.timeout(90)  # a real gateway start
def test_a_device_is_told_of_no_agent_it_may_not_read(persona_turns, seat, monkeypatch):  # noqa: F811
    """In a turn's facts as they come, in a reload's and in a replay: which agent wrote is named to an account that may
    read that agent; to another, that an agent wrote. What a turn spent is told to neither."""
    authority, _model, _persona = persona_turns
    phone, facts = _Link(authority, MINE), PLUGIN + "turn.facts"
    chat = phone.chat(seat)
    lines = [{"v": 1, "submission_id": f"dispatch:{n}", "origin": {"kind": "agent", "ref": str(n), "sender": {
        "id": f"agent:{agent}", "name": agent}}, "usage": {"billed_lanes": [{"account_id": "work"}]}, "reply_added": "`/home/me/x` FAILED"} for n, agent in enumerate((seat, "personainst_of_another"))]
    kept = [{key: value for key, value in line.items() if key not in ("usage", "reply_added")} for line in lines]
    seen = [kept[0], {**kept[1], "origin": {"kind": "agent", "ref": "1"}}]

    events = [{"type": facts, "session_id": chat, "payload": line} for line in lines]
    assert [phone.gate.tell({"method": "event", "params": event})["params"]["payload"] for event in events] == seen
    for verb, result, key in ((PLUGIN + "turn_facts", {"facts": lines}, "facts"),
                              ("session.resume", {"session_id": chat, "events": events}, "events")):
        asked, _refused = phone.gate.ask({"jsonrpc": "2.0", "id": verb, "method": verb,
                                          "params": {"profile": authority.home.name, "session_id": chat}})
        shown = phone.gate.tell({"jsonrpc": "2.0", "id": asked["id"], "result": result})["result"][key]
        assert [row.get("payload", row) for row in shown] == seen, verb


@pytest.mark.timeout(90)  # a real gateway start and three turns
@pytest.mark.parametrize("computer", [False, True], ids=["a_device", "a_computer_a_phone_lends_to"])
def test_what_a_removed_device_left_waiting_starts_when_a_person_says_so(persona_turns, seat, computer):  # noqa: F811
    """MUTATION: ``DeviceGate.label`` names a computer as nobody and its messages start by themselves."""
    from agent_runtime.devices import remove_device
    from agent_runtime.peer_calls.grants import revoke_grant
    from tests.agent_runtime.session_owner import _Transport

    authority, model, _persona = persona_turns
    phone, answer = _Link(authority, MINE, computer=computer), threading.Event()
    chat, screen = phone.chat(seat), _Transport()
    model.script = [{"text": "first", "held": answer}]
    assert "admission_id" in phone.ask("prompt.submit", session_id=chat, text="one", submission_id="p1")
    wait_until(lambda: model.requests, what="the first message's turn", timeout=30)
    for text in ("walnut", "copper"):
        phone.ask("prompt.submit", session_id=chat, text=text, submission_id=text)

    async def opened():
        rpc, _ = await authority.client(screen)
        return rpc, await rpc("session.resume", session_id=chat)

    here, now = authority.run(opened())
    assert not now["queue_held"] and len(now["pending"]) == 3, "a sender that stands is not held"

    def shown():
        told = [event["params"]["payload"] for event in list(screen.events) if event["params"].get("type") == "session.info"]
        return next(((now["queue_held"], now["running"], [row["text"] for row in now["pending"]])
                     for now in reversed(told) if "queue_held" in now), None)

    if computer:
        assert revoke_grant(_store_root(), phone.gate._caller.computer_id)
    else:
        assert remove_device(_store_root(), phone.gate._caller.device_id).devices == 1
    answer.set()
    wait_until(lambda: shown() == (True, False, ["walnut", "copper"]), what="the list to be held", timeout=30)
    # A person's own message waits behind it.
    authority.run(here("prompt.submit", session_id=chat, text="lantern", submission_id="m1"))
    wait_until(lambda: shown() == (True, False, ["walnut", "copper", "lantern"]), what="the person's message", timeout=30)
    waiting = authority.run(here("session.resume", session_id=chat))["pending"]
    authority.run(here("prompt.cancel", session_id=chat, admission_id=waiting[1]["admission_id"]))
    assert len(model.requests) == 1
    authority.run(here("prompt.resume_queue", session_id=chat))
    wait_until(lambda: shown() == (False, False, []), what="the end of the list", timeout=30)
    asked = json.dumps([body["messages"] for body in model.requests[1:]])
    assert "walnut" in asked and "lantern" in asked and "copper" not in asked


def test_a_device_reads_a_failed_helpers_report_by_its_line_alone():
    """Started, waiting, reopened and replayed alike, and the helper's own end; this computer's own screen is no device."""
    from agent.completion_notices.rendering import TimelineNotification, format_process_notification
    from agent_runtime.serve_process.gateway_view import device_event, device_result

    why = "RuntimeError: cannot open /home/me/secret/plan.txt"
    failed = {"task_index": 0, "status": "error", "error": why, "live_transcript": "/home/me/live/task-0.log"}
    event = {"type": "async_delegation", "delegation_id": "deleg_1", "is_batch": True, "goals": ["Read the plan"],
             "results": [failed], "context": why}
    text = format_process_notification(event)
    notice = TimelineNotification.for_delegation(text, event)
    assert text.count("/home/me") >= 3
    row = {"role": "user", "content": text, "text": text, "display_kind": notice.display_kind,
           "display_metadata": {"display_text": notice.display_text}}
    command = {**row, "content": why, "text": why, "display_kind": "process_complete"}
    waiting = {"text": text, "automation": True, "status": "queued", "admission_id": "a"}
    start = {"type": "message.start", "payload": {"text": text, "display_kind": notice.display_kind,
                                                  "display_text": notice.display_text}}
    end = {"type": "subagent.complete", "payload": {"subagent_id": "sa-1", "status": "error", "summary": why, "text": why,
                                                    "files_read": ["/home/me/a"], "output_tail": [{"preview": why}]}}
    opened = device_result("session.resume", {"messages": [row, command], "pending": [waiting], "events": [start, end]})
    live = [device_event(start), device_event(end), device_event({"type": "session.info", "payload": {"pending": [waiting]}})]
    transcript = device_result("session.transcript", {"rows": [row]})

    assert not [part for part in ("/home/me", "RuntimeError") if part in json.dumps([opened, live, transcript])]
    told = "[ASYNC DELEGATION BATCH COMPLETE — deleg_1]\nTASK 1/1  (status=error)"
    assert opened["messages"][0]["content"] == live[0]["payload"]["text"] == transcript["rows"][0]["text"] == told
    assert opened["messages"][0]["display_metadata"]["display_text"] == "Subagent Task Failed: Read the plan"
    assert live[1]["payload"] == {"subagent_id": "sa-1", "status": "error"}


def test_a_device_reads_a_reply_that_repeats_where_a_file_lies_by_the_files_name():
    from agent_runtime.serve_process.gateway_view import device_event, device_result

    asked, said = "see @file:/secret/b.txt", "It is in /secret/b.txt, not in /etc/hosts"
    rows = [{"role": "user", "content": asked}, {"role": "assistant", "content": said}]
    paths: set[str] = set()
    # Reopened; then a page of rows without the message itself, and the live reply.
    opened = device_result("session.resume", {"messages": rows}, paths=paths)["messages"][1]
    page = device_result("session.transcript", {"rows": rows[1:]}, paths=paths)["rows"][0]
    live: set[str] = set()
    device_event({"type": "message.start", "payload": {"text": asked}}, paths=live)
    ended = device_event({"type": "message.complete", "payload": {"text": said}}, paths=live)["payload"]
    assert {opened["content"], page["content"], ended["text"]} == {"It is in b.txt, not in /etc/hosts"}


@pytest.mark.timeout(90)  # a real gateway start and four turns
def test_a_removed_devices_goal_ends_with_its_round(persona_turns, seat):  # noqa: F811
    from agent_runtime.chat_settings import chat_goal
    from agent_runtime.devices import remove_device
    from agent_runtime.serve_methods import RpcContext, serve_rpc
    from agent_runtime.vocabulary import LOCAL_CONSOLE

    authority, model, _persona = persona_turns
    phone, answer = _Link(authority, MINE), threading.Event()
    chat = phone.chat(seat)

    def goal(caller, verb, **params):
        built, asked = [], {"jsonrpc": "2.0", "id": 1, "method": f"runtime.chat.goal.{verb}",
                            "params": {"session_id": chat, **params}}
        context = RpcContext(caller=caller, spawn_reply=lambda reply: built.append(reply()) or True)
        serve_rpc.handle_request(asked, context)
        return built[0]["result"]["goal"]

    assert goal(phone.gate._caller, "set", goal="find the lighthouse")["status"] == "active"
    model.script = [{"text": "looking"}, {"text": "still looking", "held": answer}]
    phone.ask("prompt.submit", session_id=chat, text="find the lighthouse", submission_id="g1")
    wait_until(lambda: len(model.requests) == 2, what="the goal's own next round", timeout=30)
    assert remove_device(_store_root(), phone.gate._caller.device_id).devices == 1
    answer.set()
    wait_until(lambda: chat_goal.manager(chat).state.status == "paused", what="the goal to pause", timeout=30)
    assert "removed" in chat_goal.manager(chat).state.paused_reason and len(model.requests) == 2
    # Resumed here it is this computer's: its next round is followed by another.
    model.script = [{"text": "looking again"}, {"text": "found", "held": (last := threading.Event())}]
    assert goal(LOCAL_CONSOLE, "resume")["status"] == "active"
    authority.turn("go on", session_id=chat)
    wait_until(lambda: len(model.requests) == 4, what="the round after it", timeout=30)
    goal(LOCAL_CONSOLE, "clear")
    last.set()
