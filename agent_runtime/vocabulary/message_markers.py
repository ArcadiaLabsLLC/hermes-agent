"""The marker words a fork-written message row carries in its ``finish_reason``.

The words only: building and reading the full marker is chat-turn's (``engine.relay_policy``); a
feature below it that must recognise a marked row (chats' owner check) reads the prefix here.
"""

from __future__ import annotations

__layer__ = "models"

__all__ = ["LENS_EPISODE_FINISH_REASON_PREFIX"]

#: A Lens Episode's forged opening turn: ``lens_episode:<episode id>`` on the chat's first user row
#: (docs/agent-runtime-harness/lens.md#episodes-and-the-exit-door).
LENS_EPISODE_FINISH_REASON_PREFIX = "lens_episode:"
