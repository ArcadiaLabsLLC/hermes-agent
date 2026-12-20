"""Reads the turn's receipt instruments: registry probe rounds, bundle builds and rebuilt components, pre-admit sub-spans, overlapped prewarms.

Separate because each is a measurement a turn's receipt carries and none decides anything: every reader
answers ``None`` or nothing rather than a zero it never measured, and never raises.
"""

from __future__ import annotations

__layer__ = "lanes"
__all__ = [
    "_bundle_cursor_after_plugin_discovery",
    "_discover_plugin_tools_before_the_bundle",
    "_prewarm_constructions_overlapped",
    "_registry_probe_rounds",
    "_safe_pre_admit_timings",
    "_visibility_bundle_builds",
    "_visibility_bundle_diff_cursor",
    "_visibility_bundle_rebuild_components",
]


def _registry_probe_rounds():
    """This thread's cumulative tool-registry probe rounds, or ``None``.

    ``None`` is the honest answer when the registry cannot be consulted at all
    (an import shape this file cannot assume — every import here is
    function-local by convention). The caller
    turns an unknown END or an unknown BASELINE into an ABSENT
    ``registry_probe_rounds`` rather than a zero, because "the registry probed
    nothing" is a finding and "I could not ask" is not.
    """

    try:
        from tools.registry import probe_rounds_this_thread

        return int(probe_rounds_this_thread())
    except Exception:
        return None


def _visibility_bundle_builds():
    """This thread's cumulative chat-lane bundle BUILDS, or ``None``.

    Same contract, and the same reason for it, as
    :func:`_registry_probe_rounds`: cumulative, thread-local, never reset here,
    and ``None`` when the module cannot be consulted at all so the caller leaves
    ``visibility_bundle_builds`` ABSENT rather than reporting a zero it never
    measured.
    """

    try:
        from agent_runtime.chat_tools import bundle_builds_this_thread

        return int(bundle_builds_this_thread())
    except Exception:
        return None


def _discover_plugin_tools_before_the_bundle() -> None:
    """Run plugin discovery at turn setup, BEFORE CP-7's cursor is sampled.

    Plugin tools register into the tool registry on a home's first discovery,
    and that registration moves the registry epoch the chat-lane bundle keys
    on. Left to happen mid-turn (the visibility resolve reaches
    ``chat_tools.ensure_plugin_tools_registered`` a few steps later), the
    first turn in a home rebuilt its bundle and reported
    ``visibility_bundle_rebuild_component_registry_epoch`` for a move nobody
    caused. Ruled 2026-09-25 (owner): discover first. The call is the same
    idempotent function the visibility resolve uses, so the later call is a
    no-op and the cost moves rather than doubles.

    Never raises: a failed scan is not cached as discovered, so the in-turn
    call retries it and surfaces the failure where it always did.
    """

    try:
        from agent_runtime.chat_tools import ensure_plugin_tools_registered

        ensure_plugin_tools_registered()
    except Exception:
        return


def _bundle_cursor_after_plugin_discovery():
    """Discover plugin tools, THEN sample CP-7's cursor — the turn's one call.

    The order is the ruling (2026-09-25, owner: discover first): a cursor
    sampled before discovery reads the registry epoch that discovery itself
    moves, and the first turn in a home reports a rebuild nobody caused. One
    helper so the turn function cannot sample without discovering, and so the
    grandfathered ``_cmd_mission_chat_message`` stays at its recorded length.
    """
    _discover_plugin_tools_before_the_bundle()
    return _visibility_bundle_diff_cursor()


def _visibility_bundle_diff_cursor():
    """The near end of CP-7's moved-component window, or ``None``.

    Same contract as :func:`_visibility_bundle_builds`, and for the same
    reason: the module's list is cumulative and thread-local, so the turn's
    reading is a tail taken from a cursor sampled at the anchor. ``None`` when
    the module cannot be consulted at all, which leaves the turn naming no
    component rather than claiming the previous turn's.
    """

    try:
        from agent_runtime.chat_tools import key_material_moves_this_thread

        return int(key_material_moves_this_thread())
    except Exception:
        return None


def _visibility_bundle_rebuild_components(cursor):
    """The key components that MOVED during this turn. Empty when unknowable.

    An empty tuple for a turn that rebuilt nothing is the truth about it, and
    an empty tuple for a turn whose cursor was never sampled is honest too: the
    receipt is a set of named flags, and a flag nobody measured is simply not
    written. Never raises — an instrument may not be a reason a turn fails.
    """

    if cursor is None:
        return ()
    try:
        from agent_runtime.chat_tools import key_material_moves_since

        names = key_material_moves_since(int(cursor))
    except Exception:
        return ()
    # The name lands in a durable record's key namespace, so it is bounded here
    # as well as at its source: lowercase ASCII words only, never a value and
    # never anything a path or an id could survive as.
    return tuple(
        name
        for name in names
        if isinstance(name, str)
        and 0 < len(name) <= 40
        and name.replace("_", "").isalnum()
        and name.islower()
    )


#: chat-turn-prep Stage 6 item 2: the closed set of pre-admit sub-span keys the
#: two builders may contribute to a turn's ``profile_timing``.
#:
#: A closed set and not a prefix rule, at the fold rather than only at the store:
#: ``profile_timing`` is a durable record's key namespace, and "whatever the
#: builder put in its timings mapping" is not a decision anybody took. The
#: store's ``safe_turn_profile_timing`` bounds the shapes; this bounds the
#: MEMBERSHIP, so a new sub-span is a two-line edit here and a census row there
#: rather than a silent wire change.
_PRE_ADMIT_TIMING_KEYS = frozenset(
    {
        "context_native_history_ms",
        "context_skill_preload_ms",
        "context_hud_ms",
        "context_signature_ms",
        "observability_skill_rows_ms",
        "observability_catalog_walk_ms",
        "observability_shared_catalog_ms",
        "observability_catalog_cached",
    }
)


def _safe_pre_admit_timings(value):
    """The sub-spans a builder measured, as non-negative ints. Never raises.

    Drops what it cannot read and supplies NOTHING — the same one-directional
    defense ``safe_turn_phases`` and ``safe_turn_profile_timing`` apply, held
    here as well because this is where an unmeasured span would become a zero
    if anyone let it. A builder that recorded no mapping (an older object, a
    build that raised part-way) contributes no keys.
    """

    if not isinstance(value, dict):
        return {}
    folded = {}
    for key in _PRE_ADMIT_TIMING_KEYS:
        raw = value.get(key)
        # bool is an int subclass, and a True in a millisecond slot is
        # corruption rather than a one-millisecond span.
        if isinstance(raw, bool) or not isinstance(raw, int):
            continue
        if raw < 0:
            continue
        folded[key] = raw
    return folded


def _prewarm_constructions_overlapped(marks, *, until_ms):
    """chat-turn-prep Stage 6: chat-actor prewarms whose span intersects
    ``anchor → until_ms``, on the anchor's own monotonic clock. Absent, never
    zero, for a window that was never marked.

    The window's near end IS the admitted window's near end: ``admitted_turn()``
    is entered in the same statement that takes this anchor, so "ran inside the
    admitted window" and "intersects the turn's window" are one question.
    """

    if until_ms is None:
        return None
    try:
        import agent_runtime.chat_turn.engine.chat_actor_construction_spans as chat_actor_construction_spans

        anchor = marks.anchor_monotonic
        return chat_actor_construction_spans.overlapping_constructions(
            start=anchor, end=anchor + (float(until_ms) / 1000.0)
        )
    except Exception:
        return None
