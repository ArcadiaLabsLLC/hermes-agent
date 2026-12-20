"""The episodes table: the Episode JSON by id.

:class:`EpisodeRows` is mixed into ``LensStore`` and opens the file through its ``_db``. An Episode is
written by compare-and-set (``move_episode``); an event is appended only when it is new or its state moved.
"""

from __future__ import annotations

import json
from typing import Any

from .episode import Episode, EpisodeState
from .store_episode_rows import canonical_body, episode_body, episode_state_moves, write_episode
from .store_values import IN_WORKSPACE, LensStoreError, StoreRefusal
from .wire_value import WireError

__layer__ = "stores"

__all__ = ["EpisodeRows"]

_KNOWN_STATES = frozenset(state.value for state in EpisodeState)


class EpisodeRows:
    """The episodes table (mixed into ``LensStore``, uses its ``_db`` and ``_changed``)."""

    def episode_by_id(self, episode_id: str) -> Episode:
        """One authorized episode. A foreign id and an unknown one give the same refusal."""
        row = None
        if self.exists():
            visible, owners = self.principal.predicate("monitor_id")
            with self._db() as conn:
                row = conn.execute(f"SELECT body FROM episodes WHERE id = ? AND {visible}",
                                   (episode_id, *owners)).fetchone()
        if row is None:
            raise LensStoreError(StoreRefusal.EPISODE_NOT_FOUND)
        try:
            return Episode.from_json(json.loads(row[0]))
        except WireError:  # a retired state (``scheduled``): no such Episode now
            raise LensStoreError(StoreRefusal.EPISODE_NOT_FOUND) from None

    def latest_episode(self, monitor_id: str, rule_id: str) -> Episode | None:
        with self._db() as conn:
            self.require_parent(conn, monitor_id)
            row = conn.execute("SELECT body FROM episodes WHERE monitor_id = ? AND rule_id = ? "
                               "ORDER BY ordinal DESC LIMIT 1", (monitor_id, rule_id)).fetchone()
        return None if row is None else Episode.from_json(json.loads(row[0]))

    def save_episode(self, episode: Episode, *, announce: bool = False) -> None:
        """Upsert the Episode; an event only when it is new or its state moved (never a ``last_seen`` tick),
        or when ``announce`` (the operator's decision, ``store_decisions``)."""

        self.move_episode(None, episode, announce=announce, checked=False)

    def move_episode(self, expected: Episode | None, episode: Episode, *, announce: bool = False,
                     checked: bool = True) -> bool:
        """Compare-and-set: write ``episode`` only while ``expected`` (the row its writer read; None for
        none) is still stored as read and ``episode``, when it is a new ordinal, is not yet stored. False
        means another writer moved the row first (the door's ``turn_id``, the operator's decision): re-read."""

        with self._db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            self.require_parent(conn, episode.monitor_id)
            if expected is not None and expected.monitor_id != episode.monitor_id:
                raise LensStoreError(StoreRefusal.EPISODE_NOT_FOUND)
            fresh = expected is None or expected.id != episode.id
            if checked and (expected is not None and episode_body(conn, expected.id) != canonical_body(expected)
                            or fresh and episode_body(conn, episode.id) is not None):
                return False
            moved = episode_state_moves(conn, episode)
            write_episode(conn, episode)
        if moved or announce:
            self._episode_changed(episode)
        return True

    def _episode_changed(self, episode: Episode) -> None:
        self._changed("lens.episode.changed", monitor_id=episode.monitor_id, episode_id=episode.id,
                      state=episode.state.value, rule_id=episode.rule_id, ordinal=episode.ordinal)

    def episodes(self, *, monitor_id: str | None = None, states: tuple[str, ...] | None = None,
                 limit: int = 256, workspace_id: str | None = None) -> list[dict[str, Any]]:
        if not self.exists():
            return []
        visible, owners = self.principal.predicate("monitor_id")
        clauses, args = [visible], list(owners)
        if monitor_id is not None:
            clauses.append("monitor_id = ?")
            args.append(monitor_id)
        if states:
            clauses.append(f"state IN ({','.join('?' * len(states))})")
            args.extend(states)
        if workspace_id is not None:
            clauses.append(IN_WORKSPACE)
            args.append(workspace_id)
        sql = "SELECT body FROM episodes WHERE " + " AND ".join(clauses)
        sql += " ORDER BY monitor_id, rule_id, ordinal DESC LIMIT ?"
        args.append(int(limit))
        with self._db() as conn:
            rows = conn.execute(sql, args).fetchall()
        # A row whose state this build no longer knows (a retired ``scheduled`` run) is skipped, never decoded.
        bodies = [json.loads(row[0]) for row in rows]
        return [body for body in bodies if body.get("state") in _KNOWN_STATES]
