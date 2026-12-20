"""How a realm re-key rewrites text: an old id swapped for its new form as a whole value or between path
separators, through any JSON value, and the pattern that finds an id as a whole token in free text.

The lowest re-key module: ``realm_rekey``, ``realm_rekey_git`` and ``realm_rekey_outside`` all rewrite through it, so
they import one way.
"""

from __future__ import annotations

import re
from typing import Any

__layer__ = "models"
__all__ = ["rewrite_json", "rewrite_text", "token_pattern"]

_PIECES = re.compile(r"([/\\:])")


def rewrite_text(value: str, forms: dict[str, str]) -> str:
    if value in forms:
        return forms[value]
    if not _PIECES.search(value):
        return value
    return "".join(forms.get(piece, piece) for piece in _PIECES.split(value))


def rewrite_json(value: Any, forms: dict[str, str]) -> Any:
    rewrite = _JSON_REWRITERS.get(type(value))
    return rewrite(value, forms) if rewrite else value


_JSON_REWRITERS = {
    str: rewrite_text,
    list: lambda value, forms: [rewrite_json(item, forms) for item in value],
    dict: lambda value, forms: {rewrite_text(key, forms): rewrite_json(item, forms) for key, item in value.items()},
}


def token_pattern(ids: Any) -> re.Pattern[str]:
    """Matches any of ``ids`` as a whole token in free text: never inside a longer id."""
    return re.compile(r"(?<![A-Za-z0-9_-])(" + "|".join(sorted(map(re.escape, ids), key=len, reverse=True)) + r")(?![A-Za-z0-9_-])")
