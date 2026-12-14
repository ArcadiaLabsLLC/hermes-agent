"""The office's CLI rows: one actor and one surface, as ``hermes harness office`` prints them.

The surface row is the single authority for the actor projection bound
(:data:`~agent_runtime.office.defaults.MAX_OFFICE_ACTORS_PROJECTED`) and its truncation accounting.
"""

from __future__ import annotations

from agent_runtime.office.defaults import MAX_OFFICE_ACTORS_PROJECTED
from agent_runtime.vocabulary import to_jsonable

__layer__ = "models"

__all__ = [
    "office_actor_summary_row",
    "office_summary_row",
]


def office_actor_summary_row(actor, *, unpublished: bool | None) -> dict:
    row = {
        "actor_key": actor.actor_key,
        "persona_id": actor.persona_id,
        "persona_instance_id": actor.persona_instance_id,
        "backing_profile": actor.backing_profile,
        "items": [
            {
                "item_id": item.item_id,
                "persona_id": item.persona_id,
                "kind": item.kind,
                "position": list(item.position),
                "folder": item.folder,
                "display_name": item.display_name,
                "pet_slug": item.pet_slug,
                "scale": item.scale,
            }
            for item in actor.items
        ],
        "revision": actor.revision,
        "updated_at": to_jsonable(actor.updated_at),
        "updated_by": actor.updated_by,
    }
    if unpublished is not None:
        row["unpublished"] = unpublished
    return row


def office_summary_row(
    surface,
    actors,
    *,
    actors_unreadable: int,
    conflict_actor_keys=(),
    conflict_guessed_keys,
    conflict_kinds=None,
    actor_unpublished=None,
    orphaned: bool = False,
    orphan_reason: str | None = None,
) -> dict:
    """ONE Mission Office surface projection row — the single authority for the
    actor projection bound and its truncation accounting.

    The ``hermes harness office`` CLI tier's row (S48, ledger item 4): it used
    to render its own uncapped actor list. ``actors`` and
    ``conflict_actor_keys`` are the caller's already-fetched store reads.

    ``actors_unreadable`` is REQUIRED, and required by keyword, because this row
    had exactly the defect RD-H4 / EG-1.5 fixed one seam over in
    ``serve_rpc._office_projection``: ``office_store.read_actor_dir`` skips a
    file it cannot decode and returns the rest, so ``actors`` arrives already
    SHORTENED, and computing ``actors_truncated`` from that shortened length
    answers 0. A launcher rendering that row cannot tell a desk that was removed
    from a desk whose file the platform would not open. Both production callers
    now read through the ``scan_actors`` chokepoint and state the count; a caller
    that genuinely holds a bare list has to say ``actors_unreadable=0`` out loud
    rather than get it by default, which is the same "never silently zero" rule
    ``ActorScan.unreadable`` is declared under.

    ``conflict_guessed_keys`` is REQUIRED by keyword under that same rule, and
    for the conflict list's version of the same defect (RD-5): a conflict
    sidecar that will not decode — or one that decodes and does not name its
    actor — still contributes a key, but the key is
    ``office_models.actor_file_token(actor_key)``, sanitised and truncated at 64
    characters with a hash suffix. For a long key it is NOT the actor key, so
    ``office resolve-conflict --actor <it>`` finds nothing, and both readers of
    this row present these to an operator as keys to act on. The subset that is
    a guess rides the ROW rather than being re-derived at each reader, for the
    reason ``orphan_reason`` does: one scan decides it, and a second derivation
    with its own inputs is free to disagree with the list it explains. A caller
    with no conflicts still says ``conflict_guessed_keys=()`` out loud rather
    than getting "none of these are guesses" by default.
    """

    projected = actors[:MAX_OFFICE_ACTORS_PROJECTED]
    return {
        "workspace_id": surface.workspace_id,
        "folders": list(surface.folders),
        "actors": [
            office_actor_summary_row(a, unpublished=(actor_unpublished(a) if actor_unpublished is not None else None))
            for a in projected
        ],
        "actor_count": len(actors),
        "actors_truncated": max(0, len(actors) - len(projected)),
        # The OTHER way this list can be short, and the one it used to hide
        # completely: files that exist and would not decode. Its sibling above
        # counts a cut WE chose; this one counts rows the platform took.
        # Additive — an old launcher ignores the key.
        "actors_unreadable": int(actors_unreadable),
        "conflict_actor_keys": list(conflict_actor_keys),
        # WHICH of those keys the scan had to GUESS from a filename. Additive —
        # an old launcher ignores the key, and a row from an older core has no
        # such list, which reads as the claim the bare list used to make
        # silently: every key came out of a payload.
        "conflict_guessed_keys": list(conflict_guessed_keys),
        # What the team did to each held desk — ``changed`` or ``removed`` — so Eternia's conflict dialog can say
        # which (RT-OFFICE-HELD-DESK-SAYS-WHAT-THE-TEAMMATE-DID). Additive; a guessed key has no entry.
        "conflict_kinds": {key: str(kind) for key, kind in (conflict_kinds or {}).items()},
        "archived_actor_keys": list(surface.archived_actor_keys),
        "revision": surface.revision,
        "updated_at": to_jsonable(surface.updated_at),
        # A surface whose workspace does not resolve is accounted, never
        # silently hidden.
        "orphaned": orphaned,
        # WHICH KIND of orphan, from ``office.defaults``' typed vocabulary, or
        # ``None`` when the surface is not orphaned at all, decided by the
        # caller from the same workspace enumeration as ``orphaned``.
        "orphan_reason": orphan_reason,
    }
