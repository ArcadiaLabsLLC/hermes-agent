"""The manifest's ``params`` block names exactly the keys each h-twins verb reads (owner ruling L4.22).

``runtime.health``, the six chat-family twins and the eight ``runtime.realm.*``
twins ignore unknown keys by contract, so a client can only tell "honoured"
from "ignored" by the published list. Each verb runs here against a mapping
that records every key it asks for, with its one implementation patched out,
and the published list must equal what it asked.
"""

from __future__ import annotations

from contextlib import nullcontext
from types import SimpleNamespace
from typing import Any

import pytest

from agent_runtime.serve import serve_rpc
from agent_runtime.rpc_methods.realm import REALM_METHODS
from agent_runtime.serve import (
    CHAT_VERB_METHOD_PARAMS,
    HEALTH_METHOD_PARAMS,
    REALM_METHOD_PARAMS,
)


class _RecordingParams(dict):
    """A params mapping that remembers every key a handler asked for."""

    def __init__(self, values: dict):
        super().__init__(values)
        self.asked: set[str] = set()

    def get(self, key, default=None):  # type: ignore[override]
        self.asked.add(key)
        return super().get(key, default)

    # A handler that reads a key's value only when it is named (``params["client_scope"]`` behind an
    # ``in``, as ``runtime.chat.turn.resolve`` does since 9c21ff1c6184) asks for it too. A bare ``in``
    # is not a read: ``runtime.persona.instance.create`` probes keys it refuses, and those are unpublished.
    def __getitem__(self, key):
        self.asked.add(key)
        return super().__getitem__(key)


_EVERY_VALUE: dict[str, Any] = {
    "action": "dismiss", "add_instance": False, "agents": None, "all": False, "before": None,
    "clarify_token": "clarify-0123456789ab", "client_message_id": "c1", "client_scope": "a" * 64, "credential": None, "display_name": "D", "dry_run": False, "expected_revision": 0,
    "independent_agent": False, "items": None, "key": "k", "limit": 5, "none": False,
    "persona_id": "neko", "persona_instance_id": "pi_1", "placement_id": None, "realm_id": "r1",
    "reason": None, "requested_by": None, "server_id": None, "session_id": "s1", "skill": "sk",
    "skills": None, "sort": None, "source_instance_id": None, "take": "local", "text": "Answer in French.", "title": "T", "to": None, "turn_id": "t1",
    "workspace": False, "workspace_id": None, "yes": True,
}


def _row(*_args: Any, **_kwargs: Any) -> dict:
    return {"ok": True}


def test_all_twenty_two_are_published_sorted():
    published = serve_rpc.manifest()["params"]
    rows = {**HEALTH_METHOD_PARAMS, **CHAT_VERB_METHOD_PARAMS, **REALM_METHOD_PARAMS}
    assert len(rows) == 22
    assert set(REALM_METHOD_PARAMS) == set(REALM_METHODS)
    for name, keys in rows.items():
        assert name in serve_rpc.registry._METHODS
        assert published[name] == list(keys) == sorted(keys)


@pytest.mark.parametrize("name", sorted(CHAT_VERB_METHOD_PARAMS))
def test_a_chat_twin_publishes_exactly_the_keys_it_reads(name, monkeypatch):
    from agent_runtime.chats import queue_skill
    from agent_runtime.chat_verbs import clarify_dismiss, turn_resolve
    from agent_runtime.chat_verbs import archive, chat_delete, door, rename
    from agent_runtime.chat_views import audit, history

    monkeypatch.setattr(door, "run_cli_chat_verb", _row)
    # The delete is the chats feature's own sequence (c0ca08e8ea), no longer the CLI verb door.
    monkeypatch.setattr(chat_delete, "delete_chat", lambda _ask: (0, _row(), ""))
    monkeypatch.setattr(history, "persona_chat_history_page", _row)
    monkeypatch.setattr(history, "persona_chat_send_queue", _row)
    import agent_runtime.chats as chats_door

    monkeypatch.setattr(chats_door, "set_chat_standing_rule", _row)
    monkeypatch.setattr(turn_resolve, "resolve_chat_turn", _row)
    monkeypatch.setattr(queue_skill, "queue_skills_next_turn", _row)
    monkeypatch.setattr(audit, "turn_audit", _row)
    monkeypatch.setattr(archive, "apply_persona_chat_archived", _row)
    monkeypatch.setattr(rename, "saved_chat", lambda *_args, **_kwargs: nullcontext(SimpleNamespace(db=None)))
    monkeypatch.setattr(rename, "_write_title", _row)
    monkeypatch.setattr(clarify_dismiss, "dismiss_clarify_question", _row)
    recorder = _RecordingParams({key: _EVERY_VALUE[key] for key in CHAT_VERB_METHOD_PARAMS[name]})
    reply = serve_rpc.registry._METHODS[name]("r", recorder)
    assert reply.get("result") == {"ok": True}, reply
    assert sorted(recorder.asked) == list(CHAT_VERB_METHOD_PARAMS[name])


@pytest.mark.parametrize("name", sorted(REALM_METHOD_PARAMS))
def test_a_realm_twin_publishes_exactly_the_keys_it_reads(name, monkeypatch):
    from agent_runtime.realms import REALM_PARAMS
    from agent_runtime.realm_kit import RealmSyncError

    assert tuple(REALM_METHOD_PARAMS[name]) == REALM_PARAMS[name]
    with pytest.raises(RealmSyncError) as exc:
        REALM_METHODS[name]({"unexpected": True, "realm_id": "r"} if name != "runtime.realm.adopt" else {"unexpected": True})
    assert exc.value.code == "invalid_request"


@pytest.mark.parametrize("name", sorted(REALM_METHOD_PARAMS))
def test_a_realm_request_is_refused_without_each_key_published_as_required(name):
    # MUTATION: drop the REALM_REQUIRED loop in realm_request -> a missing key is refused as another, or not at all.
    from agent_runtime.realm_kit import RealmSyncError
    from agent_runtime.realms import realm_request

    honoured, required = (serve_rpc.manifest()[block][name] for block in ("params", "required"))
    assert required and set(required) <= set(honoured)
    whole = {key: key == "dry_run" or "x" for key in required} | ({"yes": True} if "yes" in honoured else {})
    for key in required:
        with pytest.raises(RealmSyncError) as exc:
            realm_request(name.removeprefix("runtime.realm."), {k: v for k, v in whole.items() if k != key})
        assert (exc.value.code, exc.value.safe_details) == ("invalid_request", {"field": key})


def test_health_publishes_none_and_refuses_any():
    assert serve_rpc.manifest()["params"]["runtime.health"] == []
    reply = serve_rpc.registry._METHODS["runtime.health"]("r", {"filter": "x"})
    assert reply["error"]["data"]["reason"] == "unexpected_params"
