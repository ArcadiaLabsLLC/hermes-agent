"""The agent list carries the two facts Eternia used to poll or read per chat.

* RT-FU-THE-AGENT-LIST-SAYS-WHICH-CHATS-WAIT-FOR-YOUR-ANSWER: every frame chat row carries
  ``clarify_token`` (the waiting question's token, or ``None``), in the core and in the root's
  ``persona_chat_turn`` overlay; an answer clears it, and a dismissal clears it through an event
  that rides that root's overlay.
* RT-FU-A-PENDING-APPROVAL-ARRIVES-AS-AN-UPDATE: a chat turn's approval is in the ``running_work``
  section's ``pending_approvals`` while it waits, announced by ``running_work.approval_raised`` and
  ``running_work.approval_settled``, which ride the section frame (alone) or the turn overlay (in a
  turn batch).

Real stores, the real overlay read, the real gateway queue; no serve or provider process.
Killing mutations, each red recorded in the landing commit: the row stamp writing ``None``; the
``clarify_dismissed`` change kind dropped from ``stream.frames``; ``_notify_root`` without its
``approval_raised`` call; the approval arm of ``_is_running_work_event`` dropped.
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

from agent_runtime.store import EventLog
from agent_runtime.chats import RECENT_CHATS_LIMIT, persona_chat_frame_history
from agent_runtime.running_work import EVENT_APPROVAL_RAISED, EVENT_APPROVAL_SETTLED
from agent_runtime.vocabulary import PersonaInstance
from tests.agent_runtime.chat_seed import chat_store, stored_chat
from tests.agent_runtime.recorded_owner import recorded_owner  # noqa: F401  (fixture)
from tests.waiting import wait_until


def _events_since(offset: int):
    return [(int(at), event) for at, event in EventLog().iter_from_offset(offset)]


def _log_end() -> int:
    events = _events_since(0)
    return events[-1][0] if events else 0


def test_a_waiting_question_puts_its_token_on_its_chats_row(recorded_owner):  # noqa: F811
    agent = "personainst_dev_agent_1"
    chats = [f"persona_chat_{agent}_{number:012d}" for number in range(RECENT_CHATS_LIMIT + 4)]
    bound = PersonaInstance(id=agent, persona_id="dev", role="dev", display_name="Dev", runtime_root="",
                            default_chat_session_id=chats[-1])
    with closing(chat_store()) as db:
        for number, chat in enumerate(chats):
            stored_chat(db, chat, "dev", messages=[("user", f"hello {number}")])

    def tokens():
        with closing(chat_store()) as db:
            return {row["session_id"]: row["clarify_token"]
                    for row in persona_chat_frame_history(persona_instances=[bound], session_db=db)}

    assert chats[0] not in tokens()
    recorded_owner.start(chats[0], since=1.0)
    token = recorded_owner.ask(chats[0], "Which branch?")
    # The question alone keeps an old chat in the list, and no other row carries a token.
    assert {chat: held for chat, held in tokens().items() if held} == {chats[0]: token}
    recorded_owner.end(chats[0], at=2.0)
    # Answered: no token, and the old chat is no longer pinned into the list.
    assert chats[0] not in tokens() and not any(tokens().values())


def _manual_approvals():
    from hermes_constants import get_hermes_home

    home_dir = get_hermes_home()
    home_dir.mkdir(parents=True, exist_ok=True)
    (home_dir / "config.yaml").write_text(json.dumps({"approvals": {"mode": "manual", "timeout": 30}}),
                                          encoding="utf-8")


def test_a_turns_approval_reaches_the_running_work_section(isolate_agent_runtime_root):
    from agent_runtime.running_work import build_running_work
    from agent_runtime.running_work import CHAT_APPROVAL_SUBSCRIPTIONS
    from agent_runtime.chats import session_approval_scope
    from approval.gate import check_all_command_guards, resolve_gateway_approval, unregister_gateway_notify

    _manual_approvals()
    root = "approval-push-chat"
    changes, unrelated = [], []
    CHAT_APPROVAL_SUBSCRIPTIONS.register("approval-push-watcher", changes.append, root)
    CHAT_APPROVAL_SUBSCRIPTIONS.register("approval-other-watcher", unrelated.append, "other-chat")
    start = _log_end()

    def guarded():
        with session_approval_scope(root):
            return check_all_command_guards("git reset --hard", "local")

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(guarded)
        try:
            pending = wait_until(lambda: build_running_work()["pending_approvals"], what="the pushed approval")
            assert [(row["session_id"], row["command"]) for row in pending] == [(root, "git reset --hard")]
            assert {choice["id"] for choice in pending[0]["choices"]} == {"once", "deny"}
            raised = wait_until(lambda: [event for _at, event in _events_since(start)
                                         if event.type == EVENT_APPROVAL_RAISED], what="the raise notice")
            assert [(event.payload["root_chat_session_id"], event.payload["approval_id"]) for event in raised] == [
                (root, pending[0]["id"])]

            assert resolve_gateway_approval(root, "deny", request_id=pending[0]["id"]) == 1
            assert future.result(timeout=10)["approved"] is False
            assert [frame["params"] for frame in changes] == [{"session_id": root}] * 2
            assert unrelated == []
        finally:
            unregister_gateway_notify(root)
            CHAT_APPROVAL_SUBSCRIPTIONS.release("approval-push-watcher")
            CHAT_APPROVAL_SUBSCRIPTIONS.release("approval-other-watcher")
    settled = wait_until(lambda: [event for _at, event in _events_since(start) if event.type == EVENT_APPROVAL_SETTLED],
                         what="the settle notice")
    assert settled[0].payload["approval_id"] == pending[0]["id"]
    assert settled[0].payload["reason"] == "resolved"
    assert build_running_work()["pending_approvals"] == []


