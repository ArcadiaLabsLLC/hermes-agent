"""Why a tool call did not run, written into the text the model reads and read from it again.

A stored call keeps only that text, so the reason stands in it: one closing line, that every reader of a chat's rows
takes off and shows as fields.
"""

from __future__ import annotations

import json
import re
from typing import Any, NamedTuple

__layer__ = "models"
__all__ = ["REFUSED_CANNOT_RUN", "REFUSED_HELD_BACK", "REFUSED_LEVEL", "REFUSED_OTHER", "REFUSED_SWITCHED_OFF",
           "RefusedCall", "read_refused_call"]

#: The chat's level, a person's switch, this install, something the tool needs, or any other guard.
REFUSED_LEVEL, REFUSED_SWITCHED_OFF, REFUSED_HELD_BACK = "level", "switched_off", "held_back_by_install"
REFUSED_CANNOT_RUN, REFUSED_OTHER = "cannot_run", "other"

_CODES = "|".join((REFUSED_LEVEL, REFUSED_SWITCHED_OFF, REFUSED_HELD_BACK, REFUSED_CANNOT_RUN, REFUSED_OTHER))
_LINE = re.compile(rf"\n\[refused: ({_CODES})(?: level=([a-z]+))?(?: group=([^\s\]]+))?\]\Z")
#: Upstream's delimiters around what a web, browser or MCP tool answered.
_WRAPPED = re.compile(r"<untrusted_tool_result [^>]*>\n.*?\n\n(.*)\n</untrusted_tool_result>", re.DOTALL)


class RefusedCall(NamedTuple):
    code: str
    text: str
    level: str | None = None
    #: The toolset the tool is in.
    group: str | None = None

    def told(self) -> str:
        """What the model is told."""
        return (f"{self.text}\n[refused: {self.code}" + (f" level={self.level}" if self.level else "")
                + (f" group={self.group}" if self.group else "") + "]")

    def fields(self) -> dict[str, Any]:
        return self._asdict()

    def result(self, **more: Any) -> str:
        """The call's result as a person's screen shows it."""
        return json.dumps({"error": self.text, **more}, ensure_ascii=False)


def read_refused_call(content: Any) -> RefusedCall | None:
    """The refusal a tool result tells of; None for the result of a call that ran."""
    if not isinstance(content, str):
        return None
    if (wrapped := _WRAPPED.match(content)) is not None:
        content = wrapped[1]
    try:
        value, _end = json.JSONDecoder().raw_decode(content)  # a hint about the folder may follow
    except ValueError:
        return None
    error = value.get("error") if isinstance(value, dict) and set(value) == {"error"} else None
    line = _LINE.search(error) if isinstance(error, str) else None
    return RefusedCall(line[1], error[:line.start()], line[2], line[3]) if line else None
