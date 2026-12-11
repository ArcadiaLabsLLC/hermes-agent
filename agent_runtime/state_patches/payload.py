"""The office and board patch id schemes and their inverse (:func:`office_patch_scope`).
Pure — no store, no log. The payload builder and the correlation-id fence are the
store's (``agent_runtime.store.state_patch_words``).
"""

from __future__ import annotations

from typing import Any, Callable, Mapping

from .models import (
    OFFICE_ACTOR_ENTITY,
    OFFICE_CONFLICT_ENTITY,
    OFFICE_SURFACE_ENTITY,
)

__layer__ = "policy"


def office_actor_patch_id(workspace_id: Any, actor_key: Any) -> str:
    """The patch identity for one office actor: ``"<workspace_id>/<actor_key>"``.

    An ``actor_key`` alone is NOT an identity. Actor files live at
    ``office/<workspace_id>/actors/<token>.json``, so uniqueness is per-workspace
    by construction and two workspaces may legitimately hold the same key — a
    bare key on the wire would address whichever one the fold happened to find.

    ``/`` is the separator because it is the one character that CANNOT appear in
    either half: ``serde.safe_id`` and ``paths.safe_path_token`` both
    keep only ``alnum`` plus ``_.:-`` and rewrite everything else to ``_``. Note
    ``:`` survives that filter and so could not have been used. Split on the
    FIRST ``/`` — single authority, mirrored by the launcher's fold.
    """

    return f"{workspace_id}/{actor_key}"


def board_card_patch_id(board_id: Any, card_id: Any) -> str:
    """The patch identity for one board card: ``"<board_id>/<card_id>"``.

    :func:`office_actor_patch_id`'s scheme and separator argument (both halves
    pass ``safe_id``, which never keeps ``/``); a card id is globally unique
    today, but the board id is what the client's board-keyed section needs to
    find the row without a scan. Split on the FIRST ``/``.
    """

    return f"{board_id}/{card_id}"


def office_patch_scope(patch: Any) -> str | None:
    """The office workspace one ``state.patched`` row belongs to, or ``None``.

    THE SCOPE AUTHORITY for the office push lane, and it lives here — beside the
    id BUILDERS — because a scope parser is the id scheme read backwards, and the
    two had drifted (operator task #57).

    What the drift cost. ``serve_office_subscriptions.office_patch_sink`` carried
    a private restatement of this rule that knew only ``office_actor`` and its
    slash-prefixed id. When WV-H3 (2026-08-16) widened what may PROMOTE to
    include ``office_surface`` — whose id is the BARE workspace id, no slash — a
    folder-only batch became coverable, was fanned to the sink, and failed both
    conjuncts of that private predicate: no patch, no resync, the change dropped
    on a lane whose own docstring says "a resync is recoverable; a dropped change
    is not". It survived only because a mixed batch (any actor row) admits the
    whole frame under forward-whole, and because the argv ``harness stream`` child
    still folded the same batch for the launcher.

    So both readers on that lane now call THIS, and a batch the coverage authority
    promotes is by construction either forwarded or resynced.

    The two id shapes, and why one function can hold all three entities:

    * ``office_actor`` — ``"<workspace_id>/<actor_key>"``. Split on the FIRST
      ``/`` exactly as :func:`office_actor_patch_id` joins on it (that separator
      is the one character neither half can contain, so the split is total). An id
      with no separator names no workspace and answers ``None`` rather than
      guessing; this is also what keeps ``ws_pilot_2`` out of ``ws_pilot``'s
      scope, where a naive ``startswith`` on the bare id would have leaked it.
    * ``office_conflict`` — the SAME shape, because
      :func:`emit_office_conflict_resolved_patch` reuses the same id builder, so
      it shares the actor arm rather than repeating it. Routing it here is not
      cosmetic: an office patch this function cannot place is one the subscribe
      lane silently DROPS (the WV-H3 failure this docstring records), so an
      unrouted conflict row would be a resolve that promoted its batch and folded
      nothing — strictly worse than the full core it replaced.
    * ``office_surface`` — the bare workspace id
      (:func:`emit_office_surface_patch`), so the id IS the scope.

    ``None`` for every other entity, for a malformed row, and for an office row
    whose id cannot be placed. ``None`` is NOT "every workspace": a
    ``persona_instance`` row is real state at its watermark but it moves nothing a
    one-workspace office projection holds, which is why the office lane forwards
    such a row inside an in-scope frame and never lets it put a frame in scope.
    """

    if not isinstance(patch, dict):
        return None
    entity = patch.get("entity")
    entity_id = patch.get("id")
    if not isinstance(entity_id, str) or not entity_id:
        return None
    scope_of = _SCOPE_BY_ENTITY.get(entity) if isinstance(entity, str) else None
    return scope_of(entity_id) if scope_of is not None else None


def _workspace_of_prefixed_id(entity_id: str) -> str | None:
    """``"<workspace_id>/<actor_key>"`` → the workspace: split on the FIRST ``/``
    exactly as :func:`office_actor_patch_id` joins on it. An id with no separator
    names no workspace and answers ``None`` rather than guessing."""

    workspace_id, separator, _actor_key = entity_id.partition("/")
    if not separator or not workspace_id:
        return None
    return workspace_id


def _workspace_is_the_id(entity_id: str) -> str | None:
    """An ``office_surface`` row's id IS its workspace (the bare workspace id)."""

    return entity_id


#: The scope rule, one row per office entity (rule 12): ``office_actor`` and
#: ``office_conflict`` share one id shape (one builder, :func:`office_actor_patch_id`);
#: ``office_surface`` is keyed by the bare workspace id. Every other entity
#: (``persona_instance``, ``scope``) is absent and answers ``None``. Read by
#: :func:`office_patch_scope` alone.
_SCOPE_BY_ENTITY: Mapping[str, Callable[[str], str | None]] = {
    OFFICE_ACTOR_ENTITY: _workspace_of_prefixed_id,
    OFFICE_CONFLICT_ENTITY: _workspace_of_prefixed_id,
    OFFICE_SURFACE_ENTITY: _workspace_is_the_id,
}
