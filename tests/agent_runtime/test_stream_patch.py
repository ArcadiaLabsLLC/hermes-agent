"""S7-A wire goldens: op-based state-patch stream frames (flagged, dark).

Covers the S7-A wire contract:

* flag off (default) → the stream is BYTE-IDENTICAL to today; every batch is a
  full-core delta frame, never a ``patch`` frame (the flag-off inertness golden);
* flag on + a coverable batch (steer/profile ``upsert``, incident/instance
  ``remove``) → a v2 ``patch`` frame carrying the op entries and NO core,
  base_offset chaining to the prior watermark;
* flag on + an UNCOVERED event in the batch (task transition's ``refresh`` op +
  its assignment-close fan-out, a reconcile, a planning-style mutation) → the
  honest fallback: a full-core delta frame;
* an explicit ``resync`` request → a full core even for a coverable batch.

Plus the cross-repo ``patch*.json`` fixtures + manifest pins.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone, UTC
from pathlib import Path


from agent_runtime.store import EventLog
from agent_runtime.vocabulary import Event
from agent_runtime.patch_coverage import (
    batch_is_patch_coverable,
    event_is_patch_coverable,
    state_patch_is_foldable,
)
from agent_runtime.store import (
    PATCH_OP_REFRESH,
    PATCH_OP_REMOVE,
    PATCH_OP_UPSERT,
    STATE_PATCHED_EVENT_TYPE,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "stream_frames"


def _op_event(offset: int, entity: str, entity_id: str, op: str, changed: dict | None = None) -> tuple[int, Event]:
    payload = {"entity": entity, "id": entity_id, "op": op}
    if changed is not None:
        payload["changed"] = changed
    return offset, Event(
        ts=datetime(2026, 7, 16, 12, 0, 1, tzinfo=UTC),
        type=STATE_PATCHED_EVENT_TYPE,
        task_id=None, run_id=None, persona_id=None, payload=payload,
    )


def _plain_event(offset: int, event_type: str) -> tuple[int, Event]:
    return offset, Event(
        ts=datetime(2026, 7, 16, 12, 0, 2, tzinfo=UTC),
        type=event_type, task_id="task_x", run_id=None, persona_id=None,
        payload={"fingerprint": "fp"},
    )


# --------------------------------------------------------------------------- #
# Coverage classifier (pure) — op-based
# --------------------------------------------------------------------------- #
def test_upsert_and_remove_are_foldable_refresh_is_not():
    assert state_patch_is_foldable(
        {"entity": "persona_instance", "id": "p", "op": "upsert", "changed": {"model": "x", "effective_model": "x"}}
    )
    assert state_patch_is_foldable({"entity": "incident", "id": "i", "op": "remove"})
    # A refresh is the accounted "too big to fold" → NOT foldable (forces a core).
    assert not state_patch_is_foldable({"entity": "task", "id": "t", "op": "refresh"})
    # An upsert with an empty/absent changed is malformed → not foldable.
    assert not state_patch_is_foldable({"entity": "persona_instance", "id": "p", "op": "upsert", "changed": {}})
    assert not state_patch_is_foldable({"entity": "persona_instance", "id": "p", "op": "upsert"})
    # A payload with no op is not foldable.
    assert not state_patch_is_foldable({"entity": "x", "id": "y", "changed": {"a": 1}})


def test_covered_batch_vs_uncovered_batch():
    steer = _op_event(10, "persona_instance", "p", PATCH_OP_UPSERT, {"steered_by": ["a"], "spawned_by": "a"})
    steer_domain = _plain_event(11, "persona_instance.steered")
    assert batch_is_patch_coverable([e for _, e in [steer, steer_domain]])
    # A remove batch (incident close + its domain event) is coverable.
    close = _op_event(12, "incident", "i", PATCH_OP_REMOVE)
    close_domain = _plain_event(13, "incident.closed")
    assert batch_is_patch_coverable([e for _, e in [close, close_domain]])
    # A single uncovered event (reconcile / task transition / refresh) demotes it.
    reconcile = _plain_event(14, "state.reconciled")
    assert not batch_is_patch_coverable([e for _, e in [steer, reconcile]])
    refresh = _op_event(15, "task", "t", PATCH_OP_REFRESH)
    assert not batch_is_patch_coverable([e for _, e in [steer, refresh]])
    assert not event_is_patch_coverable(_plain_event(16, "task.transition")[1])
    # persona_assignment domain events are NOT foldable (no keyed section).
    assert not event_is_patch_coverable(_plain_event(17, "persona_assignment.closed")[1])
    assert not batch_is_patch_coverable([])


# --------------------------------------------------------------------------- #
# Cross-repo fixtures (byte-pinned; launcher mirrors them)
# --------------------------------------------------------------------------- #
_PATCH_FIXTURES = {
    "patch.json": ("upsert", {"seq", "ts", "entity", "id", "op", "changed"}),
    "patch_upsert_profile.json": ("upsert", {"seq", "ts", "entity", "id", "op", "changed"}),
    "patch_remove.json": ("remove", {"seq", "ts", "entity", "id", "op"}),
}


def test_patch_fixtures_manifest_and_shape():
    manifest = (FIXTURES / "MANIFEST.sha256").read_text(encoding="utf-8")
    entries = dict(reversed(line.split("  ", 1)) for line in manifest.strip().splitlines())
    for name, (op, keys) in _PATCH_FIXTURES.items():
        assert name in entries, f"{name} missing from MANIFEST.sha256"
        actual = hashlib.sha256((FIXTURES / name).read_bytes()).hexdigest()
        assert actual == entries[name], f"{name} drifted from MANIFEST.sha256 (cross-stack pin)"

        frame = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
        assert frame["type"] == "patch"
        assert frame["schema_version"] == 2
        assert "core" not in frame
        assert {"base_offset", "patches", "coalesced_count", "watermark"} <= set(frame)
        assert frame["watermark"]["event_offset"] > frame["base_offset"]
        ((patch,)) = frame["patches"]
        assert patch["op"] == op
        assert set(patch) == keys


def test_coverage_manifest_agrees_with_classifier():
    """The cross-repo coverage golden (plan §S7-A, item 3): the byte-pinned
    ``patch_coverage_manifest.json`` (the launcher folds the SAME bytes) must
    agree with hermes's live op/coverage classifier — the lockstep guard."""

    from agent_runtime.patch_coverage import COVERED_DOMAIN_EVENT_TYPES
    from agent_runtime.store import FOLDABLE_PATCH_OPS

    name = "patch_coverage_manifest.json"
    entries = dict(
        reversed(line.split("  ", 1))
        for line in (FIXTURES / "MANIFEST.sha256").read_text(encoding="utf-8").strip().splitlines()
    )
    assert hashlib.sha256((FIXTURES / name).read_bytes()).hexdigest() == entries[name], (
        "patch_coverage_manifest.json drifted from MANIFEST.sha256 (cross-stack pin)"
    )
    manifest = json.loads((FIXTURES / name).read_text(encoding="utf-8"))

    assert set(manifest["foldable_ops"]) == set(FOLDABLE_PATCH_OPS)
    assert set(manifest["covered_domain_events"]) == set(COVERED_DOMAIN_EVENT_TYPES)
    for case in manifest["cases"]:
        op = case["op"]
        if op is None:
            continue
        payload = {"entity": case["entity"], "id": "x", "op": op}
        if op == "upsert":
            payload["changed"] = {"field": "value"}
        assert state_patch_is_foldable(payload) is case["foldable"], case
        # Every covered domain event has a paired op case; a chokepoint-less case
        # (planning.write / incident.opened) is correctly NOT foldable.
        if case["chokepoint"].endswith((".steered", ".profile_updated", ".reaped", ".closed")):
            assert case["chokepoint"] in COVERED_DOMAIN_EVENT_TYPES


def test_every_covered_domain_event_is_registered_or_declared_historical():
    """S66: a fold vocabulary must not silently outlive its producer.

    ``COVERED_DOMAIN_EVENT_TYPES`` names domain events the launcher classifies.
    S65 de-registered two of them (``persona_instance.reaped``,
    ``incident.closed``) with their last writers, and the flat set could not
    tell those apart from the live entries — the same "wire that can only report
    a constant" class the ledger has hit repeatedly, one level down.

    The partition is now explicit and gated BOTH ways: a LIVE entry must have a
    registered contract (so a new entry cannot be invented without a producer,
    and a de-registration cannot be done out from under one), and a HISTORICAL
    entry must NOT be registered (so a resurrected contract forces the entry
    back onto the live half instead of sitting in the compatibility bucket).
    """

    from agent_runtime.vocabulary import event_catalog
    from agent_runtime.patch_coverage import (
        COVERED_DOMAIN_EVENT_TYPES,
        HISTORICAL_COVERED_DOMAIN_EVENT_TYPES,
        LIVE_COVERED_DOMAIN_EVENT_TYPES,
    )

    catalog = set(event_catalog())
    # Non-vacuity: the catalog really is populated and really does overlap.
    assert len(catalog) > 10, catalog
    assert LIVE_COVERED_DOMAIN_EVENT_TYPES

    assert LIVE_COVERED_DOMAIN_EVENT_TYPES <= catalog, (
        "a covered domain event lost its registered contract without being "
        "moved to HISTORICAL_COVERED_DOMAIN_EVENT_TYPES: "
        f"{sorted(LIVE_COVERED_DOMAIN_EVENT_TYPES - catalog)}"
    )
    assert HISTORICAL_COVERED_DOMAIN_EVENT_TYPES.isdisjoint(catalog), (
        "a historical fold entry is registered again — promote it back to "
        "LIVE_COVERED_DOMAIN_EVENT_TYPES: "
        f"{sorted(HISTORICAL_COVERED_DOMAIN_EVENT_TYPES & catalog)}"
    )
    # The two halves partition the exported set exactly — no third bucket, no
    # member that belongs to neither.
    assert (
        LIVE_COVERED_DOMAIN_EVENT_TYPES | HISTORICAL_COVERED_DOMAIN_EVENT_TYPES
    ) == COVERED_DOMAIN_EVENT_TYPES
    assert LIVE_COVERED_DOMAIN_EVENT_TYPES.isdisjoint(
        HISTORICAL_COVERED_DOMAIN_EVENT_TYPES
    )


def test_every_office_entity_the_coverage_authority_knows_is_scopable():
    """EG-1.3 (RD-H1) second witness: authority → scope, in a different file.

    The office push sink's scope test and the promotion vocabulary are two ends
    of one contract, and they forked once already: WV-H3 taught
    ``patch_coverage`` that ``office_surface`` may promote and left the sink's
    private ``office_actor``-only predicate alone, so a folder-only frame was
    dropped with neither a patch nor a resync (task #57).

    The sink test one file over pins scope → DELIVERY. This pins AUTHORITY →
    scope, and it is the half that catches the NEXT WV-H3: covering a new office
    entity without teaching ``office_patch_scope`` reds here even though no sink
    test for that entity exists yet. The enumeration therefore comes from
    ``patch_coverage``'s own namespace — the constants the promotion gate itself
    reads — never from a list this file maintains.

    Neither witness subsumes the other: the RD-H1 predicate mutant reds both, and
    the sink mutant cannot satisfy this one because it never calls the sink.

    The id SHAPE is left open on purpose. ``office_actor`` addresses a row under
    a workspace (``"<workspace_id>/<actor_key>"``) and ``office_surface``
    addresses the office row itself (a bare workspace id), so the requirement is
    that at least one of the two shapes places the row — not that a future entity
    must reuse either one. What is NOT negotiable is that some shape does.
    """

    from agent_runtime import patch_coverage
    from agent_runtime.state_patches import office_patch_scope

    office_entities = {
        value
        for name, value in vars(patch_coverage).items()
        if name.startswith("OFFICE_")
        and name.endswith("_ENTITY")
        and isinstance(value, str)
    }
    # Non-vacuity: the enumeration really did find the entities, so a green run
    # cannot mean "the loop below had nothing to check".
    assert {"office_actor", "office_surface"} <= office_entities, office_entities

    workspace = "ws_office_pilot"
    for entity in sorted(office_entities):
        placements = {
            "bare workspace id": office_patch_scope(
                {"entity": entity, "id": workspace, "op": "upsert", "changed": {"a": 1}}
            ),
            "workspace-prefixed id": office_patch_scope(
                {
                    "entity": entity,
                    "id": f"{workspace}/row_key",
                    "op": "upsert",
                    "changed": {"a": 1},
                }
            ),
        }
        assert workspace in placements.values(), (
            f"{entity!r} can be promoted by patch_coverage but "
            f"office_patch_scope places no id shape of it into a workspace, so "
            f"the office push sink would drop its frames with neither a patch "
            f"nor a resync — teach state_patches.office_patch_scope. Got "
            f"{placements}"
        )

    # The negative control, so "scopable" cannot degenerate into "returns the
    # id": a persona row is real state at its watermark and moves nothing a
    # one-workspace office projection holds, under EITHER id shape.
    assert office_patch_scope({"entity": "persona_instance", "id": workspace}) is None
    assert (
        office_patch_scope({"entity": "persona_instance", "id": f"{workspace}/x"}) is None
    )


def test_no_committed_patch_fixture_is_refused_by_the_new_builder_guard():
    """Regression fence: the guard moves no golden.

    Every committed ``patch*.json`` frame carries at least one row, so the
    builder's new refusal is unreachable for all of them — which is the property
    that lets this stage land without regenerating a cross-repo fixture.
    """

    goldens = sorted(FIXTURES.glob("patch*.json"))
    # Non-vacuity: the glob really did find the frame fixtures.
    assert len(goldens) >= 5, [p.name for p in goldens]
    for path in goldens:
        frame = json.loads(path.read_text(encoding="utf-8"))
        if frame.get("type") != "patch":
            continue
        assert frame["patches"], f"{path.name} would now be unbuildable"


def test_the_persona_chat_turn_token_gates_a_frame_not_a_covered_event():
    """Plan h-turn1 §2 C2: the turn's events stay UNCOVERED — the token buys the
    ``persona_chat_turn`` overlay, never patch-lane coverage — so a batch of them
    still answers ``None`` here and a subscriber that never declared the token is
    handed the core exactly as before.

    *Killing mutation:* add ``persona_chat.turn_started`` to the covered set (or
    gate it on the token) → ``batch_required_fold_tokens`` stops answering
    ``None`` → red.
    """

    from agent_runtime.patch_coverage import (
        LIVE_COVERED_DOMAIN_EVENT_TYPES,
        PERSONA_CHAT_TURN_CAPABILITY,
        batch_required_fold_tokens,
    )

    assert PERSONA_CHAT_TURN_CAPABILITY == "persona_chat_turn"
    turn_types = (
        "persona_chat.turn_started",
        "persona_chat.projected",
        "persona_chat.turn_ended",
        "run.progress",
    )
    assert not set(turn_types) & LIVE_COVERED_DOMAIN_EVENT_TYPES
    events = [
        Event(
            ts=datetime.now(UTC),
            type=event_type,
            task_id=None,
            run_id=None,
            persona_id="dev",
            payload={"root_chat_session_id": "persona_chat_personainst_dev_0123456789ab"},
            session_id="persona_chat_personainst_dev_0123456789ab",
        )
        for event_type in turn_types
    ]
    assert batch_required_fold_tokens(events) is None
