"""The person closes Eternia while agents answer. One serve as Eternia starts its own (bound to it), with made-up agents:
what runs is finished, what waits for the person or has not begun is there at the next start."""

from __future__ import annotations

import json
import sys
import threading

import pytest

from tests.agent_runtime.session_owner import in_memory
from tests.agent_runtime.test_one_program import _Desktop
from tests.hermes_cli.test_harness_serve_parent_watch import _owner
from tests.waiting import wait_until


class _ByWords(list):
    """The reply to a request by the last thing the person said in it; then ``done``."""

    def __init__(self, model, said):
        self.model, self.said = model, said

    def __bool__(self):
        return True

    def pop(self, _at):
        words = str([m["content"] for m in self.model.requests[-1]["messages"] if m["role"] == "user"][-1])
        script = next((script for text, script in self.said.items() if text in words), [])
        return script.pop(0) if script else {"text": "done"}


@pytest.mark.timeout(150)
@pytest.mark.live_system_guard_bypass  # a real serve, whose home and root are this test's own folder
def test_eternia_closes_while_agents_answer():
    desktop, owners, seq = _Desktop(in_memory(), approvals="manual"), [], iter(range(1, 99))

    def eternia(state, owner):
        number = next(seq)
        desktop.process.stdin.write(json.dumps({
            "op": "launcher_beat", "id": f"beat-{number}", "seq": number, "pid": owner.pid, "state": state,
            "window_visible": True, "executable": sys.executable, "build": {"commit": "test"}, "supervise": False}) + "\n")
        desktop.process.stdin.flush()
        desktop.frame(lambda frame: frame.get("event") == "launcher_beat_ok" and frame.get("seq") == number)

    def quits(owner):
        eternia("quitting", owner)
        desktop.process.stdin.write(json.dumps({"op": "drain", "id": f"quit-{owner.pid}"}) + "\n")
        desktop.process.stdin.flush()
        desktop.frame(lambda frame: frame.get("event") == "drain_deferred" and frame["id"] == f"quit-{owner.pid}"
                      and frame["reason"] == "answers_end_first")
        owner.kill()
        owner.wait(10)

    def asked_for(text):
        return [body for body in desktop.model.requests if text in str(body["messages"][-1]["content"])]

    def last_words(text):
        return [str(m["content"]) for body in desktop.model.requests if text in str(body["messages"]) for m in body["messages"]
                if m["role"] == "tool"]

    first, last = threading.Event(), threading.Event()
    gone = desktop.root / "gone"
    gone.mkdir()
    desktop.model.script = _ByWords(desktop.model, {
        "kiwi-one": [{"held": first, "text": "the first answer"}],
        "kiwi-two": [{"held": last, "text": "the last answer"}],
        "kiwi-ask": [{"tool": "clarify", "args": {"questions": [{"question": "Red or blue?", "choices": ["Red", "Blue"]}]}},
                   {"text": "Red or blue?"}],
        "kiwi-delete": [{"tool": "terminal", "args": {"command": f"rm -rf {gone}"}}, {"text": "I wait for your yes."}]})
    try:
        owners.append(_owner())
        desktop.start("--service", "--parent-pid", str(owners[0].pid))
        desktop.frame(lambda frame: frame.get("event") == "ready")
        eternia("running", owners[0])

        # A bot is to keep answering, and no agent is at work: this Hermes outlives Eternia, and the next one joins it.
        saw = next(desktop.root.rglob("launcher_supervision/state.json"))
        kept = saw.parents[1] / "messaging"
        (kept / "bots").mkdir(parents=True, exist_ok=True)
        (kept / "bots" / "neko.telegram.json").write_text(json.dumps({"people": {}, "refused": {}, "client_scope": "mine"}))
        (kept / "switches.json").write_text(json.dumps({"mine": {"on": True, "keep_answering": True}}))
        quits(owners[0])
        wait_until(lambda: json.loads(saw.read_text())["watched_pid"] is None, timeout=20, what="Hermes to see Eternia gone")
        desktop.send("base", text="kiwi-alone", until=("terminal",))
        owners.append(_owner())
        eternia("running", owners[1])
        (kept / "switches.json").write_text(json.dumps({"mine": {"on": True, "keep_answering": False}}))

        # Closed and opened again before the answer is over: the same Hermes, and the chat goes on.
        chat = desktop.send("base", text="kiwi-one")
        quits(owners[1])
        desktop.send("base", chat, "kiwi-then", until=("queued",))
        owners.append(_owner())
        eternia("running", owners[2])
        first.set()
        # MUTATION: keep the gates closed when Eternia is back and this message is never answered.
        wait_until(lambda: asked_for("kiwi-then"), timeout=20, what="the message that waited")

        # Closed for good.
        chat = desktop.send("base", text="kiwi-two")
        desktop.send("base", text="kiwi-ask")
        desktop.send("neko", text="kiwi-delete")
        desktop.send("base", chat, "kiwi-later", until=("queued",))
        wait_until(lambda: len(desktop.ask("runtime.gateway.attach")) and desktop.model.requests and len(
            [1 for text in ("kiwi-two", "kiwi-ask", "kiwi-delete") if asked_for(text)]) == 3, timeout=20, what="three answers that run")
        owners[2].kill()  # gone without a word, as from the task list
        owners[2].wait(10)
        desktop.process.stdin.close()
        # MUTATION: let the two wait for the person and the last answer ends with Hermes still there.
        wait_until(lambda: any("closed Eternia" in told for told in last_words("kiwi-ask"))
                   and any("closed Eternia" in told for told in last_words("kiwi-delete")), timeout=20, what="both to be told")
        assert desktop.process.poll() is None
        last.set()
        assert desktop.process.wait(40) == 0, desktop.log.read_text(encoding="utf-8")[-3000:]
        ended = [json.loads(path.read_text(encoding="utf-8")) for path in desktop.root.rglob("*.ended.json")]
        # Not ``launcher_quit``, as the first one did before it came back.
        assert [each["reason"] for each in ended] == ["parent_exited"], list(desktop.root.rglob("serve_instances/*"))
        assert not asked_for("kiwi-later") and gone.is_dir()

        facts = [json.loads(path.read_text(encoding="utf-8").splitlines()[-1])
                 for path in desktop.root.glob("profiles/*/turn_facts/*.jsonl")]
        assert not any(line.get("cut_off") for line in facts), facts
        waiting = desktop.terminal(
            "import json\nfrom agent_runtime.turn_requests import open_clarify_tickets\n"
            "print(json.dumps([[t['question'], t['choices']] for t in open_clarify_tickets(strict=True)]))",
            HERMES_HOME=desktop.env["HERMES_HOME"])
        assert len(waiting) == 2 and any(question == "Red or blue?" and "Blue" in choices for question, choices in waiting), waiting
        assert any("May I go on" in question and f"rm -rf {gone}" in question for question, choices in waiting), waiting

        # The next start answers what waited.
        desktop.start()
        wait_until(lambda: asked_for("kiwi-later"), timeout=40, what="the message that had not begun")
        desktop.process.stdin.close()
        assert desktop.process.wait(40) == 0
    finally:
        first.set()
        last.set()
        for started in (*owners, *filter(None, [desktop.process])):
            if started.poll() is None:
                started.kill()
                started.wait(10)
        desktop.model.close()


@pytest.mark.timeout(120)
@pytest.mark.live_system_guard_bypass  # a real serve, whose home and root are this test's own folder
def test_an_answer_ends_before_a_stop():
    """A person's Stop with Eternia open: the answer that runs is finished, what waits is kept. A Hermes that is made to
    end at once cuts it, and the chat says so in plain words."""
    desktop, held = _Desktop(in_memory()), threading.Event()

    def kept_in_the_chats(words):
        return any(words.encode() in path.read_bytes() for path in desktop.root.glob("**/state.db*"))

    desktop.model.script = _ByWords(desktop.model, {"kiwi-one": [{"held": held, "text": "the whole answer"}],
                                                    "kiwi-cut": [{"held": held, "text": "never read"}]})
    try:
        desktop.start()
        chat = desktop.send("base", text="kiwi-one")
        desktop.send("base", chat, "kiwi-later", until=("queued",))
        desktop.process.stdin.write(json.dumps({"op": "drain", "deadline_seconds": 1}) + "\n")
        desktop.process.stdin.flush()
        assert desktop.frame(lambda frame: frame.get("event") == "draining")["held_by"] == "chat_turn"
        desktop.frame(lambda frame: frame.get("event") == "drain_timeout" and frame["terminal"] is False)
        held.set()
        assert desktop.process.wait(40) == 0, desktop.log.read_text(encoding="utf-8")[-3000:]
        assert kept_in_the_chats("the whole answer") and not kept_in_the_chats("was cut off")

        held.clear()
        desktop.start()
        desktop.send("neko", text="kiwi-cut")
        desktop.process.stdin.write(json.dumps({"op": "stop_session_owner", "force": True}) + "\n")
        desktop.process.stdin.flush()
        desktop.frame(lambda frame: frame.get("event") == "session_owner_stop" and frame["state"] == "gone")
        wait_until(lambda: kept_in_the_chats("This answer was cut off because Hermes was stopped."), timeout=20, what="the plain words")
    finally:
        held.set()
        if desktop.process is not None and desktop.process.poll() is None:
            desktop.process.kill()
            desktop.process.wait(10)
        desktop.model.close()
