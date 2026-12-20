"""The marker words a fork-written message row carries in its ``finish_reason``.

The words only: building and reading the full marker is running-work's (``dispatch.relay_policy``); a
feature below it that must recognise a marked row (chats' owner check) reads the prefix here.
"""

from __future__ import annotations

__layer__ = "models"

__all__ = ["LENS_EPISODE_FINISH_REASON_PREFIX"]

#: A Lens Episode's forged opening turn: ``lens_episode:<episode id>`` on the chat's first user row
#: (plan p10-agent-2026-10-19 §5.2).
LENS_EPISODE_FINISH_REASON_PREFIX = "lens_episode:"
