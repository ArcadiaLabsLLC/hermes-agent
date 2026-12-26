"""``RT-STOPPED-REPLY-STORED-CHAT-DOES-NOT-SAY-STOPPED``: the stored chat still says a reply was stopped.

The console's own "You stopped this reply…" line belongs to the live turn and goes with the next send;
from then on the stored chat is the only record. Live 2026-11-12 (Eternia lane w1112b-turn3, hermes
223df1b465) it said nothing: the stopped turn's tail was the "Your request was not processed…" assistant
row, and a turn that holds a reply row reads as answered.

Real turns of the session owner, stopped while the model call waits; then the next message is sent and answered, and
the chat is opened again, here and as a phone gets it. Eternia reads a turn as stopped by its last row
(``gateway_history.dart``): the half reply marked ``interrupted``, or a row no transcript shows when nothing was written.

Killing mutations:
* the core closer (``_close_durable_failed_turn``) writes the failed-turn notice for a stopped turn again → red;
* ``agent/turn_api_call.py`` keeps a half reply without its ``interrupted`` mark → red.
"""

from __future__ import annotations

import io
import json
import threading
from types import SimpleNamespace

import pytest

from tests._downstream.load_wait import wait_for
from tests.agent_runtime.test_owner_running_calls import CANCEL, chat, desk, persona_turns, shared_owner  # noqa: F401  (fixtures)

pytestmark = pytest.mark.timeout(240)  # a real gateway start and its turns


@pytest.fixture
def held(persona_turns):  # noqa: F811
    """The scripted model holds each call ``when(body)`` says, after streaming ``partial``, until its client hangs up."""

    held = SimpleNamespace(when=lambda body: False, partial="", entered=threading.Event(), over=threading.Event())
    handler = persona_turns[1].server.RequestHandlerClass
    answer = handler.do_POST

    def do_POST(self):
        raw = self.rfile.read(int(self.headers["Content-Length"]))
        body = json.loads(raw)
        if not body.get("tools") or not held.when(body):
            self.rfile = io.BytesIO(raw)
            return answer(self)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        if held.partial:
            delta = {"index": 0, "delta": {"role": "assistant", "content": held.partial}, "finish_reason": None}
            self.wfile.write(f"data: {json.dumps({'id': 'c', 'model': 'm', 'choices': [delta]})}\n\n".encode())
            self.wfile.flush()
        held.entered.set()
        held.over.wait(60)

    handler.do_POST = do_POST
    yield held
    held.over.set()


@pytest.mark.parametrize(("own", "partial"), [(False, ""), (False, "The first half of the answer"), (True, "")],
                         ids=["nothing_written", "half_written", "a_reply_the_agent_began_itself"])
def test_a_stopped_reply_still_says_stopped_after_the_next_message(desk, held, own, partial):  # noqa: F811
    from agent_runtime.serve_process.gateway_view import device_result

    authority, session = desk.authority, desk.chat["session_id"]
    asked = "the-command-ended" if own else "Write me a long essay."
    held.partial = partial
    held.when = lambda body: asked in json.dumps(body["messages"][-1]) and body["messages"][-1]["role"] == "user"
    if own:  # a background command's end is a turn nobody sent
        authority.turn("go", session_id=session, before=lambda _s: desk.model.script.extend([
            {"tool": "terminal", "args": {"command": "sleep 1; echo the-command-end''ed", "background": True,
                                          "notify_on_complete": True}}, {"text": "started"}]))
    else:
        threading.Thread(target=authority.turn, args=(asked,), kwargs={"session_id": session}, daemon=True).start()
    assert held.entered.wait(60), "the turn never reached the model"
    [running] = desk.rows("chat_turn")
    assert desk.ask(CANCEL, desk.mine, work_id=running["work_id"])["result"]["owner_observed"] is True
    wait_for(lambda: not desk.rows("chat_turn"), 30)
    assert authority.turn("Thanks anyway.", session_id=session).outcome == "completed"

    async def opened():
        rpc, _ = await authority.client()
        return await rpc("session.resume", session_id=session)

    chat_now = authority.run(opened())
    for messages in (chat_now["messages"], device_result("session.resume", chat_now)["messages"]):
        # A phone reads that the command ended, never what it printed.
        at = next(i for i, m in enumerate(messages) if m["role"] == "user" and (
            m.get("display_kind") == "process_complete" if own else asked in m["content"]))
        last, following = messages[at + 1:at + 3]
        assert last["content"] == partial and last["role"] == "assistant", messages[at:]
        assert (last["display_metadata"]["interrupted"] is True) if partial else last["display_kind"] == "hidden"
        assert (following["role"], following["content"]) == ("user", "Thanks anyway.")
        assert "Your request was not processed" not in json.dumps(messages)
