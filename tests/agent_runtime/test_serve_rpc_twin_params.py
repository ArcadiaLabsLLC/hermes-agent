"""The manifest's ``params`` block names exactly the keys each h-twins verb reads (owner ruling L4.22).

``runtime.health``, the chat-family twins and the nine ``runtime.realm.*``
twins ignore unknown keys by contract, so a client can only tell "honoured"
from "ignored" by the published list. Each verb runs here against a mapping
that records every key it asks for, with its one implementation patched out,
and the published list must equal what it asked.
"""

from __future__ import annotations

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

    # A handler that reads a key's value only when it is named (``params["text"]`` behind an ``in``, as
    # ``runtime.persona.chat.rule.set`` does) asks for it too. A bare ``in`` is not a read: it may probe a key it refuses.
    def __getitem__(self, key):
        self.asked.add(key)
        return super().__getitem__(key)


def _row(*_args: Any, **_kwargs: Any) -> dict:
    return {"ok": True}


RULE_SET = "runtime.persona.chat.rule.set"
#: Verbs of the old chat engine; they go with it.
OLD_ENGINE_TWINS = (
    "runtime.chat.clarify.dismiss", "runtime.chat.queue_skill", "runtime.chat.turn.resolve", "runtime.chat.turn_audit",
    "runtime.persona.chat.archive", "runtime.persona.chat.delete", "runtime.persona.chat.history",
    "runtime.persona.chat.queue", "runtime.persona.chat.rename", "runtime.persona.chat.unarchive",
    "runtime.persona.instance.create",
)


def test_every_twin_is_published_sorted():
    published = serve_rpc.manifest()["params"]
    rows = {**HEALTH_METHOD_PARAMS, **CHAT_VERB_METHOD_PARAMS, **REALM_METHOD_PARAMS}
    assert set(rows) - set(OLD_ENGINE_TWINS) == {"runtime.health", RULE_SET, *REALM_METHODS}
    assert set(REALM_METHOD_PARAMS) == set(REALM_METHODS) and len(REALM_METHODS) == 9
    for name, keys in rows.items():
        assert name in serve_rpc.registry._METHODS
        assert published[name] == list(keys) == sorted(keys)


def test_the_standing_rule_publishes_exactly_the_keys_it_reads(monkeypatch):
    import agent_runtime.chats as chats_door

    monkeypatch.setattr(chats_door, "set_chat_standing_rule", _row)
    recorder = _RecordingParams({"client_scope": "a" * 64, "expected_revision": 0, "session_id": "s1",
                                 "text": "Answer in French."})
    reply = serve_rpc.registry._METHODS[RULE_SET]("r", recorder)
    assert reply.get("result") == {"ok": True}, reply
    assert sorted(recorder.asked) == list(CHAT_VERB_METHOD_PARAMS[RULE_SET])


@pytest.mark.parametrize("name", OLD_ENGINE_TWINS)
def test_a_chat_twin_publishes_exactly_the_keys_it_reads(name, monkeypatch):
    from contextlib import nullcontext
    from types import SimpleNamespace

    from agent_runtime.chats import queue_skill
    from agent_runtime.chat_verbs import clarify_dismiss, turn_resolve
    from agent_runtime.chat_verbs import archive, chat_delete, door, rename
    from agent_runtime.chat_views import audit, history

    values = {
        "action": "dismiss", "before": None, "clarify_token": "clarify-0123456789ab", "client_message_id": "c1",
        "client_scope": "a" * 64, "display_name": "D", "limit": 5, "persona_id": "neko", "persona_instance_id": "pi_1",
        "reason": None, "requested_by": None, "session_id": "s1", "skill": "sk", "skills": None, "title": "T",
        "turn_id": "t1",
    }
    monkeypatch.setattr(door, "run_cli_chat_verb", _row)
    # The delete is the chats feature's own sequence (c0ca08e8ea), no longer the CLI verb door.
    monkeypatch.setattr(chat_delete, "delete_chat", lambda _ask: (0, _row(), ""))
    monkeypatch.setattr(history, "persona_chat_history_page", _row)
    monkeypatch.setattr(history, "persona_chat_send_queue", _row)
    monkeypatch.setattr(turn_resolve, "resolve_chat_turn", _row)
    monkeypatch.setattr(queue_skill, "queue_skills_next_turn", _row)
    monkeypatch.setattr(audit, "turn_audit", _row)
    monkeypatch.setattr(archive, "apply_persona_chat_archived", _row)
    monkeypatch.setattr(rename, "saved_chat", lambda *_args, **_kwargs: nullcontext(SimpleNamespace(db=None)))
    monkeypatch.setattr(rename, "_write_title", _row)
    monkeypatch.setattr(clarify_dismiss, "dismiss_clarify_question", _row)
    recorder = _RecordingParams({key: values[key] for key in CHAT_VERB_METHOD_PARAMS[name]})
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
