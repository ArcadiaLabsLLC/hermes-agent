"""One create attempt's working state, and the typed results its mint steps hand on.

:class:`CreateAttempt` is what every step of ``perform`` reads and fills: the
parsed request, the reservation and the office store once they are open, and
the clock the ``phases`` block is measured on. :class:`SeatedMint` and
:class:`MintedAgent` are what the mint (or the ``instance_minted`` resume)
answers when it did not refuse, so the next step is chosen by type.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

__layer__ = "models"


@dataclass
class CreateAttempt:
    """One ``perform_agent_create`` / ``perform_agent_place`` call, as its steps fill it.

    ``request`` is the parsed :class:`AgentCreateRequest`; the ``instance_minted``
    resume swaps in the receipt's placement id. ``store`` is the office store,
    opened only for a seated create; ``reservation`` the open receipt.
    """

    request: Any
    started: float
    updated_by: str
    requested_by: str
    store: Any = None
    reservation: Any = None
    exact: Any = None
    authorize_skills: Any = None

    def elapsed_ms(self, since: float | None = None) -> int:
        """Milliseconds since ``since``, or since the attempt started."""

        return int((time.monotonic() - (self.started if since is None else since)) * 1000)


@dataclass(frozen=True)
class SeatedMint:
    """The instance the placement seats: minted now (``instance_ms`` its cost) or by an earlier attempt (0)."""

    instance: Any
    instance_ms: int = 0


@dataclass(frozen=True)
class MintedAgent:
    """The unseated create's agent: a persona and profile, no instance."""

    agent: Any
    agent_ms: int
