"""``RT-FU-EVERY-STEER-HERMES-DELIVERS-NAMES-THE-MESSAGE-IT-STEERED``: every delivered steer's stored row names it.

Two operator steers, the first typed with spaces and a trailing newline, reach a running turn through the serve's
steer door (``submit_mission_chat_steer``). Drained into the turn after its tool round, each is stored as its own
row; handed back late (a one-call turn), both run as the root's next turn. Either way the chat read back — the
persona history and the operator conversation over it — names each steer's id in ``steer_of``, in order, once,
so the app links its echo by id and never by words (the late case is a pin: it held before this row). The steer buffer's join keeps a typed steer's id beside a raw
part another writer put back (``requeue_drained_steer``'s plain path), which once made the whole buffer plain text.

Killing mutations (reds recorded in the commit body):
* ``curation``'s steered row stops naming its own id → the mid-turn case red;
* ``join_steer_texts`` strips a raw part and falls back to the plain join (the code before) → the raw-part case red.
"""

from __future__ import annotations

import json
import threading

import pytest

from agent.interrupt_control import requeue_drained_steer
from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.chat_turn import chat_root_send_queue as send_queue
from agent_runtime.chat_turn import chat_root_send_runner, submit_mission_chat_steer
from agent_runtime.install_roots import paths
from agent_runtime.upstream_doors import PendingSteer
from agent_runtime.work.boards.work_store.persona_turn import _turn_args
from agent_runtime.chat_turn.engine.turn_pipeline.chat_turn_commit.leftover_steer import steer_ids
from run_agent import AIAgent
from tests.agent_runtime.held_model_turn import Running
from tests.agent_runtime.test_serve_rpc_open_chat import placed_agent, qa_persona  # fixtures
from tests.agent_runtime.test_steer_next_turn_names_its_steer import _stored_rows
from tests.agent_runtime.test_work_turn_takes_a_steer import chat, chat_head, model  # fixtures
from tests.hermes_cli.test_mission_chat_budget_payload import isolate_agent_runtime_root  # fixture

__all__ = ["chat", "chat_head", "isolate_agent_runtime_root", "model", "placed_agent", "qa_persona"]
pytestmark = pytest.mark.timeout(180)
STEERS = [("cm-steer-a", "  first steer, typed with spaces  \n"), ("cm-steer-b", "second steer")]


def _has_tool_result(body: dict) -> bool:
    return any(m.get("role") == "tool" for m in body["messages"])


def _tool_round(model) -> None:
    """The first model call runs one tool and is held there while the steers arrive; the next one replies."""

    call = {"role": "assistant", "tool_calls": [{"index": 0, "id": "call_1", "type": "function",
            "function": {"name": "terminal", "arguments": json.dumps({"command": "true"})}}]}
    model.hold_if = lambda body: not _has_tool_result(body)
    model.reply = lambda body: ("Done.", "stop") if _has_tool_result(body) else (call, "tool_calls")


@pytest.mark.parametrize("when", ["mid-turn", "late"])
def test_each_delivered_steer_is_named_on_its_stored_row(chat, model, when):
    instance, root = chat
    if when == "mid-turn":
        _tool_round(model)
    cmid = "work-BATCH-Q44PM7:L1"
    args = _turn_args(PersonaInstanceStore().get(instance), root, cmid, "Tidy the meadow.", "work:BATCH-Q44PM7:L1")
    entry, _position, _replay = send_queue.enqueue(root, cmid, send_queue.persistable_args(args))
    turn = Running(lambda: chat_root_send_runner._run_entry(entry, chat_root_send_runner.RunnerPolicy()))
    assert model.entered.wait(60), "the turn never reached the model"
    for steer_id, text in STEERS:
        ack = submit_mission_chat_steer(runtime_root=paths.store_root(), session_id=root, message=text,
                                        client_message_id=steer_id, timeout_seconds=20)
        assert ack["ok"] is True and ack["execution_state"] == "accepted", ack
    model.release.set()
    turn.join(60)
    queued = send_queue.entries(root)
    for late in queued:
        Running(lambda late=late: chat_root_send_runner._run_entry(late, chat_root_send_runner.RunnerPolicy())).join(60)

    assert len(queued) == (0 if when == "mid-turn" else 1), [e.client_message_id for e in queued]
    for name, messages in _stored_rows(instance, root).items():
        named = [steer_id for m in messages if str(m.get("role")) == "operator" for steer_id in m.get("steer_of") or ()]
        assert named == [steer_id for steer_id, _ in STEERS], f"{when}, {name}: {messages}"


def test_a_raw_part_put_back_beside_a_typed_steer_keeps_its_id():
    agent = object.__new__(AIAgent)
    agent._pending_steer, agent._pending_steer_lock = None, threading.Lock()
    agent.steer(PendingSteer.from_text("look at the logs", platform_id="cm-steer-a"))

    requeue_drained_steer(agent, "  a note put back as plain text \n")

    assert steer_ids(agent._drain_pending_steer()) == ["cm-steer-a"]
