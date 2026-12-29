"""Why a tool call did not run, as the agent, the live chat and the chat read again are told."""

from __future__ import annotations

import json
from typing import Any, NamedTuple

__layer__ = "models"
__all__ = ["REFUSED_CANNOT_RUN", "REFUSED_HELD_BACK", "REFUSED_LEVEL", "REFUSED_OTHER", "REFUSED_SWITCHED_OFF",
           "RefusedCall"]

#: The chat's level, a person's switch, this install, something the tool needs, or any other guard.
REFUSED_LEVEL, REFUSED_SWITCHED_OFF, REFUSED_HELD_BACK = "level", "switched_off", "held_back_by_install"
REFUSED_CANNOT_RUN, REFUSED_OTHER = "cannot_run", "other"


class RefusedCall(NamedTuple):
    code: str
    text: str
    level: str | None = None
    #: The toolset the tool is in.
    group: str | None = None

    def fields(self) -> dict[str, Any]:
        return self._asdict()

    def result(self, **more: Any) -> str:
        """The call's result, as upstream writes the one of a call a hook blocked."""
        return json.dumps({"error": self.text, **more}, ensure_ascii=False)
