"""A reopened chat lists its queued sends in order (row
``RT-PKG-A-REOPENED-CHAT-LISTS-ITS-QUEUED-SENDS-IN-ORDER``), through ``runtime.persona.chat.queue``.

Driven through ``serve_rpc.handle_request`` as the history read's owner tests are: a paired device's
checked account reaches the history page's one owner rule (``chat_owner_refusal``).
"""

from __future__ import annotations

from agent_runtime.chat_turn import chat_root_send_queue
from agent_runtime.serve import ERR_CONFLICT, ERR_INVALID_PARAMS
from tests.agent_runtime.test_chat_history_owner import ACCOUNT_A, ACCOUNT_B, _call, _chat, _console, _device

METHOD = "runtime.persona.chat.queue"


def test_the_queue_lists_each_waiting_send_in_run_order(tmp_path, monkeypatch):
    """Kill-mutations: sort ``_entries_in`` by ``-seq`` -> positions/order red; ``_preview`` without the
    whitespace collapse or the cut -> preview red; count only ``files`` -> attachments red."""
    target = _chat(tmp_path, monkeypatch, ACCOUNT_A)
    root = target["session_id"]
    assert _call(METHOD, {"session_id": root}, _device(monkeypatch, ACCOUNT_A))["result"]["entries"] == []
    long_text = "first\n\n  line   " + "x" * 200
    chat_root_send_queue.enqueue(root, "m1", {"message": long_text, "files": ["a.txt"], "images": ["p.png", "q.png"]})
    chat_root_send_queue.enqueue(root, "m2", {"message": "  second  "})
    chat_root_send_queue.enqueue(root, "m3", {chat_root_send_queue.ORIGIN_ARG: {"dispatch": "d1"}})
    chat_root_send_queue.mark(root, "m1", state=chat_root_send_queue.STATE_RUNNING)

    answer = _call(METHOD, {"session_id": root}, _device(monkeypatch, ACCOUNT_A))["result"]

    assert answer["session_id"] == answer["root_chat_session_id"] == root
    rows = answer["entries"]
    assert [(r["position"], r["client_message_id"], r["state"], r["attachments"]) for r in rows] == [
        (1, "m1", "running", 3), (2, "m2", "queued", 0), (3, "m3", "queued", 0)]
    assert rows[0]["preview"] == ("first line " + "x" * 200)[:119] + "…" and len(rows[0]["preview"]) == 120
    assert [r["preview"] for r in rows[1:]] == ["second", ""]
    assert all(r["queued_at"] for r in rows)


def test_queue_listing_refuses_another_accounts_chat(tmp_path, monkeypatch):
    """Kill-mutation: drop the ``chat_owner_refusal`` check in ``persona_chat_send_queue`` -> account B
    gets the listing, red."""
    root = _chat(tmp_path, monkeypatch, ACCOUNT_A)["session_id"]
    chat_root_send_queue.enqueue(root, "m1", {"message": "private words"})
    error = _call(METHOD, {"session_id": root}, _device(monkeypatch, ACCOUNT_B))["error"]
    assert error["code"] == ERR_CONFLICT and error["data"]["reason"] == "conversation_owner_changed", error
    assert "private" not in str(error)


def test_queue_listing_refuses_bad_params(tmp_path, monkeypatch):
    """Kill-mutation: drop the unknown-key check in ``_runtime_persona_chat_queue`` -> ``limit`` answers, red."""
    root = _chat(tmp_path, monkeypatch, None)["session_id"]
    for params, reason in (({"session_id": root, "limit": 5}, "invalid_request"),
                           ({"session_id": "  "}, "invalid_request"),
                           ({"session_id": root, "client_scope": "not-a-scope"}, "invalid_client_scope")):
        error = _call(METHOD, params, _console())["error"]
        assert error["code"] == ERR_INVALID_PARAMS and error["data"]["reason"] == reason, (params, error)
