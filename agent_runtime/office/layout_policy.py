"""Where a placement goes when nobody pointed at the floor.

A drag on the Mission Office canvas carries a drop point — the operator aimed
at a spot. Every other door does not: ``runtime.agent.create`` with no
``position``, the launcher's
palette click-add, the agent browser's "Place in workspace". Those need a
position derived from the layout itself, and the two obvious answers are both
wrong: a fixed point stacks every placement onto the last one until the floor
is an unreadable pile, and a random point is not reproducible, so the same
gesture lands somewhere different each time and nothing can be tested.

So: a deterministic lattice scan returning the FIRST unoccupied slot, starting
at the world origin and climbing. Pure —
no store, no I/O, no clock — so the decision table is unit-testable directly
and the caller decides which actor set to feed it.

The cases in ``tests/fixtures/office_layout/cases.json`` pin the answers; its README says how to change them.
"""

from __future__ import annotations

from typing import Any, Iterable, Sequence

__layer__ = "policy"

#: First lattice column's world X. **World origin, by operator ruling
#: 2026-08-27**: an unaimed placement lands at ``(0, 0)`` and the operator looks
#: there for it. This used to be ``-5.0`` to match the office's own unaimed-drop
#: row; that band is a canvas convention, and the ruling is that the world origin
#: is the more predictable answer for a placement nobody aimed.
ORIGIN_X = 0.0

#: First lattice row's world Y. World origin, same ruling.
ORIGIN_Y = 0.0

# What Eternia's map draws, in the map's units: the tallest figure it accepts (character_bundle.dart
# minimumCharacterArtFillFraction, 1.4732 / 0.67), the gap over it (avatar_component.dart nameplateGapMeters), and
# one line of the name at normal text size (nameplate_component.dart worldFontSizeMeters 0.45, a line 1.33 as high).
_FIGURE_HEIGHT = 2.2
_NAME_GAP = 0.12
_NAME_LINE = 0.6

#: Gap between lattice columns: two names of 18 letters side by side (4.2 at the name's size) and air between them.
COLUMN_SPACING = 4.5

#: Gap between lattice rows: a figure with its name under the feet of the one above it, rounded up to a number
#: every 32- and 64-bit float holds exactly. It was 1.6, and a name lay over the next figure.
ROW_SPACING = 3.0

#: Slots per lattice COLUMN before wrapping to the next one.
#:
#: The scan fills a column upward before it moves sideways (operator ruling
#: 2026-08-27: "if something is there it should move it up a bit higher so you
#: can still see it"), so the wrap bound is per column, not per row. Five reach
#: 12 up: the map's floor ends at 14, and eight would stand beyond it.
ROWS_PER_COLUMN = 5

#: How close an existing item has to be for a slot to count as taken: anything nearer would have a name over a
#: figure, so agents placed at the earlier 1.6 step keep a new one clear of them too. Below :data:`ROW_SPACING`, so
#: neighbours on the lattice never block each other.
OCCUPANCY_RADIUS = 2.75

# The map's floor (Eternia's ``BuiltInMaps.floor``): this far to each side of the origin, and up and down.
_FLOOR = (18.0, 14.0)
# The closer look once no place on the floor has the full clearance: a step that halves a row and thirds a column, and
# the clearance used before. Names may touch there; figures do not. 250 places, where the full clearance has 45.
_CROWDED_STEP = 1.5
_CROWDED_RADIUS = 0.7

#: How far the DESK lattice sits diagonally off the AGENT lattice.
#:
#: The scan is folder-scoped and desks live in their own folder, so without a
#: per-lane nudge the first unaimed desk and the first unaimed agent would both
#: land on the origin slot — a cross-folder stack, which is the exact defect
#: this policy exists to retire.
DESK_LANE_OFFSET = 0.7

#: The launcher's structural default folders (``office_models.DEFAULT_FOLDERS``
#: carries the same pair for the deterministic default surface).
AGENT_FOLDER = "Agents"
DESK_FOLDER = "Desks"

#: The lane every non-desk kind scans on.
NO_LANE: tuple[float, float] = (0.0, 0.0)

Point = tuple[float, float]


def folder_for_kind(kind: Any) -> str:
    """The folder an item of ``kind`` belongs to when nobody named one.

    Mirrors the launcher's ``_defaultFolderForKind``. ``office_models
    .normalize_item_kind`` maps every unknown spelling to ``"agent"``, and so
    does this: an item kind nobody recognises is an agent, never a fourth
    folder invented at read time.
    """

    return DESK_FOLDER if str(kind or "").strip().lower() == "desk" else AGENT_FOLDER


def lane_offset_for_kind(kind: Any) -> Point:
    """The lattice nudge for ``kind`` — see :data:`DESK_LANE_OFFSET`.

    Agents own the base lattice; desks are offset diagonally off it.
    """

    return (
        (DESK_LANE_OFFSET, DESK_LANE_OFFSET)
        if str(kind or "").strip().lower() == "desk"
        else NO_LANE
    )


def slot_at(row: int, column: int, *, lane_offset: Point | None = None) -> Point:
    """The world position of ONE lattice slot.

    Exposed so tests (and any future adopter) can assert against the lattice
    rather than against magic numbers.
    """

    lane = _lane(lane_offset)
    return (
        ORIGIN_X + column * COLUMN_SPACING + lane[0],
        # MINUS: rows climb UP THE SCREEN. The office canvas renders +y
        # downward (measured on a live Stage C capture 2026-08-27: ~32 px per
        # world unit, world y increasing toward the bottom of the window), so a
        # row offset that ADDS to y stacks each new placement BELOW the last —
        # the opposite of the ruling. Subtracting is what puts the second
        # placement a full grid step above the first on screen.
        ORIGIN_Y - row * ROW_SPACING + lane[1],
    )


def item_folder(item: Any) -> str:
    """The folder an item is REALLY in, blank resolved to its kind's default.

    Load-bearing, and the one place the two repos could most easily disagree
    without either noticing. ``office_store._normalize_item`` persists
    ``folder=""`` for an item written without one (``_safe_folder`` of ``None``
    is the empty string), while the launcher's ``MissionOfficeSceneItem``
    substitutes the kind's default at DECODE time (``_normalizeFolder(…,
    fallback: _defaultFolderForKind(kind))``). A policy that scanned the raw
    stored string would therefore miss a blank-foldered blocker here and see it
    there — the same floor, two answers. The fixture case
    ``blank_folder_falls_back_to_kind`` is the pin.
    """

    raw = _get(item, "folder")
    normalized = " ".join(str(raw or "").split())
    return normalized or folder_for_kind(_get(item, "kind"))


def occupied_positions(
    actors: Iterable[Any], *, folder: str = AGENT_FOLDER
) -> list[Point]:
    """Positions in ``folder`` that a new placement must avoid.

    ``actors`` is an iterable of :class:`~agent_runtime.vocabulary.office_records.OfficeActor`
    (or of any object/mapping exposing ``items``) — the ACTOR is the unit
    ``OfficeStore.scan_actors`` hands back, and flattening happens here so no
    caller has to know that one actor file holds several scene items.

    Every item counts, including ones the launcher is currently hiding.
    Hiding is launcher-LOCAL view state — this store has no ``hidden`` field at
    all — and an item tucked away keeps its coordinates and can be un-hidden at
    any moment, so treating it as empty floor would quietly stack a new
    placement onto one the operator merely put out of sight.
    """

    return occupied_item_positions(
        (item for actor in actors or () for item in (_get(actor, "items") or ())),
        folder=folder,
    )


def occupied_item_positions(
    items: Iterable[Any], *, folder: str = AGENT_FOLDER
) -> list[Point]:
    """:func:`occupied_positions` over already-flattened scene items."""

    wanted = " ".join(str(folder or "").split()) or AGENT_FOLDER
    positions: list[Point] = []
    for item in items or ():
        if item_folder(item) != wanted:
            continue
        point = _point(_get(item, "position"))
        if point is not None:
            positions.append(point)
    return positions


def next_free_slot(
    occupied: Iterable[Point], *, lane_offset: Point | None = None
) -> Point:
    """The first free slot on the lattice shifted by ``lane_offset``.

    Deterministic: the same occupancy always yields the same slot, and nobody already placed is moved.

    The floor is looked over with the full clearance first: the origin's column, the columns to its right, then those
    to its left. Only when no such place is left does a new one stand closer, at :data:`_CROWDED_STEP`, and only a floor
    full of those too sends it beyond the right edge.

    ``lane_offset`` is applied INSIDE the scan, never to the result: shifting
    the winning slot afterwards would test occupancy at a point the placement
    never lands on, and could drop the item straight onto a neighbour.
    """

    lane = _lane(lane_offset)
    taken = list(occupied or ())
    for across, up, rows, clearance in (
        (COLUMN_SPACING, ROW_SPACING, ROWS_PER_COLUMN, OCCUPANCY_RADIUS),
        (_CROWDED_STEP, _CROWDED_STEP, int(_FLOOR[1] / _CROWDED_STEP) + 1, _CROWDED_RADIUS),
    ):
        reach = int(_FLOOR[0] / across)
        # MUTATION: leave the columns to the left out and the 26th agent of
        # test_a_room_filled_by_pressing_place_shows_every_name stands between two others.
        for column in (*range(reach + 1), *range(-1, -reach - 1, -1)):
            # COLUMN-MAJOR: the scan climbs a column before it steps sideways. That is the whole of the 2026-08-27
            # ruling: a blocked origin sends the next placement UP one full grid step, not across one.
            for row in range(rows):
                slot = (ORIGIN_X + column * across + lane[0], ORIGIN_Y - row * up + lane[1])
                if _on_floor(slot) and not _is_blocked(slot, taken, clearance):
                    return slot
    # Always found: one item blocks at most four slots (two rows of two columns).
    return next(
        slot
        for column in range(len(taken) + 1)
        for row in range(ROWS_PER_COLUMN)
        if not _is_blocked(slot := slot_at(row, column, lane_offset=lane), taken, OCCUPANCY_RADIUS)
    )


# ── internals ────────────────────────────────────────────────────────────────


def _on_floor(slot: Point) -> bool:
    return abs(slot[0]) <= _FLOOR[0] and abs(slot[1]) <= _FLOOR[1]


def _is_blocked(candidate: Point, occupied: Sequence[Point], radius: float) -> bool:
    """Whether ``candidate`` is within ``radius`` of anything.

    STRICTLY within: an item at exactly the radius does not block.
    """

    for x, y in occupied:
        dx = candidate[0] - x
        dy = candidate[1] - y
        if (dx * dx + dy * dy) ** 0.5 < radius:
            return True
    return False


def _lane(value: Point | None) -> Point:
    if value is None:
        return NO_LANE
    return (float(value[0]), float(value[1]))


def _get(source: Any, key: str) -> Any:
    """One accessor for both shapes this module is fed.

    ``OfficeStore`` hands back dataclasses; the RPC projection and the
    cross-repo fixture hand back mappings. Reading both here keeps the callers
    from converting, and keeps a converter from becoming a second place where
    the field names could drift.
    """

    if isinstance(source, dict):
        return source.get(key)
    return getattr(source, key, None)


def _point(value: Any) -> Point | None:
    if not isinstance(value, (list, tuple)) or len(value) < 2:
        return None
    try:
        x = float(value[0])
        y = float(value[1])
    except (TypeError, ValueError):
        return None
    if x != x or y != y or abs(x) == float("inf") or abs(y) == float("inf"):
        return None
    return (x, y)
