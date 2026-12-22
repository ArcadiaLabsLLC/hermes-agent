"""What Eternia, an automation or a device sends is never run as a gateway command, whoever started the owner: real
authority turns, whose text upstream's own parser reads as ``/yolo``."""

from __future__ import annotations

import hashlib
import json

import pytest

from tests.agent_runtime.test_authority_turn_policy import persona_turns  # noqa: F401 (the fixture)

pytestmark = pytest.mark.timeout(180)  # a real gateway start and a turn per sender

_MAY = {"provider": "local", "capabilities": ["session:read", "session:submit", "session:control", "session:create"]}


def agents_chat(authority, seat):
    async def stamp(session_id):
        rpc, _ = await authority.client()
        await rpc("plugin.eternia-harness.chat_owner.stamp", session_id=session_id, persona_instance_id=seat,
                  client_scope=None)
    return stamp


def test_a_message_that_reads_as_a_command_reaches_the_model_and_changes_nothing(persona_turns, monkeypatch):  # noqa: F811
    from agent_runtime.install_roots import roots
    from approval.gate import is_session_yolo_enabled
    from gateway.owner_identity import host_owner_subject
    from tests.agent_runtime.persona_instance_mint import mint_instance

    authority, model, persona = persona_turns
    seat = mint_instance(persona).id
    monkeypatch.setenv("HERMES_LAUNCHER_SPAWNED", "1")
    record = roots.store_root() / "run_records" / (hashlib.sha256(b"sched:daily:1").hexdigest() + ".json")
    record.parent.mkdir(parents=True)
    record.write_text(json.dumps({"submission_id": "sched:daily:1"}), encoding="utf-8")
    owner, device = host_owner_subject(), 'auth:v1:["eternia-device","ns","phone"]'

    for sender, submission_id, text in ((owner, None, "/yolo"), (device, None, "/yolo"),
                                        (owner, "sched:daily:1", "/yolo"), (owner, None, "@file:notes.txt\n/yolo on")):
        asked = len(model.requests)
        authority.identity = {"user_id": sender, **_MAY}
        turn = authority.turn(text, submission_id=submission_id, before=agents_chat(authority, seat))
        assert turn.outcome == "completed"
        heard = [m["content"] for m in model.requests[asked]["messages"] if m["role"] == "user"][-1]
        assert text.splitlines()[-1] in heard
        assert not is_session_yolo_enabled(authority.held["authority"].sessions[turn.session_id].route)


def test_in_an_owner_a_terminal_started_only_a_person_at_hermes_runs_a_command(persona_turns):  # noqa: F811
    """``persona_turns`` runs the owner without the launcher's variable, as a terminal's ``hermes`` starts it."""
    from agent_runtime.install_roots import roots
    from approval.gate import is_session_yolo_enabled
    from gateway.owner_identity import host_owner_subject
    from tests.agent_runtime.persona_instance_mint import mint_instance

    authority, model, persona = persona_turns
    seat, owner = mint_instance(persona).id, host_owner_subject()
    records = roots.store_root() / "run_records"
    records.mkdir(parents=True)
    for lent in ("work:row", "sched:daily"):
        (records / f"{hashlib.sha256(lent.encode()).hexdigest()}.json").write_text(
            json.dumps({"submission_id": lent}), encoding="utf-8")

    def runs(sender=owner, **turn):
        authority.identity = {"user_id": sender, **_MAY}
        asked, turn = len(model.requests), authority.turn("/yolo", **turn)
        ran = is_session_yolo_enabled(authority.held["authority"].sessions[turn.session_id].route)
        assert ran is (len(model.requests) == asked), "a text is run or read, never both"
        return ran

    def automation(name):
        return {"id": name, "name": name, "is_bot": True}

    assert runs() is True  # the person's own plain chat keeps upstream's command
    assert runs(before=agents_chat(authority, seat), surface="cli") is True  # typed at a hermes terminal, in an agent's chat
    assert runs(before=agents_chat(authority, seat)) is False  # Eternia's composer: the terminal's own subject, in an agent's chat
    assert runs(submission_id="work:row", turn_author=automation("work:row")) is False
    assert runs(submission_id="sched:daily", turn_author=automation("schedule:daily")) is False
    assert runs(turn_author=automation("lens:monitor"), surface="cli") is False
    assert runs(turn_author=automation("agent:other")) is False
    assert runs('auth:v1:["eternia-device","ns","phone"]', surface="tui") is False


def test_a_chat_that_continues_an_agents_or_does_not_read_is_held():
    from types import SimpleNamespace as Row

    from agent_runtime.chats import chat_is_held

    rows = {"plain": {}, "agents": {"persona_id": "neko"}, "branch": {"_branched_from": "agents"},
            "later": {"_compressed_from": "branch"}, "own": {"_branched_from": "plain"}, "orphan": {"_branched_from": "gone"},
            "minted": {}, "minted later": {"_compressed_from": "minted"}}
    db = Row(sessions=Row(get=lambda key: None if key not in rows else Row(
        as_session_row=lambda: {"id": key, "model_config": rows[key],
                                "source": "agent_runtime_persona_chat" if key == "minted" else "gui"})))
    held = {key for key in (*rows, "missing") if chat_is_held(db, key)}
    assert held == {"agents", "branch", "later", "orphan", "missing", "minted", "minted later"}
