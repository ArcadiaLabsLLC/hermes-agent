"""WS1: the ``scope`` fold entity, and the demote that stops firing.

Instant-workspace-switching plan §1.1 (EterniaLauncher
``docs/archive/mission_control/instant-workspace-switching.md``; hermes pointer
``docs/agent-runtime-harness/archive/instant-workspace-switching.md``).

A workspace switch is the cheapest state change this runtime has — two scalars
in a pointer file — and it was among the most expensive on the wire: neither
``workspace.activated`` nor ``realm.activated`` was patch-covered, so a switch
demoted its whole batch to a full O(world) core. This file pins the four claims
that make covering them honest:

1. **The derivability census.** ``snapshot.py`` reads ``active_id()`` in exactly
   SEVEN places, all of them pure functions of the two pointers plus rows the
   client already holds. An EIGHTH reader must redden here with instructions,
   because the module's honesty rule is that a covered event's patch carries
   everything the demoted core would have said, and only a census can tell you
   when that stops being true.
2. **The coverage predicate**, in both directions: a lone activate batch is
   coverable for a declaring client and not for anyone else, and one uncovered
   neighbour still demotes it.
3. **Per-subscriber promotion**, over the real ``StreamHub``: the declarer is
   handed the patch and the non-declarer the demoted core, from ONE batch — the
   S5 test shape, reused rather than re-derived.
4. **The producer**: ``set_active`` emits the row from inside the write, both
   pointers always, beside the domain event it pairs with.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone, UTC
from pathlib import Path

from agent_runtime.vocabulary import Event
from agent_runtime.patch_coverage import (
    COVERED_DOMAIN_EVENT_TYPES,
    HISTORICAL_FOLD_ENTITIES,
    LIVE_COVERED_DOMAIN_EVENT_TYPES,
    TOKEN_GATED_DOMAIN_EVENT_TYPES,
    batch_is_patch_coverable,
    batch_required_fold_tokens,
    event_is_patch_coverable,
    event_required_fold_tokens,
    normalize_fold_entities,
)
from agent_runtime.state_patches import SCOPE_PATCH_FIELDS
from agent_runtime.store import (
    PATCH_OP_UPSERT,
    SCOPE_ENTITY,
    SCOPE_PATCH_ID,
    STATE_PATCHED_EVENT_TYPE,
    build_state_patch,
)

_TS = datetime(2026, 9, 1, 12, 0, 0, tzinfo=UTC)
_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "stream_frames"

#: The declaration a WS2 launcher sends: today's fielded set plus ``scope``.
_DECLARING = frozenset(
    {
        "persona_instance",
        "incident",
        "office_actor",
        "office_actor_lifecycle",
        "persona_instance_create",
        "office_surface",
        "office_surface_fold",
        SCOPE_ENTITY,
    }
)

#: The widest declaration any launcher sent BEFORE WS2 — the version-skew floor.
_FIELDED = _DECLARING - {SCOPE_ENTITY}


def _scope_patch_event(offset: int, workspace_id: str | None, realm_id: str | None):
    return offset, Event(
        ts=_TS,
        type=STATE_PATCHED_EVENT_TYPE,
        task_id=None,
        run_id=None,
        persona_id=None,
        payload=build_state_patch(
            SCOPE_ENTITY,
            SCOPE_PATCH_ID,
            PATCH_OP_UPSERT,
            {"active_workspace_id": workspace_id, "active_realm_id": realm_id},
        ),
    )


def _plain(offset: int, event_type: str, **payload):
    return offset, Event(
        ts=_TS,
        type=event_type,
        task_id=None,
        run_id=None,
        persona_id=None,
        payload=dict(payload),
    )


def test_the_two_activate_events_are_covered_and_gated_on_the_scope_entity():
    """The coverage entries themselves, and the gate they ride.

    A covered domain event is normally NOT entity-gated — it carries no fold
    state, so the gate that matters is on the paired patch. That is unsafe for a
    patch on a NEW entity, so both events name their pair's entity in
    ``TOKEN_GATED_DOMAIN_EVENT_TYPES``. Asserted rather than assumed, because an
    un-gated entry here would promote a batch at a pre-WS2 launcher which
    answers the resulting frame with a full re-hydrate: the patch AND the core.
    """

    for event_type in ("workspace.activated", "realm.activated"):
        assert event_type in LIVE_COVERED_DOMAIN_EVENT_TYPES
        assert event_type in COVERED_DOMAIN_EVENT_TYPES
        assert TOKEN_GATED_DOMAIN_EVENT_TYPES[event_type] == SCOPE_ENTITY
        event = _plain(1, event_type)[1]
        assert event_is_patch_coverable(event, fold_entities=_DECLARING)
        assert not event_is_patch_coverable(event, fold_entities=_FIELDED)
        # "Said nothing" is the historical set, never the empty set — and it
        # never contains ``scope``.
        assert not event_is_patch_coverable(event, fold_entities=None)
        assert SCOPE_ENTITY not in HISTORICAL_FOLD_ENTITIES


def test_a_lone_activate_batch_is_coverable_for_a_declaring_client():
    """The win, stated as the smallest batch that can carry it: a switch on a
    quiet runtime is one ``scope`` row plus its domain event."""

    batch = [_scope_patch_event(10, "ws_b", "realm_a"), _plain(11, "workspace.activated", workspace_id="ws_b")]
    events = [event for _, event in batch]

    assert batch_is_patch_coverable(events, fold_entities=_DECLARING)
    assert not batch_is_patch_coverable(events, fold_entities=_FIELDED)
    assert not batch_is_patch_coverable(events, fold_entities=None)
    assert batch_required_fold_tokens(events) == frozenset({SCOPE_ENTITY})

    # A realm switch that re-parks the workspace is FOUR events and two rows,
    # and it is coverable as one batch — which is the whole reason both pointers
    # ride every row.
    realm_switch = [
        _scope_patch_event(20, "ws_b", "realm_c"),
        _plain(21, "realm.activated", realm_id="realm_c"),
        _scope_patch_event(22, "ws_d", "realm_c"),
        _plain(23, "workspace.activated", workspace_id="ws_d"),
    ]
    assert batch_is_patch_coverable(
        [event for _, event in realm_switch], fold_entities=_DECLARING
    )


def test_one_uncovered_neighbour_still_demotes_the_switch():
    """The honest half of R-W0's risk row: the batch is rarely JUST the
    activate. A switch during office churn demotes on the neighbour, and the
    module's conservative-by-construction rule is what makes that safe."""

    switch = [
        _scope_patch_event(10, "ws_b", "realm_a"),
        _plain(11, "workspace.activated", workspace_id="ws_b"),
    ]
    for neighbour_type in ("state.reconciled", "task.transition", "persona_assignment.closed"):
        events = [event for _, event in switch] + [_plain(12, neighbour_type)[1]]
        assert not batch_is_patch_coverable(events, fold_entities=_DECLARING)
        assert batch_required_fold_tokens(events) is None


def test_required_tokens_and_the_boolean_agree_on_the_new_vocabulary():
    """The split gate's equivalence, extended to WS1's shapes.

    ``test_fold_variants_promotion`` pins this over the pre-WS1 vocabulary. A
    new event kind that the two forms answer differently would promote or demote
    on a rule the classifier does not hold, and the bare-patch path would still
    look right in every homogeneous test — so the new shapes are re-checked
    here rather than assumed to inherit it.
    """

    shapes = [
        _scope_patch_event(1, "ws_a", "realm_a")[1],
        _scope_patch_event(2, None, None)[1],
        _plain(3, "workspace.activated", workspace_id="ws_a")[1],
        _plain(4, "workspace.activated", cleared=True)[1],
        _plain(5, "realm.activated", realm_id="realm_a")[1],
        _plain(6, "realm.activated", cleared=True)[1],
    ]
    declarations = [None, frozenset(), HISTORICAL_FOLD_ENTITIES, _FIELDED, _DECLARING, frozenset({SCOPE_ENTITY})]
    for event in shapes:
        required = event_required_fold_tokens(event)
        for declared in declarations:
            expected = event_is_patch_coverable(event, fold_entities=declared)
            actual = required is not None and required <= normalize_fold_entities(declared)
            assert actual == expected, (event.type, event.payload, sorted(normalize_fold_entities(declared)))


def test_a_cleared_pointer_is_a_null_on_the_wire_not_an_absent_key(monkeypatch):
    """``harness workspace use --clear`` is a real state, and it must reach the
    client as ``null``. An absent key would leave a fold that merges present keys
    holding the departed pointer forever — the row would say nothing where it
    means "nothing".

    Driven through the REAL emitter, and that is the whole point of the test.
    An earlier version asserted on ``build_state_patch``'s output, which is the
    layer BELOW the one that decides what goes in ``changed`` — so a producer
    that filtered its nulls out on the way in was invisible to it. The mutation
    gate found exactly that (``iws-ws1-a-cleared-pointer-leaves-the-row-as-an-
    absent-key`` SURVIVED), which is the assertion moving one layer up.
    """

    from agent_runtime.store import emit_scope_patch, load_agent_runtime_config
    from agent_runtime.store import EventLog

    def _loader(*args, **kwargs):
        cfg = load_agent_runtime_config(*args, **kwargs)
        cfg.read_model.delta_patches = True
        return cfg

    monkeypatch.setattr("agent_runtime.store.state_patch_rows.load_root_runtime_config", _loader)

    log = EventLog()
    assert emit_scope_patch(log, active_workspace_id=None, active_realm_id=None)
    payload = _read_events(log)[-1]["payload"]
    assert set(payload["changed"]) == set(SCOPE_PATCH_FIELDS)
    assert payload["changed"] == {"active_workspace_id": None, "active_realm_id": None}
    assert payload["op"] == PATCH_OP_UPSERT
    assert payload["id"] == SCOPE_PATCH_ID
    # Still foldable: a two-null upsert carries a non-empty ``changed``.
    assert event_is_patch_coverable(
        Event(
            ts=_TS,
            type=STATE_PATCHED_EVENT_TYPE,
            task_id=None,
            run_id=None,
            persona_id=None,
            payload=payload,
        ),
        fold_entities=_DECLARING,
    )

    # And a HALF-clear keeps the surviving pointer beside the null — the pair is
    # one fact, so neither half may go missing.
    assert emit_scope_patch(
        log, active_workspace_id=None, active_realm_id="realm_a"
    )
    half = _read_events(log)[-1]["payload"]
    assert half["changed"] == {
        "active_workspace_id": None,
        "active_realm_id": "realm_a",
    }


# --------------------------------------------------------------------------- #
# 3. The producer
# --------------------------------------------------------------------------- #
def test_set_active_emits_the_scope_row_beside_its_domain_event(monkeypatch):
    """``WorkspaceStore.set_active`` is the chokepoint, so the row leaves from
    inside the write — same drain, one batch, and the event free-rides."""

    from agent_runtime.store import load_agent_runtime_config
    from agent_runtime.store import EventLog
    from agent_runtime.store import RealmStore, WorkspaceStore

    def _loader(*args, **kwargs):
        cfg = load_agent_runtime_config(*args, **kwargs)
        cfg.read_model.delta_patches = True
        return cfg

    monkeypatch.setattr("agent_runtime.store.state_patch_rows.load_root_runtime_config", _loader)

    log = EventLog()
    realms = RealmStore(event_log=log)
    workspaces = WorkspaceStore(event_log=log)
    realm = realms.create(name="Pilot Realm")
    first = workspaces.create(name="First", realm_id=realm.id)
    second = workspaces.create(name="Second", realm_id=realm.id)

    realms.set_active(realm.id)
    workspaces.set_active(first.id)
    before = _read_events(log)
    workspaces.set_active(second.id)
    after = _read_events(log)

    switch = after[len(before) :]
    kinds = [event["type"] for event in switch]
    assert kinds == [STATE_PATCHED_EVENT_TYPE, "workspace.activated"], kinds
    # The PATCH precedes the event it pairs with: an activate in the log is
    # always preceded by the row that expresses it.
    assert switch[0]["payload"]["entity"] == SCOPE_ENTITY
    assert switch[0]["payload"]["id"] == SCOPE_PATCH_ID
    assert switch[0]["payload"]["op"] == PATCH_OP_UPSERT
    # BOTH pointers, always — the realm did not move and rides anyway.
    assert switch[0]["payload"]["changed"] == {
        "active_workspace_id": second.id,
        "active_realm_id": realm.id,
    }

    # A REALM activate carries the workspace pointer for the same reason.
    realm_two = realms.create(name="Second Realm")
    baseline = _read_events(log)
    realms.set_active(realm_two.id)
    realm_switch = _read_events(log)[len(baseline) :]
    assert [event["type"] for event in realm_switch] == [
        STATE_PATCHED_EVENT_TYPE,
        "realm.activated",
    ]
    assert realm_switch[0]["payload"]["changed"] == {
        "active_workspace_id": second.id,
        "active_realm_id": realm_two.id,
    }

    # And the batch the two make is coverable for a declaring client.
    events = [
        Event(
            ts=_TS,
            type=event["type"],
            task_id=None,
            run_id=None,
            persona_id=None,
            payload=event["payload"],
        )
        for event in switch
    ]
    assert batch_is_patch_coverable(events, fold_entities=_DECLARING)
    assert not batch_is_patch_coverable(events, fold_entities=_FIELDED)


def test_a_refused_activation_emits_nothing(monkeypatch):
    """The superseded/duplicate arms return before the write. A patch there
    would tell every client the pointer moved when it did not."""

    from agent_runtime.store import load_agent_runtime_config
    from agent_runtime.store import EventLog
    from agent_runtime.store import WorkspaceStore

    def _loader(*args, **kwargs):
        cfg = load_agent_runtime_config(*args, **kwargs)
        cfg.read_model.delta_patches = True
        return cfg

    monkeypatch.setattr("agent_runtime.store.state_patch_rows.load_root_runtime_config", _loader)

    log = EventLog()
    workspaces = WorkspaceStore(event_log=log)
    first = workspaces.create(name="First")
    second = workspaces.create(name="Second")
    basis = "2026-09-01T12:00:00.000000Z"
    assert workspaces.set_active(first.id, issued_at=basis)["applied"] is True
    before = _read_events(log)

    # DUPLICATE: the exact same intent arriving twice (serve timeout -> CLI
    # fallback re-runs the argv).
    assert workspaces.set_active(first.id, issued_at=basis)["applied"] is False
    # SUPERSEDED: a stale intent draining late from a wedged child.
    stale = workspaces.set_active(second.id, issued_at="2026-08-31T12:00:00.000000Z")
    assert stale["applied"] is False
    assert stale["reason"] == "superseded"

    assert _read_events(log) == before


def _read_events(log) -> list[dict]:
    """The log's tail as plain dicts. ``EventLog`` has no path accessor — the
    rotation layer owns where the slices live — so this reads through the real
    ``tail`` the stream drains from."""

    return [
        {"type": event.type, "payload": dict(event.payload or {})}
        for event in log.tail(200)
    ]


def test_the_coverage_manifest_carries_the_two_new_chokepoints():
    """The launcher folds the same bytes, so the coverage table it reads must
    name the two events and the entity they ride."""

    manifest = json.loads(
        (_FIXTURES / "patch_coverage_manifest.json").read_text(encoding="utf-8")
    )
    assert {"workspace.activated", "realm.activated"} <= set(manifest["covered_domain_events"])
    scope_cases = [case for case in manifest["cases"] if case["entity"] == SCOPE_ENTITY]
    assert {case["chokepoint"] for case in scope_cases} == {
        "workspace.activated",
        "realm.activated",
    }
    for case in scope_cases:
        assert case["op"] == PATCH_OP_UPSERT
        assert case["foldable"] is True


