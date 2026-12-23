"""RT-RELAY-TO-ROSTER-AGENT-WITHOUT-PROFILE: the roster offers only agents a message can reach.

Seen live 2026-11-12 (w1112b-cttfu): a ``role: profile`` instance whose Hermes profile was gone was listed in the
Agent Browser and Base's relay to it failed "Hermes profile '…' does not exist". RULED: hide it, with a receipt.
"""

from __future__ import annotations
from agent_runtime.chat_binding import add_instance


import pytest

from agent_runtime.agents import PersonaInstanceStore

pytestmark = pytest.mark.usefixtures("persisted_persona_samples")


def _profile_instance(placement: str, profile: str):
    store = PersonaInstanceStore()
    instance = add_instance(store, persona_id="dev", placement_id=placement, display_name=placement)
    instance.role, instance.persona_id = "profile", f"profile_{profile}"
    store.update(instance)
    return store.get(instance.id)


def test_the_hud_roster_never_offers_an_agent_whose_profile_is_gone(isolate_agent_runtime_root, monkeypatch):
    from agent_runtime.turn_context import ambient

    orphan = _profile_instance("orphan_agent_2", "base_agent_gone")
    seen = {}

    def capture(instance, **kwargs):
        seen.update(kwargs)
        return {}

    monkeypatch.setattr(ambient, "resolve_situational_hud", capture)
    me = PersonaInstanceStore().list_all()[0]
    ambient.situational_hud_for_instance(me)
    assert orphan.id not in {i.id for i in seen["identity_roster"]}
    assert orphan.id not in {i.id for i in seen["roster"]}
