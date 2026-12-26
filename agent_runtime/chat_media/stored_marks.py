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
from collections.abc import Iterable, Mapping
from typing import Any, NamedTuple

from .grammar import ABSOLUTE_PATH_RE, MEDIA_DECLARATION_PREFIX
from .typed_remotely import unmarked

__layer__ = "models"

__all__ = ["StoredAttachment", "attached_paths", "by_name", "notice_line", "outward_answer", "outward_notice", "outward_preview",
           "outward_reply", "outward_text", "shown_message", "split_attached_block", "typed_and_attached", "with_shown_text"]


class StoredAttachment(NamedTuple):
    kind: str  # image, audio, video or file
    path: str

    @property
    def name(self) -> str:
        return _name(self.path)


_TITLES = frozenset({"chat_title", "last_message_preview", "title"})
_SLOT = "[screenshot]"  # upstream's stand-in for each picture of a flattened row
_CAPTIONS = ("What do you see in this image?", "What's in this attachment?")  # upstream's own, for a wordless picture
_NOTE = re.compile(r"\[The user (?:sent|attached) an image[\s\S]*?image_url: ([^\n]+?)"
                   r"(?: ~| instead of asking the user to describe it\.)?\](?:\n\n|$)")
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
_AT = r"(?:[A-Za-z]:[\\/]|[\\/]|~|file:)"  # where a path of this computer begins
#: How each line the runtime writes about a file opens; a path of this computer stands somewhere behind it.
_OPENS = (r"\[(?:The user (?:sent|attached)|User (?:sent|attached)|Replied-to|voice message could|Video frames|Not attached"
          r"|(?:Image|Audio|Video) attached|Examine it with|If you need a closer look|(?:image|video|audio|document) ')")
_PATH = rf"(?<![\w/\\.]){_AT}(?=\S)"
_PREVIEW_MARK = re.compile(r"\s*(?:\[(?:Image|Audio|Video) attached|\[The user (?:sent|attached) an image|@image:"
                           r"|--- (?:Attached Context|Context Warnings)|Attached files \(.+?\) are on disk at the FILE:"
                           rf"|(?<!\S)(?:MEDIA|FILE):{_AT}"
                           rf"|{_OPENS}(?>[^\n]{{0,2000}}?{_PATH}|[^\n]{{2000}}))")
#: A line or note written for the agent about a file, whole and from its line's start: the names or the path it gives.
_NOTES = re.compile("^(?:" + "|".join((
    r"Attached files \(([^\n]+)\) are on disk at the FILE: paths; read the ones you need with read_file\."
    r"(?:\nFILE:[^\n]+)+",
    rf"(?:MEDIA|FILE):({_AT}[^\n]*)",
    r"\[The user sent (?:an audio file attachment|a video attachment|a (?:text )?document): '([^\n]*?)'\. "
    r"(?:It is|Its content has been included below\. The file is also) saved at: [^\n]*\]"
    r"(?:\n\[Not attached natively: [^\n]*\])?",
    r"\[(?:Replied-to )?(?:image|video|audio|document) '([^\n]*?)' saved at: [^\n]*\]",
    rf"\[voice message could not be transcribed automatically; the audio is available at: ({_AT}[^\n]*)\]",
    rf"\[The user sent a voice message: ({_AT}[^\n]*?)(?: \(duration: [\d:]+\))?\]",
    rf"\[(?:The user attached (?:an audio file|a video) at|User (?:sent (?:an image|audio|a video|a file)|attached file)): ({_AT}[^\n]*)\]",
    rf"\[The user attached an image with this message\. [^\n]*? image_url: ({_AT}[^\n]*) instead of asking [^\n]*\]",
)) + r")[ \t]*(?:\n+|\Z)", re.MULTILINE)
#: The path in such a note.
_TOLD = re.compile(rf"(?:^(?:MEDIA|FILE):|: )({_AT}[^\n]*?)(?=\. Its content|\]| \(duration: | instead of asking |$)",
                   re.MULTILINE)
#: Any other such line, also at the start of a reply's quote: it is nobody's words, so it goes whole.
_OTHER_NOTE = re.compile(rf"^(\[Replying to[^\n\"]*: \"|){_OPENS}(?>[^\n]*?{_PATH})[^\n]*?\](?=[ \t]*(?:\"\]|\n|\Z))", re.MULTILINE)
#: Where the model took a clip itself (``agent.media_input``), the lines beside its hint are for the model alone.
_CLIP = re.compile(rf"^\[(?:Audio|Video) attached at: {_AT}[^\n]* \| ", re.MULTILINE)
_CLIP_PARTS = re.compile(r"^\[(?:Video frames from [^\n]*|audio omitted: not kept in saved history)\](?:\n|\Z)", re.MULTILINE)


#: The first line of each report on helpers, and in it how each task ended (``agent/completion_notices/rendering.py``).
_REPORT = re.compile(r"^\[ASYNC DELEGATION [^\n\]]*\]", re.MULTILINE)
_TASK_END = re.compile(r"^--- \S+ TASK (\d+/\d+)\b.*?  \(status=(\w+)", re.MULTILINE)


def typed_and_attached(content: Any) -> tuple[str, list[StoredAttachment]]:
    """``(the words the person typed, what they attached)`` of one stored message, a string or a list of parts."""

    text, pictures = _flat(content)
    if _CLIP.search(text):
        # MUTATION: leave them in and test_no_line_about_a_file_carries_a_folder_outward reads where the video lies.
        text, clips = _CLIP_PARTS.subn("", text)
        pictures += clips
        text = text.rstrip("\n")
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


def notice_line(row: Mapping[str, Any]) -> str:
    """The one line for the person of a row this computer wrote for its agent (a helper or a command ended); "" for a
    message, and for what was added to a running turn."""

    line = (row.get("display_metadata") or {}).get("display_text")
    return str(line) if line and row.get("role") == "user" and row.get("display_kind") not in (None, "", "steer") else ""


def outward_notice(text: Any, line: Any) -> str:
    """Such a row's *text* as another device or a teammate may read it: how each helper's task ended, else its *line*.
    The whole text names where files lie on this computer and holds errors as they were raised."""

    reports = _REPORT.findall(text) if isinstance(text, str) else []
    ends = [f"TASK {task}  (status={end})" for task, end in _TASK_END.findall(text)] if reports else []
    return "\n".join([*reports, *ends]) or str(line)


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


def by_name(text: str) -> str:
    """``text`` with each line or note written for the agent about a file taken out, and the file's name after the
    words. Told by its form alone, wherever the file lies now. A path in the person's own words stays."""

    named: list[str] = []

    def take(note: re.Match[str]) -> str:
        found = next(filter(None, note.groups()), "")
        several = found.split(", ") if note[1] else [found]
        # A name with a comma in it cannot be told from two: all of them are shown as they are listed.
        named.extend(map(_name, several if len(several) == note[0].count("\nFILE:") else [found]))
        return ""

    # MUTATION: return ``text`` and test_a_device_reads_a_files_name_from_every_note_about_it is red, and so is
    # test_a_teammate_reads_an_older_messages_files_by_name.
    words = _OTHER_NOTE.sub(r"\1", _NOTES.sub(take, text)).strip() if text else ""
    if named and words in _CAPTIONS:
        words = ""
    return "\n".join(filter(None, (words, *(f"[Attached: {name}]" for name in named)))) if named or words != text.strip() else text


def attached_paths(content: Any) -> set[str]:
    """Where the attachments of one stored message of a person lie, as the agent was told it."""

    notes = "\n".join(note[0] for note in _NOTES.finditer(_flat(content)[0]))
    return {item.path for item in typed_and_attached(content)[1]} | {told[1] for told in _TOLD.finditer(notes)}


def outward_reply(value: Any, paths: Iterable[str]) -> Any:
    """What an agent said or did, a text or a tree of them, with each of *paths* (:func:`attached_paths` of this chat)
    that it repeats whole as the file's name. Every other word stays, other paths too."""

    named = [(name, _repeated(path)) for path in sorted(paths, key=len, reverse=True) if (name := _name(path))]

    def told(item: Any) -> Any:
        if isinstance(item, Mapping):
            return {key: told(one) for key, one in item.items()}
        if isinstance(item, list):
            return [told(one) for one in item]
        for name, repeated in named if isinstance(item, str) else ():
            if name in item:
                item = repeated.sub(lambda _found, name=name: unmarked(name), item)
        return item

    return told(value) if named else value


def _repeated(path: str) -> re.Pattern[str]:
    """*path* where it stands whole: no longer path and no longer name. One told from the chat's own folder is found
    behind any folder too, since an agent also names it in full."""

    # MUTATION: find a relative one as it is stored alone and the folders before it stay in the shared copy.
    before = r"(?<![\w/\\.~-])" if _is_local(path) else r"(?<![\w/\\.~-])(?:[^\s`\"'<>|*?()\[\]]*[\\/])?"
    # MUTATION: drop the end and a longer path that begins with this one is cut in two.
    return re.compile(before + r"[\\/]+".join(map(re.escape, re.split(r"[\\/]+", path))) + r"(?![\w\\/-]|\.\w)")


def outward_text(content: Any) -> str:
    """One stored or queued message of a person as another device may read it: the words, then the name of each
    attachment. No path, no attached text."""

    words, attached = typed_and_attached(content)
    return "\n".join(filter(None, (by_name(words), *(f"[Attached: {item.name}]" for item in attached))))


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


def outward_answer(value: Any) -> Any:
    """What a method answers or pushes to another device, with a person's words in it as that device may read them: a
    chat's title and preview, the draft an undo hands back, and each message of theirs."""

    if isinstance(value, list):
        return [outward_answer(item) for item in value]
    if not isinstance(value, Mapping):
        return value
    said = value.get("role") in ("operator", "user")
    titles = _TITLES if "session_id" in value or "owner" in value else _TITLES - {"title"}
    # MUTATION: drop the parts' line and test_a_device_reads_a_files_name_in_its_chats_row is pushed the path in one.
    return {key: [{"type": "text", "text": outward_text(item)}] if said and key == "content" and isinstance(item, list) else
            outward_answer(item) if not isinstance(item, str) else
            outward_preview(item) if key in titles else
            outward_text(item) if key == "draft" or said and key in ("content", "text") else item
            for key, item in value.items()}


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
