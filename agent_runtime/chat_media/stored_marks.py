"""What upstream's session authority writes into a person's stored message for its attachments, taken back out: the
words they typed, and what they attached.

A picture is ``[Image attached at: <path>]`` lines (with a ``[screenshot]`` line each once the row is flattened) or
``@image:<path>`` lines after the words; a file is ``@file:<path>`` where it was typed, and its whole text at the end,
under ``--- Attached Context ---``. Its path is absolute, or from the chat's own folder when the file lies under it.
The person who sent it may see all that; another account or device never does. Every
way out reads a person's message through here: a shared chat's lines, a paired device's relay, chat previews. A turn
that runs keeps the file's text out of its row altogether (:func:`split_attached_block`, ``authority_policy``).

Fail closed: an ``@`` reference with the attached block after it is cut there, whoever wrote the block, and what looks
like a mark but does not read loses its path. Words that only look like one stay.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, NamedTuple

from .grammar import ABSOLUTE_PATH_RE, MEDIA_DECLARATION_PREFIX
from .typed_remotely import unmarked

__layer__ = "models"

__all__ = ["StoredAttachment", "outward_preview", "outward_text", "shown_message", "split_attached_block",
           "typed_and_attached", "with_shown_text"]


class StoredAttachment(NamedTuple):
    kind: str  # image, audio, video or file
    path: str

    @property
    def name(self) -> str:
        return _name(self.path)


_SLOT = "[screenshot]"  # upstream's stand-in for each picture of a flattened row
_CAPTIONS = ("What do you see in this image?", "What's in this attachment?")  # upstream's own, for a wordless picture
_NOTE = re.compile(r"\[The user (?:sent|attached) an image[\s\S]*?image_url: ([^\n]+?)(?: ~)?\](?:\n\n|$)")
_HINT = re.compile(r"\[(Image|Audio|Video) attached(?: at)?: ([^\n]+)\]")
_HINT_OPEN = re.compile(r"(\[(?:Image|Audio|Video) attached(?: at)?: )([^\n]*)")
_BLOCK = re.compile(r"\n+--- (?:Attached Context|Context Warnings) ---(?:\n|$)")
_TRAILING = re.compile(r"\n+(?:(?:\[(?:Image|Audio|Video) attached(?: at)?: [^\n]+\]|@image:[^\n]+)(?:\n|$))+$")
_REF_START = re.compile(r"(?<![\w/])@(?:(?:diff|staged)\b|[A-Za-z][\w-]*:\S)")
_REF = re.compile(r"(?<![\w/])@([A-Za-z][\w-]*):(?:([`\"'])([^\n]*?)(?:\2(?::\d+(?:-\d+)?)?|(?=\n)|$)|(\S+))")
#: A file in the agent's own store of attachments, by its path from the chat's folder: what upstream's ``file.attach``
#: wrote (``tui_gateway/prompt_attachments.py``), where another relative path is the person's own words.
_STORED = re.compile(r"(?:^|[\\/])(?:\.hermes|(?:profiles|hermes-namespaces)[\\/][^\\/]+)[\\/]attachments[\\/][^\\/]+$")
_CUT_REF = re.compile(r"\s*(?<![\w/])@(?:file|image):(?:([`\"'])(?:(?!\1).)*|\S*)\.\.\.$")
_PREVIEW_MARK = re.compile(r"\s*(?:\[(?:Image|Audio|Video) attached|\[The user (?:sent|attached) an image|@image:"
                           r"|--- (?:Attached Context|Context Warnings))")


def typed_and_attached(content: Any) -> tuple[str, list[StoredAttachment]]:
    """``(the words the person typed, what they attached)`` of one stored message, a string or a list of parts."""

    text, pictures = _flat(content)
    attached: list[StoredAttachment] = []
    while note := _NOTE.match(text):  # the text-mode description, where no clean copy was stored
        attached.append(StoredAttachment("image", note[1].strip()))
        text = text[note.end():]
    lines = text.split("\n")
    while lines and lines[-1] == _SLOT:
        lines.pop()
        pictures += 1
    marks: list[StoredAttachment] = []
    while lines and (mark := _mark_line(lines[-1], native=pictures > 0)):
        marks.insert(0, mark)
        lines.pop()
    if marks or attached:
        text = "\n".join(lines).rstrip("\n")
        if text.strip() in _CAPTIONS:
            text = ""
    attached += marks
    # MUTATION: skip this cut and a shared chat publishes the attached file's text.
    text = split_attached_block(text)[0]

    def shorten(ref: re.Match[str]) -> str:
        kind, value = ref[1].lower(), ref[3] if ref[2] else ref[4].rstrip(".,;!?)")
        rest = "" if ref[2] else ref[4][len(value):]
        path = re.sub(r":\d+(?:-\d+)?$", "", value)
        if not (_is_local(path) or _STORED.search(path)):
            return ref[0]
        if kind not in ("file", "image"):
            return f"@{kind}:{_name(path)}{rest}"
        attached.append(StoredAttachment(kind, path))
        # MUTATION: the bare name, and a file called "MEDIA:" with a path typed after it is a picture.
        return ("" if not text[ref.end():].strip() else unmarked(_name(path))) + rest

    text = _REF.sub(shorten, text)
    text = _HINT_OPEN.sub(_short_hint, text)
    return text.strip(), list(dict.fromkeys(attached))


def split_attached_block(text: str) -> tuple[str, str]:
    """``(the message, what upstream attached under it)``: it adds a block only for an ``@`` reference in the words
    before it. The pictures' own lines, which come after the block, stay in the message."""

    for block in _BLOCK.finditer(text):
        if _REF_START.search(text, 0, block.start()):
            pictures = _TRAILING.search(text, block.start())
            end = pictures.start() if pictures else len(text)
            return text[:block.start()] + text[end:], text[block.start():end].strip("\n")
    return text, ""


def with_shown_text(row: Mapping[str, Any]) -> Mapping[str, Any]:
    """*row* with its ``display_text`` as its content: the real words of one that also holds text for the model. A row
    with a ``display_kind`` is told by its own line."""

    text = (row.get("display_metadata") or {}).get("display_text")
    return {**row, "content": text} if text and not row.get("display_kind") else row


def shown_message(row: dict[str, Any]) -> dict[str, Any]:
    """A stored row as its own chat shows it: a person's words, then their pictures as the ``MEDIA:`` lines a chat has
    always kept, and any other attachment by name. Other rows, and a message without a mark, come back as they are."""

    if row.get("role") != "user" or not row.get("content"):
        return row
    # MUTATION: skip this and test_a_result_beside_the_persons_message finds the notice in the old history and its search.
    row = with_shown_text(row)
    words, attached = typed_and_attached(row["content"])
    if not attached and split_attached_block(_flat(row["content"])[0])[1] == "":
        return row
    lines = [f"{MEDIA_DECLARATION_PREFIX}{item.path}" if item.kind == "image" else f"[Attached: {item.name}]"
             for item in attached]
    return {**row, "content": "\n\n".join(filter(None, (words, "\n".join(lines)))), "api_content": None}


def outward_text(content: Any) -> str:
    """One stored or queued message of a person as another device may read it: the words, then the name of each
    attachment. No path, no attached text."""

    words, attached = typed_and_attached(content)
    return "\n".join([*([words] if words else []), *(f"[Attached: {item.name}]" for item in attached)])


def outward_preview(text: Any) -> str:
    """A chat's title or preview: upstream joins the message's lines and cuts it short, so a mark may be there in
    part. It ends at the first one, or before a reference cut short, whose path can no longer be told."""

    if not isinstance(text, str):
        return ""
    if mark := _PREVIEW_MARK.search(text):
        text = text[:mark.start()]
    # MUTATION: skip this and a paired device's chat list shows the folders a long path begins with.
    text = _CUT_REF.sub("", text)
    return typed_and_attached(text)[0]


def _flat(content: Any) -> tuple[str, int]:
    if not isinstance(content, list):
        return (content if isinstance(content, str) else ""), 0
    texts = [part["text"] for part in content if isinstance(part, dict) and isinstance(part.get("text"), str)]
    return "\n".join(texts), sum(isinstance(part, dict) and "text" not in part for part in content)


def _mark_line(line: str, *, native: bool) -> StoredAttachment | None:
    # MUTATION: drop ``native`` and a line somebody typed is taken for a picture.
    if native and (hint := _HINT.fullmatch(line)):
        return StoredAttachment(hint[1].lower(), hint[2].split(" | ")[0])
    ref = _REF.fullmatch(line) if line.startswith("@image:") else None
    return StoredAttachment("image", ref[3] if ref[2] else ref[4]) if ref else None


def _short_hint(hint: re.Match[str]) -> str:
    end = hint[2].rfind("]")
    path, rest = (hint[2][:end], hint[2][end:]) if end >= 0 else (hint[2], "")
    return hint[1] + (_name(path) if _is_local(path) else path) + rest


def _is_local(path: str) -> bool:
    return bool(ABSOLUTE_PATH_RE.match(path)) or path.startswith(("~", "file:"))


def _name(path: str) -> str:
    return re.split(r"[\\/]", path.rstrip("\\/"))[-1]
