"""Each pending approval row says when its wait ends (row ``RT-PKG-AN-APPROVAL-ROW-SAYS-WHEN-IT-EXPIRES``).

``expires_at`` is the raise time plus the ``approvals.timeout`` upstream's gateway wait enforces; a dispatched
turn's person-wait has no expiry and says null. The deadline goes with the row.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

from agent_runtime.chat_settings import SessionControlStore, pending_session_approvals
from agent_runtime.chat_settings import session_controls
from tests.agent_runtime.test_agent_list_pushes_waits_and_approvals import _manual_approvals
from tests.agent_runtime.test_dispatched_helper_approvals import (
    HELPER, RISKY_PROBE, _answer, _helper_step, _waiting_card, lead, placed_agent, qa_persona,
)
from tests.agent_runtime.test_install_approval_inventory import _guard, _install
from tests.agent_runtime.placed_agent import chat_head  # noqa: F401  (fixtures)
from tests.agent_runtime.test_operator_session_inspection import inspect, target
from tests.waiting import wait_until


def _at(text):
    return datetime.fromisoformat(text)


def test_both_reads_say_the_deadline_the_wait_enforces_and_it_leaves_with_the_row(placed_agent):
    """Killing mutations: ``_record_approval_deadline`` drops ``timeout_s`` (deadline = raise time) -> red on the
    window; the settle observer keeps the record -> red on the leftover deadline."""
    from approval import gate

    _manual_approvals()  # approvals.timeout: 30
    chat = target(placed_agent["persona_instance_id"])
    root = chat["session_id"]
    before = datetime.now(UTC).replace(microsecond=0)
    with ThreadPoolExecutor(max_workers=1) as pool:
        task = pool.submit(_guard, root)
        try:
            # Upstream queues the row a moment before it notifies (and so before the change notice).
            wait_until(lambda: [r for r in pending_session_approvals(root) if r["expires_at"]], what="the raised row")
            after = datetime.now(UTC)
            row = inspect("approvals", chat)["result"]["approvals"][0]
            assert row["expires_at"].endswith("Z")
            assert before + timedelta(seconds=30) <= _at(row["expires_at"]) <= after + timedelta(seconds=30)
            [listed] = inspect("approvals", _install(chat))["result"]["approvals"]
            assert listed["expires_at"] == row["expires_at"]
            assert inspect("approval.respond", {**chat, "approval_id": row["id"], "choice": "deny"})["result"]["accepted"]
            assert task.result(timeout=10)["approved"] is False
        finally:
            gate.unregister_gateway_notify(root)
    assert session_controls._approval_deadlines == {}
    assert inspect("approval.respond", {**chat, "approval_id": row["id"], "choice": "deny"})[
        "error"]["data"]["reason"] == "approval_expired"


def test_an_answer_for_the_chat_is_refused_where_it_is_not_offered(placed_agent, monkeypatch):
    from approval import gate

    _manual_approvals()
    chat = target(placed_agent["persona_instance_id"])
    root, listed = chat["session_id"], gate.list_gateway_approvals
    monkeypatch.setattr(gate, "list_gateway_approvals", lambda key: [{**row, "allow_session": False} for row in listed(key)])
    with ThreadPoolExecutor(max_workers=1) as pool:
        task = pool.submit(_guard, root)
        try:
            [row] = wait_until(lambda: pending_session_approvals(root), what="the raised row")
            answer = {**chat, "approval_id": row["id"]}
            assert inspect("approval.respond", {**answer, "choice": "session"})["error"]["data"][
                "reason"] == "invalid_approval_response"
            assert not task.done()
            assert inspect("approval.respond", {**answer, "choice": "once"})["result"]["accepted"]
            assert task.result(timeout=10)["approved"] is True
        finally:
            gate.unregister_gateway_notify(root)


def test_a_dispatched_turns_person_wait_says_it_never_expires(lead):
    """Killing mutation: register the notify without ``expires=not policy.dispatched`` -> the row carries the
    platform-safe year as a date (red)."""
    SessionControlStore().update(lead.root, "approval_mode", "manual")
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(_helper_step, lead, RISKY_PROBE)
        card = _waiting_card()
        try:
            wait_until(lambda: (HELPER, card["id"]) in session_controls._approval_deadlines, what="the raise")
            card = _waiting_card()
            assert "expires_at" in card and card["expires_at"] is None
        finally:
            _answer(card, "once")
        assert future.result(timeout=10)["approved"] is True
    assert session_controls._approval_deadlines == {}
