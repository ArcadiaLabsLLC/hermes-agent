"""A message in the old chat of an agent copy that was removed runs nothing, whoever sent it: the copy's folder and its own
skill list went with it, so the turn wrote in this computer's home folder (seen 2026-12-22). The chat still opens, and
goes on once it is moved to a copy that is there. An agent's bare name is no removed copy (test_old_chat_on_a_bare_name)."""

import json
import threading
import uuid

import pytest

from agent_runtime import rpc_methods  # noqa: F401 - registers the methods
from tests._downstream.load_wait import wait_for
from tests.agent_runtime.test_authority_chat_owner import seat  # noqa: F401 (the fixture)
from tests.agent_runtime.session_owner import persona_turns  # noqa: F401 (the fixture)
from tests.agent_runtime.test_chat_owner_move import MINE, MOVE, STAMP, _copies


@pytest.mark.timeout(90)  # a real gateway start and its turns
def test_a_removed_copys_chat_runs_nothing(persona_turns, seat, monkeypatch):  # noqa: F811
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.agents.locations import persona_instance_path
    from agent_runtime.turn_requests import AuthorityClient
    from agent_runtime.turn_requests import submit_lent_run
    from gateway.owner_identity import host_owner_subject

    authority, model, _persona = persona_turns
    authority.identity = {"provider": "local", "user_id": host_owner_subject()}
    store, gone, second = _copies(seat, "gone", "second")

    async def stamp(session_id):
        rpc, _ = await authority.client()
        await rpc(STAMP, session_id=session_id, persona_instance_id=gone, client_scope=MINE)

    async def ask(method, **params):
        rpc, _ = await authority.client()
        opened = await rpc("session.resume", session_id=chat)
        return opened if method == "session.resume" else await rpc(method, session_id=chat, **params)

    def ended(admission_id):
        return wait_for(lambda: (told := authority.run(ask("prompt.receipt", admission_id=admission_id)))["status"]
                        == "terminal" and told, 60)["outcome"]

    def refused(turn, code="retired_persona_instance"):
        [facts] = [event["payload"] for event in turn.events if event.get("type") == "plugin.eternia-harness.turn.facts"]
        assert turn.outcome == "failed" and [notice["code"] for notice in facts["notices"]] == [code]

    release = threading.Event()
    model.script = [{"text": "hello there"}, {"text": "a long answer", "held": release}]
    chat = authority.turn("hello", before=stamp).session_id
    authority.run(ask("prompt.submit", text="write a lot", submission_id=uuid.uuid4().hex))
    wait_for(lambda: len(model.requests) == 2, 30)
    waiting = authority.run(ask("prompt.submit", text="SENT-BEFORE", submission_id=uuid.uuid4().hex))
    with monkeypatch.context() as removed:  # a copy is not removed while it replies; the message waited all the same
        removed.setattr(PersonaInstanceStore, "turn_in_flight", lambda *_a, **_k: False)
        store.retire(gone, reason="test")
    release.set()
    assert ended(waiting["admission_id"]) == "failed"
    refused(authority.turn("SENT-AFTER", session_id=chat))
    client = AuthorityClient(authority.held["runner"], authority.loop)
    answer = client.submit(authority.home, chat, "AN-ANSWER", subject=host_owner_subject(), submission_id="delivery:1",
                           turn_author=None)
    run = submit_lent_run(client, authority.home, chat, "A-SCHEDULE", subject=host_owner_subject(), submission_id="sched:1",
                          turn_author={"id": "schedule", "name": "Schedule"})
    assert [ended(sent["admission_id"]) for sent in (answer, run)] == ["failed", "failed"]
    assert len(model.requests) == 2

    # The chat opens, and nothing written in it is lost.
    shown = json.dumps(authority.run(ask("session.resume"))["messages"])
    assert [words for words in ("hello there", "SENT-BEFORE", "SENT-AFTER", "AN-ANSWER", "A-SCHEDULE") if words not in shown] == []

    model.script = []
    authority.run(ask(MOVE, persona_instance_id=second, client_scope=MINE))
    assert authority.turn("go on", session_id=chat).outcome == "completed" and len(model.requests) == 3
    persona_instance_path(second).write_text("{", encoding="utf-8")
    refused(authority.turn("and now", session_id=chat), "agent_unreadable")
    assert len(model.requests) == 3
