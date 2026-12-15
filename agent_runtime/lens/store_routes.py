"""The ingress_routes table: one row per push-door route.

:class:`RouteRows` is mixed into ``LensStore`` and opens the file through its ``_db``. A route names the
monitor it writes, its body kind, its mapping, its auth mode and the credential reference of its secret,
never the secret (L3). Routes are refused past :data:`MAXIMUM_ROUTES` (W13).
"""

from __future__ import annotations

import json
from typing import Any

from .store_values import LensStoreError, MAXIMUM_ROUTES, StoreRefusal

__layer__ = "stores"

__all__ = ["RouteRows"]


_ROUTE_COLUMNS = ("route_id", "monitor_id", "kind", "secret_ref", "mapping", "created_ms", "auth")


class RouteRows:
    """The ingress_routes table (mixed into ``LensStore``, uses its ``_db``)."""

    def save_route(self, route: dict[str, Any]) -> None:
        with self._db() as conn:
            self.owner_of(route["monitor_id"], conn=conn)
            if conn.execute("SELECT COUNT(*) FROM ingress_routes").fetchone()[0] >= MAXIMUM_ROUTES:
                raise LensStoreError(StoreRefusal.ROUTES_FULL)
            conn.execute(f"INSERT INTO ingress_routes ({', '.join(_ROUTE_COLUMNS)}) VALUES "
                         f"({', '.join('?' * len(_ROUTE_COLUMNS))})",
                         tuple(json.dumps(route[c], sort_keys=True) if c == "mapping" else route[c]
                               for c in _ROUTE_COLUMNS))

    def route(self, route_id: str) -> dict[str, Any]:
        admitted, params = self.principal.predicate("monitor_id")
        with self._db() as conn:
            row = conn.execute(f"SELECT {', '.join(_ROUTE_COLUMNS)} FROM ingress_routes "
                               f"WHERE route_id = ? AND {admitted}", (route_id, *params)).fetchone()
        if row is None:
            raise LensStoreError(StoreRefusal.ROUTE_NOT_FOUND)
        return _route_json(row)

    def routes(self, *, monitor_id: str | None = None) -> list[dict[str, Any]]:
        if not self.exists():
            return []
        visible, args = self.principal.predicate("monitor_id")
        sql = f"SELECT {', '.join(_ROUTE_COLUMNS)} FROM ingress_routes WHERE {visible}"
        if monitor_id is not None:
            sql, args = sql + " AND monitor_id = ?", (*args, monitor_id)
        with self._db() as conn:
            rows = conn.execute(sql + " ORDER BY created_ms, route_id", args).fetchall()
        return [_route_json(row) for row in rows]

    def delete_route(self, route_id: str) -> dict[str, Any]:
        with self.locked():
            route = self.route(route_id)
            with self._db() as conn:
                conn.execute("DELETE FROM ingress_routes WHERE route_id = ?", (route_id,))
            return route


def _route_json(row: tuple[Any, ...]) -> dict[str, Any]:
    out = dict(zip(_ROUTE_COLUMNS, row))
    out["mapping"] = json.loads(out["mapping"])
    return out
