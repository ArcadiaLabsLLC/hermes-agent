"""The one dialler slot every peer call in this process dials through.

A call to another of the operator's installs (``call_peer_method``, a remote dispatch and its
cancel, a media fetch, an announce) needs the transport's ``dial_peer``, which lives in ``peer_calls``,
ordered above devices and running-work, which both dial. So neither imports it: the process entry installs it
here, at the bottom both read from
(``hermes_cli.harness_parts.start_time_setup.install_harness_globals``, run on every harness entry
and plugin load), and :func:`dial_installed_peer` dials through it. With no dialler installed a dial
raises ``ConnectionError``, the transport failure every caller already answers as "peer unreachable".
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol

from agent_runtime.vocabulary import register_process_state

__layer__ = "lanes"

__all__ = ["PeerDialler", "dial_installed_peer", "install_peer_dialler"]


class PeerDialler(Protocol):
    """``peer_calls.dial_peer``'s shape: connect and hand back ``(connection, hello)``; the caller closes."""

    def __call__(
        self, store_root: Path | str, peer_install_id: str, *, client: str = ..., timeout_seconds: float = ...
    ) -> tuple[Any, dict[str, Any]]: ...


_DIALLER: PeerDialler | None = None


def _reset() -> None:
    global _DIALLER
    _DIALLER = None


register_process_state(__name__, _reset, holds=("_DIALLER",))


def install_peer_dialler(dialler: PeerDialler) -> None:
    """Install the process's dialler (idempotent: the last install wins)."""

    global _DIALLER
    _DIALLER = dialler


def dial_installed_peer(
    store_root: Path | str, peer_install_id: str, *, client: str = "hermes-peer", timeout_seconds: float
) -> tuple[Any, dict[str, Any]]:
    """Dial ``peer_install_id`` through the installed dialler; ``ConnectionError`` when none is installed."""

    if _DIALLER is None:
        raise ConnectionError("no peer dialler is installed in this process")
    return _DIALLER(store_root, peer_install_id, client=client, timeout_seconds=timeout_seconds)
