"""What an asking agent is told of a request that did not end in an ordinary reply, on the session owner."""

from __future__ import annotations

import json
import threading

import pytest

from agent_runtime.chat_turn import AuthorityClient

from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.test_agent_messages_on_the_session_owner import MINE, _Script, _send, _serve, two  # noqa: F401
from tests.agent_runtime.test_authority_client import _answered, start_owner  # noqa: F401 (the fixture)

pytestmark = pytest.mark.timeout(240)


class _Endings(_Script):
    """What Mika's model does in the turn of each request, by the words that asked; its last step again and again. Every
    request runs at once: each is answered on a thread of its own, which holds what it was asked and what it says."""

    def __init__(self, model, turns):
        super().__init__(model)
        self.turns, self.here, self.waits = {words: list(steps) for words, steps in turns.items()}, threading.local(), []
        here = self.here

        class _Asked(list):
            def append(self, body):
                here.body = body
                super().append(body)

        class _Answers(model.server.RequestHandlerClass):
            def _send(self, mime, payload):
                step = getattr(here, "step", {})
                if "refused" in step:
                    payload = json.dumps({"error": {"message": step["refused"]}}).encode()
                    self.send_response(401)
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                else:
                    super()._send(mime, payload.replace(b'"stop"', json.dumps(step.get("finish", "stop")).encode()))

        model.requests, model.server.RequestHandlerClass = _Asked(), _Answers

    def pop(self, at):
        messages = self.here.body["messages"]
        told = [json.dumps(m["content"]) for m in messages if m["role"] == "user"]
        steps = next((steps for each in reversed(told) if "ask Mika" not in each and "You dispatched" not in each
                      for words, steps in self.turns.items() if words in each), None)
        if steps is None:
            last = json.dumps(messages[-1])
            step = next((step for words, step in self.says if words in last), {"text": "done"})
        else:
            step = steps.pop(0) if len(steps) > 1 else steps[0]
        self.here.step = step
        if "sleep" in step:
            self.waits.append(step)
        return step


LOOK = {"tool": "terminal", "args": {"command": "echo hi"}}
CUT = {"text": "", "finish": "length"}
KEY = "sk-ant-api03-" + "tY9P" * 12
REFUSED = {"refused": f"bad key {KEY} in /home/ada/.config/keys/auth.json"}
NO_FINAL = "[no final reply; their last message this turn:] "
#: What Mika's turn does -> how it is told: its state, her own words, and what the asking agent reads of the ending.
ENDINGS = {
    "say nothing": ([{"text": ""}], "completed", "", "No reply text"),
    "only look": ([LOOK, {"text": ""}], "completed", "", "No reply text"),
    "be stopped": ([{**LOOK, "text": "Looking now."}, {"sleep": 30, "text": "late"}], "cancelled",
                   f"{NO_FINAL}Looking now.", "the request was stopped before it replied"),
    "be refused": ([REFUSED], "error", "", "…/auth.json. Asking the same again fails the same way."),
    "be filtered": ([{"text": "", "finish": "content_filter"}], "error", "", "content_filter"),
    "write on": ([{**CUT, "text": "part of it "}], "error", "part of it part of it", "cut off at a limit of their model"),
    "think on": ([CUT], "error", "", "cut off at a limit of their model"),
    "find some": ([{**LOOK, "text": "Three so far."}, CUT], "error", f"{NO_FINAL}Three so far.",
                  "cut off at a limit of their model"),
    "go on and on": ([LOOK], "completed", "I reached the iteration limit", "limit of steps before the work was finished"),
}


def test_a_request_that_got_no_reply_says_so_and_why(start_owner, two):  # noqa: F811
    from agent_runtime.running_work import agent_chat_dispatch, in_flight_requests, request_of

    start_owner()
    script, _chat, tell, homes = two
    script = _Endings(script.model, {words: ENDINGS[words][0] for words in ENDINGS})
    askers = {words: AuthorityClient().create_chat(homes["neko"], "personainst_neko_1", title=words, request_id=words,
                                                   client_scope=MINE) for words in ENDINGS}
    for words, asker in askers.items():
        script.on(f"ask Mika to {words}", **_send(message=words, new_session=True))
        _answered(lambda: tell("neko", asker, f"ask Mika to {words}", words))
    _serve(lambda: script.waits, script)
    [stopped] = [request for each in in_flight_requests() if "be stopped" in json.dumps(request := request_of(each))]
    agent_chat_dispatch.request_cancel(stopped["dispatch_id"])
    for words, (_steps, state, own, why) in ENDINGS.items():
        [told] = _serve(lambda: [body["messages"][-1]["content"] for body in script.heard("BACKGROUND DISPATCH COMPLETE")
                                 if f"What you asked them:\n{words}\n" in body["messages"][-1]["content"]], script, 120)
        assert f"Status: {state}\n" in told and own in told and why in told, (words, told)
        # Upstream's advice to the person at the chat is not the asking agent's, nor is a key or a folder of Mika's.
        kept_back = ("continue`", "/model", "/reasoning", "/new", "hermes ", KEY, "/home/ada", "Operation interrupted")
        assert not [each for each in kept_back if each in told], (words, told)


def test_the_words_told_are_this_turns_own():
    """Rows as an unfinished turn's result holds them; the whole chat's when it was compressed meanwhile."""
    from agent_runtime.agent_requests.ending import result_of_turn

    def told(*rows, **turn):
        return result_of_turn("failed", {"failed": True, "failure_reason": "truncated", "messages": list(rows), **turn})["reply"]

    said, asked = {"role": "assistant", "content": "Three so far."}, {"role": "user", "content": "go on"}
    empty, tool = {"role": "assistant", "content": ""}, {"role": "tool", "content": "{}"}
    notice = {"role": "assistant", "content": "This turn did not complete.", "display_kind": "failed_turn"}
    suffix = {"_messages_are_turn_suffix": True}
    assert told(said, tool, asked, empty, notice, **suffix) == f"{NO_FINAL}Three so far."  # a nudge to go on starts no turn
    # MUTATION: read the rows before the turn's own message and a compressed chat's old answer is this turn's.
    assert told(said, asked, tool, notice) == ""
    assert told(said, asked, {**said, "content": "Four."}) == "Four."


def test_an_asker_elsewhere_reads_that_the_answer_was_cut_at_the_limit_of_steps():
    from agent_runtime.agent_requests.ending import result_of_turn
    from agent_runtime.agent_requests.from_peer import _peer_turn_answer
    from agent_runtime.running_work.dispatch.agent_chat_dispatch.remote import _as_result

    turn = {"turn_exit_reason": "max_iterations_reached(90/90)", "messages": [{"role": "assistant", "content": "Half of it."}]}
    here = _as_result(_peer_turn_answer(result_of_turn("completed", turn), "chat", dict), {}, True)
    # MUTATION: send no reason with an answer and half the work reads as all of it on the other computer.
    assert (here["state"], here["reply"]) == ("completed", "Half of it.") and "limit of steps" in here["error"]
    assert not _as_result({"ok": True, "reply": "Done."}, {}, True)["error"]  # nor from a peer that sends none
