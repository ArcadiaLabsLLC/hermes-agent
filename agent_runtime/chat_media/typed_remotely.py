"""What somebody at another machine typed, with nothing left in it that this computer would open.

A chat's message can name a file of this computer: ``MEDIA:`` / ``FILE:`` lines and the marks upstream stores for a
picture make it fetchable by handle, and an ``@`` reference puts its text in front of the model. From this computer's
own Eternia that is the person's to do. A paired device or install names no file here: what it sends of its own comes
as an upload. So the first character of each such mark becomes its fullwidth twin, as upstream's ``inert_references``
does: everybody still reads the words, and nothing opens.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

__layer__ = "models"
__all__ = ["remote_words", "unmarked"]

#: Every way ``declarations`` and ``stored_marks`` read a typed file: a line that starts with a declaration, and each
#: attachment mark wherever it stands.
_MARK = re.compile(r"(?<![^\s`])(?:MEDIA|FILE)(?P<colon>:)"
                   r"|(?P<bracket>\[)(?=(?:Image|Audio|Video) attached|The user (?:sent|attached) an image)"
                   r"|(?P<at>@)(?=(?i:image):)")
_TWIN = {":": "\uff1a", "[": "\uff3b", "@": "\uff20"}
_CLOSES = r"(?=[,.;!?)\]}]*(?:\s|$))"


def unmarked(text: str) -> str:
    """``text`` declaring no file."""

    return _MARK.sub(lambda mark: mark[0][:-1] + _TWIN[mark[0][-1]], text)


def remote_words(text: str, uploads: Mapping[str, str]) -> str:
    """``text`` declaring no file and with no ``@`` reference but the sender's own ``uploads``, each as this computer
    names it. One with more of a path behind it (``@file:mine.txt/../x``) is not the upload."""

    from agent.context_references import inert_references

    known = "|".join(re.escape(ref) + ("" if ref[-1] in "`\"'" else _CLOSES)
                     for ref in sorted(uploads, key=len, reverse=True))
    pieces = re.split(rf"(?<![\w/])({known})", text) if known else [text]
    return "".join(uploads[piece] if at % 2 else inert_references(unmarked(piece)) for at, piece in enumerate(pieces))
