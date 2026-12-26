"""The unaimed-placement lattice, and its cross-repo agreement (plan S1/D2).

Two halves, deliberately separated:

* the POLICY's own properties — determinism, wrapping, folder scope, lane
  offset, termination — proved here against the lattice rather than against
  magic numbers;
* the AGREEMENT with the launcher's ``MissionOfficePlacementPolicy``, driven by
  ``tests/fixtures/office_layout/cases.json``, which the launcher commits
  byte-identically and drives through its own test.

The second half is the one that matters for D2: hermes owns the policy and the
launcher keeps a prediction, so a case file that only one repo could satisfy
would put the two back in the silent-disagreement state the plan exists to end.
The fixture's README states the update rule.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import pytest

from agent_runtime.office import layout_policy as policy

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "office_layout"

def _fixture() -> dict:
    return json.loads((FIXTURES / "cases.json").read_text(encoding="utf-8"))


# ── the cross-repo pin ───────────────────────────────────────────────────────


def test_manifest_pins_fixture_bytes():
    """KILLING MUTATION: edit ``cases.json`` without renewing its digest and this reds."""

    manifest = (FIXTURES / "MANIFEST.sha256").read_text(encoding="utf-8")
    entries = dict(
        reversed(line.split("  ", 1)) for line in manifest.strip().splitlines()
    )
    assert set(entries) == {"cases.json"}
    for name, digest in entries.items():
        actual = hashlib.sha256((FIXTURES / name).read_bytes()).hexdigest()
        assert actual == digest, (
            f"{name} drifted from MANIFEST.sha256: its README says how to change a case"
        )


def _declared_lattice_constants() -> dict[str, float]:
    """Every numeric constant the policy MODULE declares, keyed as the fixture
    keys them.

    Derived from the imported module object, never from its source text — the
    banned antipattern, and unnecessary here: Python hands over the same
    enumeration at runtime that the launcher's mirror has to scan `static
    const` declarations to get. `NO_LANE` (a tuple) and the two folder names
    (strings) are not lattice numbers and are not pinned by the fixture; `bool`
    is excluded explicitly because it is an `int` subclass and a future
    feature flag would otherwise be demanded of the case file.
    """

    return {
        name.lower(): value
        for name, value in vars(policy).items()
        if name.isupper()
        and not name.startswith("_")
        and type(value) in (int, float)
    }


def test_the_fixture_pins_every_constant_this_module_spends():
    """A case file whose constants had drifted from the code would still pass
    every case — it would simply be describing a different lattice. This is the
    join: the numbers the launcher mirrors are the numbers this module uses.

    DERIVED, not restated. The seven names used to be typed out here, which
    made this test answer "do these seven agree" and never "are these seven all
    of them" — an eighth constant could join the policy, be spent by the scan,
    and leave the cross-repo file describing a lattice the launcher would then
    mirror incompletely. The launcher's half of this pin was rebuilt the same
    way on 2026-09-04 (`mission_office_placement_policy_test.dart`); this is the
    hermes mirror, one enumeration per side.

    KILLING MUTATIONS, both directions: change ``ORIGIN_Y`` by 0.1 (here or in
    the Dart) and this reds naming the constant; add ``SHELF_SPACING = 2.0`` to
    the policy and it reds naming that, before any case has to be read.
    """

    declared = _declared_lattice_constants()

    assert len(declared) >= 7, declared
    assert _fixture()["constants"] == declared


def test_the_case_list_is_not_empty_and_names_the_shapes_S1_requires():
    """Anti-vacuity. Every case assertion below is a ``for`` over the file, so a
    file that failed to load — or a schema change that emptied ``cases`` —
    would pass them all. The named set is S1's done-when list; a fixture that
    silently lost one of them must red rather than run shorter.
    """

    doc = _fixture()
    assert doc["schema_version"] == 1
    names = [case["name"] for case in doc["cases"]]
    assert len(names) == len(set(names)), names
    assert {
        "empty_floor",
        "occupied_origin_steps_up_one_full_row",
        "full_first_column_wraps",
        "hidden_item_blocks",
        "desk_lane_offset",
        "off_lattice_item_blocks_its_nearest_slot",
        "boundary_item_at_exact_radius",
        "pigeonhole_200_occupied",
        "blank_folder_falls_back_to_kind",
    } <= set(names), names


@pytest.mark.parametrize("case", _fixture()["cases"], ids=lambda c: c["name"])
def test_every_fixture_case_resolves_to_its_slot(case):
    """THE cross-repo assertion, one test per case so a failure names the shape.

    Compared within the fixture's own tolerance rather than exactly: the
    launcher stores positions as 32-bit floats, so ``6.4`` is ``6.400000095…``
    there and a 25-row scan accumulates about ``1e-6``. ``1e-4`` sits four
    orders above that and four below the smallest gap this lattice produces.
    """

    tolerance = _fixture()["tolerance"]

    # The kind→lane mapping is part of the agreement, not a launcher detail: a
    # repo that resolved a desk onto the agent lattice would answer every case
    # correctly and still stack the first unaimed desk under the first agent.
    assert policy.folder_for_kind(case["kind"]) == case["folder"]
    assert list(policy.lane_offset_for_kind(case["kind"])) == case["lane_offset"]

    occupied = policy.occupied_item_positions(case["items"], folder=case["folder"])
    slot = policy.next_free_slot(occupied, lane_offset=tuple(case["lane_offset"]))

    expected = case["expected"]
    assert math.isclose(slot[0], expected[0], abs_tol=tolerance), (case["name"], slot)
    assert math.isclose(slot[1], expected[1], abs_tol=tolerance), (case["name"], slot)


@pytest.mark.parametrize("case", _fixture()["cases"], ids=lambda c: c["name"])
def test_every_fixture_slot_is_genuinely_free(case):
    """The fixture's ``expected`` is data, and data can be wrong. This is the
    independent check on it: whatever slot the file names, nothing in the
    case's own floor may be sitting within the occupancy radius of it.

    Without this, a case authored with a mistyped expectation would be
    satisfied by both repos agreeing on the wrong answer.
    """

    occupied = policy.occupied_item_positions(case["items"], folder=case["folder"])
    x, y = case["expected"]
    for ox, oy in occupied:
        assert math.hypot(x - ox, y - oy) >= policy._CROWDED_RADIUS, case["name"]


def _resolve_case(case: dict) -> tuple[float, float]:
    """One case through the live policy: ``next_free_slot`` over the kind's folder
    scan and lane, with the actor flattening skipped, because a case gives
    already-flat items.

    The folder and the lane come from the POLICY, not from the case's own
    ``folder`` / ``lane_offset`` fields. Those two fields are the launcher's
    prediction of what the policy resolves, asserted against it by
    ``test_every_fixture_case_resolves_to_its_slot``; feeding them back in here
    would route the scan around ``DESK_LANE_OFFSET`` and leave the perturbation
    sweep below unable to see it move — measured, on the first run of that
    sweep.
    """

    occupied = policy.occupied_item_positions(
        case["items"], folder=policy.folder_for_kind(case["kind"])
    )
    return policy.next_free_slot(
        occupied, lane_offset=policy.lane_offset_for_kind(case["kind"])
    )


@pytest.mark.parametrize("constant", sorted(_declared_lattice_constants()))
def test_moving_a_constant_moves_at_least_one_case(constant, monkeypatch):
    """The other half of the join, and the one nothing forced before.

    ``test_the_fixture_pins_every_constant_this_module_spends`` proves every
    constant is IN the file. It cannot prove the file EXERCISES one: a constant
    the case list never bends around is pinned by name and unpinned in effect,
    so the two repos could disagree about it and every case would still pass on
    both sides. This requires the cases to notice.

    Perturb ONE constant, re-run every case, and demand some case move. The
    unperturbed run is asserted to reproduce every ``expected`` first, so a
    sweep that moved nothing because the harness itself was broken reds as a
    broken harness rather than as a satisfied gate.

    ``ROWS_PER_COLUMN`` is perturbed by a whole row and the rest by a distance
    well above the fixture's ``1e-4`` tolerance: a perturbation smaller than the
    tolerance would be invisible by construction and would make this test
    vacuous for the constant it is least able to check.

    KILLING MUTATION: delete ``boundary_item_at_exact_radius`` from the case
    file and the ``occupancy_radius`` parametrization reds — measured, that case
    is the ONLY one of the thirteen whose slot moves when the radius does. The
    margins vary widely and were measured rather than assumed: origin_x /
    origin_y move 13 cases, row_spacing 9, desk_lane_offset 3, column_spacing
    and rows_per_column 2 each, occupancy_radius 1.
    """

    cases = _fixture()["cases"]
    tolerance = _fixture()["tolerance"]
    baseline = {case["name"]: _resolve_case(case) for case in cases}

    for case in cases:
        expected = case["expected"]
        slot = baseline[case["name"]]
        assert math.isclose(slot[0], expected[0], abs_tol=tolerance), case["name"]
        assert math.isclose(slot[1], expected[1], abs_tol=tolerance), case["name"]

    name = constant.upper()
    current = getattr(policy, name)
    # A whole row for the integer, a visible distance for the spacings. Both
    # are far outside the fixture's tolerance, which is what makes "nothing
    # moved" a statement about the CASES rather than about the nudge.
    monkeypatch.setattr(
        policy, name, current + 1 if isinstance(current, int) else current + 0.5
    )

    moved = [
        case["name"]
        for case in cases
        if not (
            math.isclose(
                _resolve_case(case)[0], baseline[case["name"]][0], abs_tol=tolerance
            )
            and math.isclose(
                _resolve_case(case)[1], baseline[case["name"]][1], abs_tol=tolerance
            )
        )
    ]

    assert moved, (
        f"moving {name} changed no case's resolved slot, so the cross-repo file "
        "pins this constant by NAME and by nothing else — the two repos could "
        "disagree about it and every case would pass on both sides. Add a case "
        "that bends around it."
    )


# ── the policy's own properties ──────────────────────────────────────────────


def test_an_empty_floor_lands_on_the_lattice_origin():
    assert policy.next_free_slot([]) == policy.slot_at(0, 0)


def test_the_scan_is_deterministic():
    occupied = [policy.slot_at(0, 0), policy.slot_at(0, 2)]
    first = policy.next_free_slot(occupied)
    for _ in range(5):
        assert policy.next_free_slot(occupied) == first


def test_the_scan_fills_the_gap_rather_than_appending():
    occupied = [policy.slot_at(0, 0), policy.slot_at(2, 0)]
    assert policy.next_free_slot(occupied) == policy.slot_at(1, 0)


def test_forty_sequential_placements_never_collide():
    """The property that matters at the surface: pressing "place" repeatedly
    must not pile agents onto one spot, which is exactly what a fixed point or
    a viewport centre would do.
    """

    placed: list[policy.Point] = []
    for _ in range(40):
        placed.append(policy.next_free_slot(placed))
    for i, a in enumerate(placed):
        for b in placed[i + 1 :]:
            assert math.hypot(a[0] - b[0], a[1] - b[1]) >= policy._CROWDED_RADIUS, (
                a,
                b,
            )


def test_the_lane_offset_is_applied_inside_the_scan_not_to_the_result():
    """Shifting the winning slot AFTERWARDS would test occupancy at a point the
    placement never lands on. Proof: a desk sitting on the desk lane's origin
    must push the next desk along the LANE, not off a base-lattice answer.
    """

    lane = policy.lane_offset_for_kind("desk")
    occupied = [policy.slot_at(0, 0, lane_offset=lane)]
    assert policy.next_free_slot(occupied, lane_offset=lane) == policy.slot_at(
        1, 0, lane_offset=lane
    )


def test_a_blocked_first_column_still_terminates_and_returns_something_free():
    """Every lattice slot of column 0 blocked by off-lattice drags — the scan
    must still return, and return a genuinely free point.
    """

    occupied = [
        (policy.slot_at(r, 0)[0] + 0.05, policy.slot_at(r, 0)[1] + 0.05)
        for r in range(policy.ROWS_PER_COLUMN)
    ]
    x, y = policy.next_free_slot(occupied)
    for ox, oy in occupied:
        assert math.hypot(x - ox, y - oy) >= policy.OCCUPANCY_RADIUS


def test_an_item_exactly_at_the_occupancy_radius_does_not_block():
    """KILLING MUTATION: ``<`` → ``<=`` in ``_is_blocked``, claim ``s9-occupancy-predicate-is-strict`` in
    ``tests/mutation_claims.json``."""

    radius = policy.OCCUPANCY_RADIUS
    assert policy._is_blocked((0.0, 0.0), [(radius, 0.0)], radius) is False
    # One step inside does block, so the line above is a boundary and not a predicate that never fires.
    assert policy._is_blocked((0.0, 0.0), [(math.nextafter(radius, 0.0), 0.0)], radius) is True


#: The map's floor (Eternia's ``BuiltInMaps.floor``): 18 to each side of the origin, 14 up and down.
FLOOR = (18.0, 14.0)
#: "Research Assistant" at the name's size, the wider of the two faces measured (Inter 600).
LONG_NAME = 4.2


def test_a_room_filled_by_pressing_place_shows_every_name_and_stays_on_the_floor():
    """KILLING MUTATIONS: the row step back to 1.6 and a name lies over a figure; the column back to 1.4 and two names
    run together; eight rows and the column leaves the floor."""

    needed = policy._FIGURE_HEIGHT + policy._NAME_GAP + policy._NAME_LINE
    placed: list[policy.Point] = []
    for _ in range(25):
        placed.append(policy.next_free_slot(placed))
    for i, (x, y) in enumerate(placed):
        assert abs(x) <= FLOOR[0] and abs(y) <= FLOOR[1]
        for other in placed[i + 1 :]:
            assert abs(x - other[0]) >= LONG_NAME or abs(y - other[1]) >= needed, (x, y, other)


def test_a_large_team_stands_closer_on_the_floor_before_anybody_leaves_it():
    """KILLING MUTATION: skip the second look and the 26th stands beyond the floor's edge."""

    def on_floor(slot):
        return abs(slot[0]) <= FLOOR[0] and abs(slot[1]) <= FLOOR[1]

    placed: list[policy.Point] = []
    while on_floor(slot := policy.next_free_slot(placed)):
        assert all(math.dist(slot, other) >= 0.7 for other in placed)
        placed.append(slot)
        assert len(placed) < 1000
    # 104 stood there at the earlier spacing. The first one beyond the edge is clear of everybody.
    assert len(placed) >= 104
    assert all(math.dist(slot, other) >= policy.OCCUPANCY_RADIUS for other in placed)


def test_the_occupancy_radius_leaves_the_next_slot_free():
    assert policy.OCCUPANCY_RADIUS < min(policy.ROW_SPACING, policy.COLUMN_SPACING)


@pytest.mark.parametrize("shift", (0.0, 0.7, 1.5))
def test_off_lattice_items_never_use_up_the_scan(shift):
    """Items between the slots block several each; a free one is still found inside the scan."""

    occupied = [
        (x + shift, y - shift)
        for x, y in (policy.slot_at(r, c) for c in range(12) for r in range(policy.ROWS_PER_COLUMN))
    ]
    assert not policy._is_blocked(policy.next_free_slot(occupied), occupied, policy._CROWDED_RADIUS)


# ── the store-shaped entry point ─────────────────────────────────────────────


def test_occupied_positions_flattens_actors_the_way_the_store_hands_them_over():
    """``OfficeStore.scan_actors`` returns ACTORS, and one actor file holds
    several scene items (an agent placement plus its coupled desk). The
    flattening lives in the policy so no caller has to know that — and so no
    caller can flatten it differently.
    """

    from agent_runtime.vocabulary import OfficeActor, OfficeItem

    actors = [
        OfficeActor(
            actor_key="personainst_qa",
            workspace_id="ws",
            persona_id="qa",
            items=[
                OfficeItem(
                    item_id="personainst_qa",
                    persona_id="qa",
                    kind="agent",
                    position=[0.0, 0.0],
                    folder="Agents",
                ),
                OfficeItem(
                    item_id="desk-personainst_qa",
                    persona_id="qa",
                    kind="desk",
                    position=[0.7, 0.7],
                    folder="Desks",
                ),
            ],
        )
    ]

    desk_lane = policy.lane_offset_for_kind("desk")
    assert policy.occupied_positions(actors, folder="Agents") == [policy.slot_at(0, 0)]
    assert policy.occupied_positions(actors, folder="Desks") == [
        policy.slot_at(0, 0, lane_offset=desk_lane)
    ]


def test_a_stored_blank_folder_is_scanned_as_its_kinds_default():
    """``office_store._normalize_item`` persists ``folder: ""`` for an item
    written without one. The launcher's decoder substitutes the kind's default
    at READ time, so a policy scanning the raw string would miss this blocker
    here and see it there.
    """

    from agent_runtime.vocabulary import OfficeActor, OfficeItem

    actors = [
        OfficeActor(
            actor_key="personainst_qa",
            workspace_id="ws",
            persona_id="qa",
            items=[
                OfficeItem(
                    item_id="legacy",
                    persona_id="qa",
                    kind="agent",
                    position=[0.0, 0.0],
                    folder="",
                )
            ],
        )
    ]

    assert policy.occupied_positions(actors, folder="Agents") == [policy.slot_at(0, 0)]
    assert policy.occupied_positions(actors, folder="Desks") == []


def test_an_unreadable_position_is_skipped_rather_than_crashing_the_scan():
    """A corrupt item must not take the whole placement down with it: the slot
    it would have blocked is simply free, which is the same answer the office
    projection already gives for an actor file it cannot decode.
    """

    items = [
        {"kind": "agent", "folder": "Agents", "position": None},
        {"kind": "agent", "folder": "Agents", "position": ["x", "y"]},
        {"kind": "agent", "folder": "Agents", "position": [float("nan"), 0.0]},
        {"kind": "agent", "folder": "Agents", "position": [-5.0, 6.4]},
    ]
    assert policy.occupied_item_positions(items, folder="Agents") == [(-5.0, 6.4)]
