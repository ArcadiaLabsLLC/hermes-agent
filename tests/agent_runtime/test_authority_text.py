"""In an owner Eternia started, no message runs as a gateway command, whoever sent it: real authority turns, whose
text upstream's own parser reads as ``/yolo``."""

from __future__ import annotations

import hashlib
import json

from tests.agent_runtime.test_authority_turn_policy import persona_turns  # noqa: F401 (the fixture)

_MAY = {"provider": "local", "capabilities": ["session:read", "session:submit", "session:control", "session:create"]}


def test_a_message_that_reads_as_a_command_reaches_the_model_and_changes_nothing(persona_turns, monkeypatch):  # noqa: F811
    from agent_runtime.install_roots import roots
    from approval.gate import is_session_yolo_enabled
    from gateway.owner_identity import host_owner_subject

    authority, model, _persona = persona_turns
    monkeypatch.setenv("HERMES_LAUNCHER_SPAWNED", "1")
    record = roots.store_root() / "run_records" / (hashlib.sha256(b"sched:daily:1").hexdigest() + ".json")
    record.parent.mkdir(parents=True)
    record.write_text(json.dumps({"submission_id": "sched:daily:1"}), encoding="utf-8")
    owner, device = host_owner_subject(), 'auth:v1:["eternia-device","ns","phone"]'

    for sender, submission_id, text in ((owner, None, "/yolo"), (device, None, "/yolo"),
                                        (owner, "sched:daily:1", "/yolo"), (owner, None, "@file:notes.txt\n/yolo on")):
        asked = len(model.requests)
        authority.identity = {"user_id": sender, **_MAY}
        turn = authority.turn(text, submission_id=submission_id)
        assert turn.outcome == "completed"
        heard = [m["content"] for m in model.requests[asked]["messages"] if m["role"] == "user"][-1]
        assert text.splitlines()[-1] in heard
        assert not is_session_yolo_enabled(authority.held["authority"].sessions[turn.session_id].route)
