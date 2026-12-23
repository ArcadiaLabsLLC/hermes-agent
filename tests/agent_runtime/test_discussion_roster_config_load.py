"""``NativeContext.roster`` loads the runtime config once per walk, not per instance."""

from __future__ import annotations

from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from agent_runtime.discussions import NativeContext


def _context() -> NativeContext:
    ctx = object.__new__(NativeContext)
    ctx.install_id = "install-1"
    ctx.scope = lambda: nullcontext()
    ctx.workspace = lambda workspace_id: None
    return ctx


def test_room_offers_match_admission_and_recheck_identity(monkeypatch):
    from agent_runtime import agents
    from agent_runtime.discussions import DiscussionError, ParticipantRef

    ctx = _context()
    instances = [SimpleNamespace(id=f"personainst_{i}", workspace_id=ws, persona_id=str(i),
                                 display_name="Twin", profile_id=None)
                 for i, ws in enumerate([None, "ws", "other", "ws"])]
    retired = set()

    class Store:
        def scan_all(self):
            return SimpleNamespace(unreadable=0, instances=instances)

        def get(self, key):
            return next((item for item in instances if item.id == key), instances[0])

        def retired_instance_archive_path(self, key, **kwargs):
            return "gone" if key in retired else None

    monkeypatch.setattr(agents, "PersonaInstanceStore", Store)
    monkeypatch.setattr(agents, "is_runtime_persona", lambda _: True)
    monkeypatch.setattr("agent_runtime.install_roots.persona_profile.resolve_persona_profile", lambda i: SimpleNamespace(
        readiness="offline" if i == "3" else "ready", hermes_profile="p"))
    ctx._personas = lambda: {i.persona_id: i.persona_id for i in instances}
    busy = {(ctx.install_id, instances[1].id)}
    offers = ctx.roster("ws", visible={"ws", "other"}, purpose="room", claimed=busy)
    assert [o["instance_id"] for o in offers] == [i.id for i in instances]
    assert [o["profile_ready"] for o in offers] == [True, True, True, False]
    for offer in offers:
        assert offer["available"] and offer["reason"] is None
        assert offer["seat"] is offer["role"] is None
        ref = ParticipantRef(offer["install_id"], offer["instance_id"])
        assert ctx.resolve_room(ref, "ws")["instance_id"] == ref.instance_id
    assert instances[2].id not in {o["instance_id"] for o in ctx.roster(
        "ws", visible={"ws"}, purpose="room", claimed=set())}
    table = ctx.roster("ws", visible={"ws", "other"}, purpose="table", claimed=busy)
    assert [(o["instance_id"], o["reason"]) for o in table] == [
        (instances[0].id, None), (instances[1].id, "instance_busy"), (instances[3].id, "profile_unavailable")]
    retired.add(instances[0].id)
    with pytest.raises(DiscussionError, match="instance retired"):
        ctx.resolve_room(ParticipantRef(ctx.install_id, instances[0].id), "ws")
    with pytest.raises(DiscussionError, match="instance not found"):
        ctx.resolve_room(ParticipantRef(ctx.install_id, "personainst_alias"), "ws")
    with pytest.raises(DiscussionError, match="remote members"):
        ctx.resolve_room(ParticipantRef("other", instances[1].id), "ws")
