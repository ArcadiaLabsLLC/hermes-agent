"""The one way running-work reaches an agent request on the session owner.

``agent_requests`` is ordered above running-work, whose tools send, list and stop requests: the process entry installs its
door here (``hermes_cli.harness_parts.start_time_setup``), as the peer dialler is installed. With none installed no request
is there, and a send is refused.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import register_process_state

__layer__ = "models"
__all__ = ["SendRefused", "install_owner_route", "owner_route"]


class SendRefused(Exception):
    """Nothing was sent; ``kind`` is the tool's ``error_kind``."""

    def __init__(self, message: str, kind: str) -> None:
        super().__init__(message)
        self.kind = kind


class _NoRoute:
    def owner_requests(self) -> list[Any]:
        return []

    def stop_request(self, _dispatch_id: str, **_: Any) -> None:
        return None

    def chain_of_the_turn(self, _session_id: str) -> tuple[str, ...]:
        return ()

    def send_request(self, *_: Any, **__: Any) -> str:
        raise SendRefused("this process has no way to the session owner; nothing was sent.", "dispatch_queue_failed")

    note_far_request = send_request


_ROUTE: Any = _NoRoute()


def _reset() -> None:
    install_owner_route(_NoRoute())


register_process_state(__name__, _reset, holds=("_ROUTE",))


def install_owner_route(route: Any) -> None:
    """Install ``agent_requests``' door (idempotent: the last install wins)."""

    global _ROUTE
    _ROUTE = route


def owner_route() -> Any:
    return _ROUTE
