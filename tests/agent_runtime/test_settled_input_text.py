"""A message whose turn has ended keeps no secret its sender typed, and is still the same message to everyone who asks."""

import asyncio
import base64
import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests._downstream.load_wait import async_wait_for
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.test_authority_turn_requester import _owner
from tests.agent_runtime.test_device_chat_link import _PNG

pytestmark = pytest.mark.timeout(240)


def _key(letters):
    return "sk-ant-api03-" + letters * 12


def _rows(home, sql="SELECT request_id, status, outcome, payload_json FROM session_admissions ORDER BY seq", *params):
    with sqlite3.connect(home / "state.db") as db:
        return db.execute(sql, params).fetchall()


def _kept(home, submission_id):
    return json.loads(next(row[3] for row in _rows(home) if row[0] == submission_id))["text"]


def _gone(home, key):
    """The text is masked just after the reply was shown."""
    return any(key not in str(_rows(home)) or time.sleep(0.05) for _ in range(100))


def test_a_typed_key_does_not_outlive_its_turn(persona_turns):
    authority, model, _persona = persona_turns
    authority.identity = _owner()
    key, said = _key("tY9P"), f"use {_key('tY9P')} for the upload"

    first = authority.turn(said, submission_id="one")
    # MUTATION: skip mask_settled_inputs() in the plugin's register and the key stays in state.db for good.
    assert _gone(authority.home, key)
    kept = _kept(authority.home, "one")
    assert kept.startswith("use ") and kept.endswith(" for the upload")

    async def again(text, **refused):
        rpc, _ = await authority.client()
        await rpc("session.resume", session_id=first.session_id)
        return await rpc("prompt.submit", session_id=first.session_id, text=text, submission_id="one", **refused)

    asked = len(model.requests)
    assert authority.run(again(said))["status"] == "terminal"  # sent twice, it is known for the same message
    assert authority.run(again("something else", refused=True))["message"] == "admission_conflict"
    assert len(model.requests) == asked
    assert authority.turn("next", session_id=first.session_id).outcome == "completed"
    assert key not in str(model.requests[-1]) and kept in str(model.requests[-1])  # nor does the model read it again

    async def answer_again():  # as Eternia does: the chat goes back to before the message, which is sent once more
        rpc, _ = await authority.client()
        chat = await rpc("session.resume", session_id=first.session_id)
        shown = next(row for row in chat["messages"] if row["role"] == "user")
        await rpc("session.mutate", session_id=first.session_id, request_id="back", operation="rewind",
                  expected_revision=chat["revision"], expected_generation=chat["execution_generation"],
                  payload={"target_message_id": shown["row_id"]})
        return shown.get("text") or shown["content"]

    shown = authority.run(answer_again())
    assert key not in shown and shown.endswith(" for the upload")
    assert authority.turn(shown, session_id=first.session_id, submission_id="two").outcome == "completed"
    assert "for the upload" in str(model.requests[-1]["messages"]) and "next" not in str(model.requests[-1]["messages"][1:])

    authority.close()
    assert not [path for path in authority.home.rglob("*") if path.is_file() and key.encode() in path.read_bytes()]


def test_a_message_with_a_picture_loses_the_key_and_keeps_the_picture(persona_turns):
    authority, model, _persona = persona_turns
    authority.identity = _owner()
    picture = authority.home / "cache" / "images" / "look.png"
    picture.parent.mkdir(parents=True, exist_ok=True)
    picture.write_bytes(base64.b64decode(_PNG))
    key = _key("sT7u")

    first = authority.turn(f"look with {key}", submission_id="seen", attachments=[{"path": str(picture), "mime": "image/png"}])
    assert first.outcome == "completed" and _gone(authority.home, key)
    held = json.loads(_rows(authority.home)[0][3])["attachments_v1"]["media"]
    assert authority.turn("and now?", session_id=first.session_id).outcome == "completed"
    said = str(model.requests[-1]["messages"])
    assert held and all(Path(one["path"]).name in said for one in held)  # the next turn can still open it


def test_a_waiting_message_is_kept_as_typed_until_it_ended(persona_turns):
    authority, model, _persona = persona_turns
    authority.identity = _owner()
    release, seen = threading.Event(), {}
    model.script = [{"text": "slow", "held": release}]

    async def beside_a_running_turn():
        rpc, _ = await authority.client()
        chat = (await rpc("session.create", request_id=uuid.uuid4().hex, cwd=str(authority.home), source="gui",
                          follow_profile_config=True))["session_id"]
        sent = {}
        for name, letters in (("runs", "aB1c"), ("steers", "pQ6r"), ("waits", "dE2f"), ("cancelled", "gH3i")):
            sent[name] = (await rpc("prompt.submit", session_id=chat, text=f"{name} {_key(letters)} end",
                                    submission_id=name))["admission_id"]
            await async_wait_for(lambda: model.requests, 30, what="the first one's turn")
        await rpc("prompt.steer_queued", session_id=chat, admission_id=sent["steers"])
        await rpc("prompt.cancel", session_id=chat, admission_id=sent["cancelled"])
        await async_wait_for(lambda: _key("gH3i") not in _kept(authority.home, "cancelled"), what="the cancelled one's mask")
        seen.update({name: _kept(authority.home, name) for name in sent})
        seen["steering"] = [row[1:3] for row in _rows(authority.home) if row[0] == "steers"]
        release.set()
        for _ in range(400):
            await asyncio.sleep(0.05)
            if all(row[1] == "terminal" for row in _rows(authority.home)):
                return

    authority.run(beside_a_running_turn())
    assert (_key("aB1c") in seen["runs"], _key("dE2f") in seen["waits"], _key("gH3i") in seen["cancelled"]) == (True, True, False)
    # Handed to a turn that ended without taking it, it went back in the queue: masked before, it would run so.
    assert seen["steering"] == [("terminal", "steering")] and _key("pQ6r") in seen["steers"]
    assert all(name in str(model.requests[-1]["messages"]) for name in ("steers", "waits"))
    assert _gone(authority.home, _key("pQ6r"))
    assert _gone(authority.home, _key("dE2f")) and _gone(authority.home, _key("aB1c"))


def test_an_owners_start_masks_what_the_last_one_left(persona_turns):
    from gateway import session_unattended_unknown as start
    from gateway.session_persistence import authority_persistence

    authority, _model, _persona = persona_turns
    authority.identity = _owner()
    first = authority.turn("hello", submission_id="ended")
    authority.turn("hello", session_id=first.session_id, submission_id="lost")
    ended, lost = f"ended {_key('jK4l')}", f"lost {_key('mN5o')}"
    with sqlite3.connect(authority.home / "state.db") as db:
        for name, text, stands in (("ended", ended, "status = 'terminal'"), ("lost", lost, "status = 'unknown', outcome = NULL")):
            db.execute(f"UPDATE session_admissions SET {stands}, payload_json = json_set(payload_json, '$.text', ?) "
                       "WHERE request_id = ?", (text, name))
    owner = authority.held["authority"]

    # What every start calls once it knows which turns were lost, before any chat runs.
    start.settle_recovered_unattended(authority_persistence(owner), owner.epoch)
    # MUTATION: leave out _mask_what_was_left and the ended one keeps its key.
    assert _key("jK4l") not in _kept(authority.home, "ended")
    # MUTATION: make _ENDED always true and the lost one is masked while it can still be answered for.
    assert _kept(authority.home, "lost") == lost  # nobody said yet what becomes of it

    async def give_up():
        rpc, _ = await authority.client()
        await rpc("session.resume", session_id=first.session_id)
        admission, generation = _rows(authority.home, "SELECT admission_id, generation FROM session_admissions "
                                                      "WHERE request_id = 'lost'")[0]
        await rpc("prompt.resolve_unknown", session_id=first.session_id, admission_id=admission,
                  execution_generation=generation)

    authority.run(give_up())
    assert _gone(authority.home, _key("mN5o"))


def test_the_next_owner_masks_as_it_starts(persona_turns):
    from gateway.config import GatewayConfig
    from gateway.session import SessionStore
    from gateway.session_authority import initialize_session_authority
    from hermes_constants import reset_hermes_home_override, set_hermes_home_override

    authority, _model, _persona = persona_turns
    authority.identity = _owner()
    authority.turn("hello", submission_id="ended")
    authority.close()
    with sqlite3.connect(authority.home / "state.db") as db:
        db.execute("UPDATE session_admissions SET payload_json = json_set(payload_json, '$.text', ?)", (f"left {_key('vW8x')}",))

    at = set_hermes_home_override(authority.home)
    store = SessionStore(authority.home / "sessions", GatewayConfig())
    runner = SimpleNamespace(session_store=store, _session_db=store.persistence, adapters={}, _draining=False,
                             _cached_agent_for=lambda route: None, _adapter_for_source=lambda source: None)
    try:  # upstream's own start of an owner, which looks the step up when it gets there
        asyncio.run(initialize_session_authority(runner, profile_id=str(authority.home), instance_id="next", register=False))
    finally:
        store.close_all_db_handles()
        reset_hermes_home_override(at)
    # MUTATION: leave settle_recovered_unattended as upstream's and the key stays.
    kept = _kept(authority.home, "ended")
    assert kept.startswith("left ") and _key("vW8x") not in kept


def test_upstream_still_calls_the_two_steps_the_masking_hangs_on():
    """Masking wraps them where they stand, so each has to be there, looked up when it is called, and called."""
    import inspect

    from agent_runtime.plugin_doors.harness import mask_settled_inputs
    from gateway import session_authority, session_ingress_media, session_settlement_recovery, session_unattended_unknown

    mask_settled_inputs()
    # MUTATION: rename either in upstream's file, or import it at a caller's top, and this goes red.
    assert session_ingress_media.release_admission_media.masks_the_text
    assert session_unattended_unknown.settle_recovered_unattended.__wrapped__
    for caller, step in ((session_authority, "release_admission_media"), (session_settlement_recovery, "release_admission_media"),
                         (session_authority, "settle_recovered_unattended")):
        assert step not in vars(caller) and inspect.getsource(caller).count(step) > 1  # the import and the call
