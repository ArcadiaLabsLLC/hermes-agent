"""Refuses switched-off upstream dashboard routes, caller-side: upstream's router is never edited.

``model_downloads.gate_model_download_routes`` puts :class:`ProfileRouteGate` on the dashboard app. It answers each
refused path with a 404 and a typed body before the route runs; a refused path that names no mounted route is a loud
:class:`RouteGateError`, never a gate that silently refuses nothing.
"""

from __future__ import annotations

import json
from typing import Any, Awaitable, Callable

__layer__ = "policy"

REFUSAL_STATUS = 404

_Scope = dict
_Receive = Callable[[], Awaitable[dict]]
_Send = Callable[[dict], Awaitable[None]]


class RouteGateError(RuntimeError):
    """A refused path names no mounted route."""


class ProfileRouteGate:
    """ASGI middleware: refuse ``paths`` for HTTP and websocket scopes; pass everything else."""

    def __init__(self, app: Any, *, paths: frozenset[str], body: dict) -> None:
        self.app = app
        self.paths = paths
        self._payload = json.dumps(body).encode("utf-8")

    def refuses(self, path: str) -> bool:
        return path.rstrip("/") in self.paths if path != "/" else "/" in self.paths

    async def __call__(self, scope: _Scope, receive: _Receive, send: _Send) -> None:
        if scope.get("type") in ("http", "websocket") and self.refuses(scope.get("path", "")):
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1008})
                return
            await send({
                "type": "http.response.start",
                "status": REFUSAL_STATUS,
                "headers": [(b"content-type", b"application/json"),
                            (b"content-length", str(len(self._payload)).encode())],
            })
            await send({"type": "http.response.body", "body": self._payload})
            return
        await self.app(scope, receive, send)
