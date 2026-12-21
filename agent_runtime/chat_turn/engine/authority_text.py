"""What a chat message may do on upstream's session authority: be read, never be run.

Upstream runs a submitted text its parser reads as a slash command (``/yolo`` turns auto-approve on), and
``prompt.submit`` has no field that says "these are words". In an owner Eternia started, one seam in
``gateway/session_ingress.py::_execute_claimed`` hands each row's event here, so the text reaches the model as it was
written, whoever sent it: a person at the composer, a paired device, a schedule an agent wrote. Commands keep their
own calls (``slash.exec``, ``command.dispatch``, ``config.set``).
"""

from __future__ import annotations

import os
from typing import Any

__layer__ = "lanes"
__all__ = ["take_as_words"]


def take_as_words(event: Any) -> None:
    """Take the gateway's command reading off ``event`` (upstream's own switch for a producer's text)."""

    from agent_runtime.install_roots import launcher_spawned

    if launcher_spawned(os.environ):
        event.allow_gateway_control = False
