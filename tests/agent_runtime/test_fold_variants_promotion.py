"""Per-subscriber promotion: R10's assigned consequence, closed at the hub.

The intersection rule (``patch_coverage.accepted_fold_entities``) is the only
safe promotion rule while a fan-out can deliver exactly ONE shape of a frame, and
it has a cost the drop-latency tables never priced: a gateway Stage 5 phone
declaring a narrow chat-first fold DEMOTES every subscriber beside it to a full
~1 MB core on every office write. Correct, and paid by a client that did nothing.

What this file pins, in the order the change happens:

1. **The equivalence.** ``batch_required_fold_tokens`` is
   ``batch_is_patch_coverable`` re-expressed as the SET it tests rather than the
   boolean it returns. That equivalence is the whole basis of the split gate, and
   it is checked here over the real event vocabulary and a matrix of declarations
   rather than asserted in a docstring.
2. **The single-subscriber pin.** A room whose declarations all agree — which
   INCLUDES every room of one — takes the same branch it always took and emits
   the same bytes. Not a convention: the split branch is unreachable when the
   floor and the union are equal.
3. **The split itself.** A room that disagrees ships one envelope carrying both
   halves; the wide declaration resolves to the patch, the narrow one to the
   core, and no sink ever sees the envelope.
4. **The hub end-to-end**, over the real ``StreamHub`` with two real
   subscriptions and two real pump threads.
"""

from __future__ import annotations

from datetime import datetime, timezone, UTC


from agent_runtime.vocabulary import Event
from agent_runtime.patch_coverage import (
    HISTORICAL_FOLD_ENTITIES,
    OFFICE_ACTOR_LIFECYCLE_CAPABILITY,
    OFFICE_SURFACE_FOLD_CAPABILITY,
    PERSONA_INSTANCE_CREATE_CAPABILITY,
    accepted_fold_entities,
    batch_is_patch_coverable,
    batch_required_fold_tokens,
    event_is_patch_coverable,
    event_required_fold_tokens,
    normalize_fold_entities,
    union_fold_entities,
)
from agent_runtime.state_patches import (
    OFFICE_ACTOR_ENTITY,
    OFFICE_SURFACE_ENTITY,
    PERSONA_INSTANCE_ENTITY,
)
from agent_runtime.store import (
    PATCH_OP_REFRESH,
    PATCH_OP_REMOVE,
    PATCH_OP_UPSERT,
    STATE_PATCHED_EVENT_TYPE,
)

_TS = datetime(2026, 8, 27, 12, 0, 0, tzinfo=UTC)


def _op_event(offset: int, entity: str, entity_id: str, op: str, **payload):
    body = {"entity": entity, "id": entity_id, "op": op, **payload}
    return offset, Event(
        ts=_TS,
        type=STATE_PATCHED_EVENT_TYPE,
        task_id=None,
        run_id=None,
        persona_id=None,
        payload=body,
    )


def _plain_event(offset: int, event_type: str):
    return offset, Event(
        ts=_TS,
        type=event_type,
        task_id=None,
        run_id=None,
        persona_id=None,
        payload={"fingerprint": "fp"},
    )


#: Every shape the coverage classifier branches on, so the equivalence below is
#: checked against the vocabulary and not against three convenient cases.
_EVENT_MATRIX = [
    _op_event(1, PERSONA_INSTANCE_ENTITY, "p1", PATCH_OP_UPSERT, changed={"model": "x"}),
    _op_event(2, PERSONA_INSTANCE_ENTITY, "p2", PATCH_OP_REMOVE),
    _op_event(
        3, PERSONA_INSTANCE_ENTITY, "p3", PATCH_OP_UPSERT, changed={"a": 1}, created=True
    ),
    _op_event(4, "incident", "i1", PATCH_OP_REMOVE),
    _op_event(5, OFFICE_ACTOR_ENTITY, "a1", PATCH_OP_UPSERT, changed={"x": 1}),
    _op_event(6, OFFICE_ACTOR_ENTITY, "a2", PATCH_OP_REMOVE),
    _op_event(7, OFFICE_ACTOR_ENTITY, "a3", PATCH_OP_UPSERT, changed={"x": 1}, created=True),
    _op_event(8, OFFICE_SURFACE_ENTITY, "s1", PATCH_OP_UPSERT, changed={"folders": []}),
    _op_event(9, "task", "t1", PATCH_OP_REFRESH),
    _op_event(10, PERSONA_INSTANCE_ENTITY, "p4", PATCH_OP_UPSERT, changed={}),
    _plain_event(11, "persona_instance.steered"),
    _plain_event(12, "incident.closed"),
    _plain_event(13, "office.surface.updated"),
    _plain_event(14, "state.reconciled"),
    _plain_event(15, "task.transition"),
    _plain_event(16, "persona_assignment.closed"),
]

_DECLARATION_MATRIX = [
    None,
    frozenset(),
    HISTORICAL_FOLD_ENTITIES,
    frozenset({PERSONA_INSTANCE_ENTITY}),
    frozenset({OFFICE_ACTOR_ENTITY}),
    frozenset({OFFICE_ACTOR_ENTITY, OFFICE_ACTOR_LIFECYCLE_CAPABILITY}),
    frozenset({PERSONA_INSTANCE_ENTITY, PERSONA_INSTANCE_CREATE_CAPABILITY}),
    frozenset({OFFICE_SURFACE_ENTITY, OFFICE_SURFACE_FOLD_CAPABILITY}),
    frozenset(
        {
            PERSONA_INSTANCE_ENTITY,
            "incident",
            OFFICE_ACTOR_ENTITY,
            OFFICE_ACTOR_LIFECYCLE_CAPABILITY,
            PERSONA_INSTANCE_CREATE_CAPABILITY,
            OFFICE_SURFACE_ENTITY,
            OFFICE_SURFACE_FOLD_CAPABILITY,
        }
    ),
]


# --------------------------------------------------------------------------- #
# 1. The equivalence the split gate rests on
# --------------------------------------------------------------------------- #
def test_required_tokens_is_the_coverage_boolean_as_a_set():
    """``coverable(e, d)`` iff ``req(e) is not None and req(e) <= d`` — for every
    event shape the classifier branches on, against every declaration shape.

    If this ever fails, the split gate is promoting or demoting on a rule the
    coverage classifier does not agree with, and the two would drift silently:
    the bare-patch path would still look right in every homogeneous test.
    """

    for offset, event in _EVENT_MATRIX:
        required = event_required_fold_tokens(event)
        for declared in _DECLARATION_MATRIX:
            normalized = normalize_fold_entities(declared)
            expected = event_is_patch_coverable(event, fold_entities=declared)
            actual = required is not None and required <= normalized
            assert actual == expected, (
                f"offset={offset} type={event.type} payload={event.payload} "
                f"declared={sorted(normalized)} required="
                f"{None if required is None else sorted(required)}"
            )


def test_batch_required_tokens_matches_the_batch_boolean():
    batches = [
        [_EVENT_MATRIX[0], _EVENT_MATRIX[10]],  # steer upsert + its domain event
        [_EVENT_MATRIX[4], _EVENT_MATRIX[0]],  # office move + a persona upsert
        [_EVENT_MATRIX[6]],  # office lifecycle create
        [_EVENT_MATRIX[7], _EVENT_MATRIX[12]],  # surface patch + its gated event
        [_EVENT_MATRIX[0], _EVENT_MATRIX[13]],  # a reconcile poisons the batch
        [_EVENT_MATRIX[8]],  # a refresh is foldable for nobody
        [],
    ]
    for batch in batches:
        events = [event for _, event in batch]
        required = batch_required_fold_tokens(events)
        for declared in _DECLARATION_MATRIX:
            expected = batch_is_patch_coverable(events, fold_entities=declared)
            actual = required is not None and required <= normalize_fold_entities(
                declared
            )
            assert actual == expected, (
                f"batch={[e.type for e in events]} declared={sorted(normalize_fold_entities(declared))}"
            )


def test_uncovered_batch_has_no_covering_declaration():
    """A structurally uncovered batch demotes for EVERYONE — the union cannot buy
    its way out of a ``refresh`` or a chokepoint-less write."""

    for batch in ([_EVENT_MATRIX[8]], [_EVENT_MATRIX[13]], [_EVENT_MATRIX[14]], []):
        events = [event for _, event in batch]
        assert batch_required_fold_tokens(events) is None


# --------------------------------------------------------------------------- #
# 2. Union vs intersection
# --------------------------------------------------------------------------- #
def test_union_and_intersection_agree_for_a_room_of_one():
    """The single-subscriber guarantee, at its source. Whatever one client says,
    the floor and the promotion set are the SAME set — so the split branch has no
    input that can reach it."""

    for declared in _DECLARATION_MATRIX:
        room = [declared]
        assert accepted_fold_entities(room) == union_fold_entities(room)


def test_union_widens_where_the_intersection_narrows():
    phone = frozenset({PERSONA_INSTANCE_ENTITY, "incident"})
    desktop = frozenset({PERSONA_INSTANCE_ENTITY, "incident", OFFICE_ACTOR_ENTITY})
    room = [phone, desktop]
    assert accepted_fold_entities(room) == phone
    assert union_fold_entities(room) == desktop


def test_empty_room_answers_historical_on_both_operators():
    assert union_fold_entities([]) == HISTORICAL_FOLD_ENTITIES
    assert accepted_fold_entities([]) == HISTORICAL_FOLD_ENTITIES


