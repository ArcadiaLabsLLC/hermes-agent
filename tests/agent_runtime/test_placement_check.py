"""The place admission and the review check every agent edit shares, asked directly: each refusal alone.

The calls that reach them through the serve are ``test_identity_edits``, ``test_identity_creation`` and
``test_call_authority``.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from agent_runtime.agents.identity import actions
from agent_runtime.agents.identity.edits import placement_check
from agent_runtime.agents.identity.edits.contracts import AgentEditRefused, Edit, fingerprint

SUBJECT = SimpleNamespace(target={"persona_id": "qa"}, instance=None, shipped=None)
PARAMS = {"persona_id": "qa", "display_name": "Captain"}


def _profile(reason=None):
    return {"actions": {"edit": {"reason": reason}, "copy": {"allowed": False}}, "fields": {}, "revision": "r1",
            "impact": {"known": True, "affects_other_realms": True, "affects_other_personas": False}}


def _settle(monkeypatch, *, reason=None, **ticket):
    monkeypatch.setattr(placement_check, "principal", lambda authority, scope: "me")
    signed = {"actor": "me", "target": SUBJECT.target, "revision": "r1",
              "intent": fingerprint({"method": Edit.PROFILE, "params": PARAMS}), **ticket}
    return placement_check.settle_review(Edit.PROFILE, PARAMS, SUBJECT, _profile(reason), None, None,
                                         {"choice": "as_asked"}, {"display_name"}, ticket=signed)


def test_a_signed_review_serves_only_the_actor_and_target_it_was_given_for(monkeypatch):
    """Killing mutation (red recorded 2026-12-22): drop the actor and target comparison in ``settle_review``."""
    assert _settle(monkeypatch) == {"display_name"}
    for other in ({"actor": "someone else"}, {"target": {"persona_id": "other"}}):
        with pytest.raises(AgentEditRefused, match="target_mismatch"):
            _settle(monkeypatch, **other)


def test_a_refused_offer_is_refused_even_with_a_signed_review(monkeypatch):
    """Killing mutation (red recorded 2026-12-22): drop the ``refuse`` branch in ``settle_review``."""
    with pytest.raises(AgentEditRefused, match="held_by_realm"):
        _settle(monkeypatch, reason="held_by_realm")


@pytest.mark.parametrize(("step", "check"), [(False, "authorize_action_ids"), (True, "action_target_refusal")])
@pytest.mark.parametrize("live_only", [False, True])
def test_a_place_the_action_check_refuses_is_refused(monkeypatch, step, check, live_only):
    """Killing mutation (red recorded 2026-12-22): drop the raise on ``reason`` in ``authorize_placement``."""
    monkeypatch.setattr(placement_check, "require_access", lambda method, authority, params: None)
    monkeypatch.setattr(actions, check, lambda action, persona_id, **_: f"no {action} of {persona_id}")
    with pytest.raises(AgentEditRefused, match="no place of qa"):
        placement_check.authorize_placement({"persona_id": "qa"}, authority=None, step=step, live_only=live_only)


def test_a_place_that_is_a_call_asks_for_access_first(monkeypatch):
    """Killing mutation (red recorded 2026-12-22): a call that skips ``require_access`` as a step does."""
    def refuse(method, authority, params):
        raise AgentEditRefused("scope_denied")

    monkeypatch.setattr(placement_check, "require_access", refuse)
    monkeypatch.setattr(actions, "authorize_action_ids", lambda *a, **k: None)
    with pytest.raises(AgentEditRefused, match="scope_denied"):
        placement_check.authorize_placement({"persona_id": "qa"}, authority=None, live_only=True)
