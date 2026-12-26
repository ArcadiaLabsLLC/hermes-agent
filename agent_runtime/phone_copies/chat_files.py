"""Packs the pictures and files a phone's chats name, and puts them back where the chat looks for them.

A stored message names a file by its path alone, so each path a chat names is one item of the copy, under the chat's id
and the path's hash; the bytes are the copy's file. The phone's own gateway deletes a sent picture after a day: the item
of one that is gone here stays in the copy as it was, and leaves it only with its chat. Which paths a chat names is read
from the chat itself, on both sides, by the rules the chat pages read them with; the copy's list says nothing of a path.

A model writes paths too, so what may be packed is decided by where the file really lies and what it is. On the way back
nothing is written over, and only this agent's own media folders are written to: in the place the chat names when that
is one of them, or else under the file's hash, and then the chat is told the new place as it is imported.
"""

from __future__ import annotations

import os
import re
import shutil
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from functools import singledispatch
from hashlib import sha256
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from agent_runtime.phone_copies.clean_chats import holds_a_stored_secret
from agent_runtime.phone_copies.pieces import SIGNED_FIELDS, LeftOut, TakenBack

__layer__ = "lanes"
__all__ = ["ChatFiles", "FilesBack", "chat_of", "named_files", "pack_files", "with_new_places"]

#: What the files may take of a copy, so that the chats and agents always fit beside them.
MOST_BYTES = 3 << 30
MOST_FILES = 7_000
#: A profile's folders that hold what was sent to its agent or what it made.
_MEDIA_FOLDERS = frozenset({"attachments", "images", "cache", "image_cache", "document_cache", "audio_cache", "video_cache"})
#: Those of them whose files no clean-up takes by their age, by the parts of their path.
_LASTING = (("attachments",), ("images",), ("cache", "generated"))
_KEPT = "native-inputs"
_BITMAP_HEADERS = frozenset({12, 40, 52, 56, 64, 108, 124})
_NEEDS_QUOTES = re.compile(r"[\s()\[\]{}<>\"',;]")


@dataclass(frozen=True, slots=True)
class Named:
    """A path as a chat's message *told* it, and *where* that is; *by_agent*: an agent's message shows it as a picture."""

    told: str
    where: Path
    by_agent: bool


@dataclass(frozen=True, slots=True)
class ChatFiles:
    """One packed chat, and what it names."""

    root_id: str
    title: str
    cwds: tuple[str, ...]
    named: tuple[Named, ...]
    started_at: float


def _item_key(root_id: str, told: str) -> str:
    return f"media:{root_id}:{sha256(told.encode('utf-8', 'surrogatepass')).hexdigest()[:32]}"


def chat_of(item_key: str) -> str:
    """The key of the chat a file's item belongs to."""

    return f"chat:{item_key.removeprefix('media:').rpartition(':')[0]}"


def named_files(parts: Iterable[Mapping[str, Any]]) -> tuple[Named, ...]:
    """What the messages of a chat name, each path once."""

    found: dict[str, Named] = {}
    for part in parts:
        for message in part["messages"]:
            for told, by_agent in _paths_told(message):
                if told not in found and (where := _where(told, part.get("cwd"))) is not None:
                    found[told] = Named(told, where, by_agent)
    return tuple(found.values())


def _paths_told(message: Mapping[str, Any]) -> Iterator[tuple[str, bool]]:
    from agent_runtime.chat_media import attached_paths, media_declarations, with_shown_text

    if message.get("role") == "assistant":
        yield from ((told, True) for told in media_declarations(message.get("content")))
    elif message.get("role") == "user" and not message.get("display_kind"):
        shown = with_shown_text(message)
        told = attached_paths(message.get("content")) | (attached_paths(shown["content"]) if shown is not message else set())
        yield from ((path, False) for path in sorted(told))


def _where(told: str, cwd: Any) -> Path | None:
    path = Path(unquote(re.sub(r"^file:(?://)?", "", told)) if told.startswith("file:") else told)
    if "\0" in told or ".." in path.parts:
        return None
    if path.is_absolute():
        return path
    return Path(cwd, path) if isinstance(cwd, str) and os.path.isabs(cwd) else None


# ── packing ──


def _root() -> Path:
    from hermes_constants import get_default_hermes_root

    return Path(get_default_hermes_root()).resolve()


def _in_media_folder(real: Path, root: Path) -> bool:
    parts = real.relative_to(root).parts
    inside = parts[2:] if parts[0] == "profiles" else parts
    return len(inside) > 1 and inside[0] in _MEDIA_FOLDERS


def _may_be_read(real: Path, cwds: Iterable[str]) -> bool:
    """Whether a file a person attached is one: in a media folder of a profile, or in the folder the chat works in, which
    is no folder of Hermes' own around those."""

    root = _root()
    # MUTATION: answer True and test_only_what_was_sent_or_made_goes_along finds the profile's own settings in the copy.
    if real.is_relative_to(root):
        if _in_media_folder(real, root):
            return True
        homes = {root, root / "profiles", *(root / "profiles").glob("*")}
    else:
        homes = {root}
    works_in = [Path(cwd).resolve() for cwd in cwds]
    return any(real.is_relative_to(folder) and not any(home.is_relative_to(folder) for home in homes) for folder in works_in)


def _is_picture(data: bytes) -> bool:
    from gateway.session_ingress_media import sniff_image_mime

    # A bitmap's reserved bytes are zero, and the header after them is one of a few sizes: words that begin with BM have neither.
    # MUTATION: ask only for ``BM`` and test_only_what_was_sent_or_made_goes_along finds the second key in the copy.
    bitmap = data[:2] == b"BM" and data[6:10] == bytes(4) and int.from_bytes(data[14:18], "little") in _BITMAP_HEADERS
    return bitmap or sniff_image_mime(data) is not None


def _holds_a_key(name: str, data: bytes) -> bool:
    from agent_runtime.realm_kit import path_refusal
    from agent_runtime.vocabulary import key_line

    text = data.decode("utf-8", "ignore")
    return path_refusal(name) is not None or key_line(text) is not None or holds_a_stored_secret(text)


@dataclass(slots=True)
class _Room:
    """What still fits: *hashes* are the files that are in the copy, each counted once."""

    hashes: set[str]
    files: int
    size: int

    def takes(self, name: str, size: int) -> bool:
        if name in self.hashes:
            return True
        if self.files < 1 or self.size < size:
            return False
        self.hashes.add(name)
        self.files, self.size = self.files - 1, self.size - size
        return True


@dataclass(slots=True)
class PackedFiles:
    """*items* of the list, and *sources*: where on this phone each file is read from as it is sent."""

    items: dict[str, dict[str, Any]] = field(default_factory=dict)
    sources: dict[str, str] = field(default_factory=dict)
    left_out: list[LeftOut] = field(default_factory=list)


def pack_files(chats: Iterable[ChatFiles], held: Mapping[str, dict[str, Any]], room: int) -> PackedFiles:
    """The files *chats* name, newest chat first. *held* are the copy's items as they stand, which stay unless their
    chat was deleted; *room* is what the rest of the copy leaves."""

    packed = PackedFiles()
    kept = {item["sha256"]: item["size"] for item in held.values() if item["kind"] == "media"}
    # MUTATION: leave the room out and test_the_files_never_crowd_out_the_chats packs both pictures.
    left = _Room(set(kept), MOST_FILES - len(kept), min(MOST_BYTES, room) - sum(kept.values()))
    for chat in sorted(chats, key=lambda chat: chat.started_at, reverse=True):
        counted = {"files_gone": 0, "no_room": 0}
        for named in chat.named:
            key = _item_key(chat.root_id, named.told)
            before = held.get(key)
            name, size, why = _packable(named, chat.cwds, before)
            if name and not left.takes(name, size):
                name, why = "", "no_room"
            if name:
                packed.items[key] = {"key": key, "kind": "media", "title": named.where.name[:300],
                                     "sha256": name, "size": size}
                packed.sources[name] = _here(named)
            elif before is None and why in counted:
                counted[why] += 1
            elif before is None:
                packed.left_out.append(LeftOut(named.where.name, "", why))
        packed.left_out += [LeftOut(chat.title or chat.root_id, f"{count}", why) for why, count in counted.items() if count]
    return packed


def _here(named: Named) -> str:
    from agent_runtime.install_roots import path_here

    return os.path.realpath(path_here(str(named.where)))


def _packable(named: Named, cwds: Iterable[str], before: Mapping[str, Any] | None) -> tuple[str, int, str]:
    """``(the file's hash, its size, "")`` or ``("", 0, why not)``."""

    from agent_runtime.devices import MAX_FILE_BYTES

    try:
        real = Path(_here(named))
        if not real.is_file():
            return "", 0, "files_gone"
        if not named.by_agent and not _may_be_read(real, cwds):
            return "", 0, "withheld"
        if real.stat().st_size > MAX_FILE_BYTES:
            return "", 0, "too_big_to_copy"
        data = real.read_bytes()
    except (OSError, ValueError):
        return "", 0, "unreadable"
    name = sha256(data).hexdigest()
    # MUTATION: drop this and test_a_sent_picture_stays_in_the_copy finds the emptied file in place of the picture.
    if (before and not data) or (real.parent.parent.name == _KEPT and real.parent.name != name):
        return "", 0, "unreadable"
    if before and before["sha256"] == name:
        return name, len(data), ""  # the computer has exactly this already
    if named.by_agent and not _is_picture(data):
        return "", 0, "withheld"
    # MUTATION: skip this and test_only_what_was_sent_or_made_goes_along finds the file with the key in the copy.
    if not _is_picture(data) and _holds_a_key(real.name, data):
        return "", 0, "secret_file"
    return name, len(data), ""


# ── bringing back ──


@dataclass(frozen=True, slots=True)
class _Place:
    named: Named
    item: Mapping[str, Any]
    target: Path
    moved: bool


class FilesBack:
    """The files of a copy, for the chats that come back. *read* gives an item's bytes, ``None`` when they did not
    arrive whole."""

    def __init__(self, items: Mapping[str, dict[str, Any]], read: Callable[[str], bytes | None]) -> None:
        self._items = {key: item for key, item in items.items() if item["kind"] == "media"}
        self._read = read

    def places(self, root_id: str, parts: list[dict[str, Any]], home: Path) -> list[_Place]:
        """Where each file the copy has of this chat goes in the agent's *home*."""

        if not any(chat_of(key) == f"chat:{root_id}" for key in self._items):
            return []
        places = []
        for named in named_files(parts):
            if item := self._items.get(_item_key(root_id, named.told)):
                direct = _lasts(named.where, home, item["sha256"]) and (
                    not os.path.lexists(named.where) or _is_file_of(named.where, item["sha256"]))
                target = named.where if direct else _kept_place(home, item["sha256"], named.where.name)
                places.append(_Place(named, item, target, not direct))
        return places

    def put(self, places: Iterable[_Place], here: Iterable[Mapping[str, Any]]) -> list[TakenBack]:
        """Writes what is not there. *here* is the chat as it is in this phone's store: a file it does not look for is
        not written, and one it looks for in some other place is ``no_place``."""

        told = {named.told for named in named_files(here)}
        taken = []
        for place in places:
            if (str(place.target) if place.moved else place.named.told) in told:
                outcome = self._put(place)
            elif place.named.told not in told:
                continue
            else:
                outcome = "already_here" if os.path.lexists(place.named.where) else "no_place"
            taken.append(TakenBack(place.item["key"], place.item["title"], outcome))
        return taken

    def _put(self, place: _Place) -> str:
        # MUTATION: write over it and test_a_sent_picture_stays_in_the_copy finds the old text in the note.
        if os.path.lexists(place.target):
            return "already_here"
        data = self._read(place.item["key"])
        if data is None:
            return "damaged"
        try:
            _write_new(place.target, data)
        except OSError:
            return "no_place"
        return "restored"


def _is_file_of(path: Path, name: str) -> bool:
    try:
        return path.is_file() and sha256(path.read_bytes()).hexdigest() == name
    except OSError:
        return False


def _lasts(where: Path, home: Path, name: str) -> bool:
    """Whether *where* is a place of this profile that keeps what lies in it. Links are followed first, so none leads
    out of the profile."""

    folder, home = where.parent.resolve(), home.resolve()
    if folder == _kept_folder(home) / name:
        return True
    # MUTATION: answer True and test_the_copy_writes_only_into_the_media_folders finds the file the chat asked for.
    return folder.is_relative_to(home) and any(
        folder.relative_to(home).parts[:len(lasting)] == lasting for lasting in _LASTING)


def _kept_folder(home: Path) -> Path:
    from hermes_constants import get_hermes_dir

    return get_hermes_dir("cache/documents", "document_cache", home=home).resolve() / _KEPT


def _kept_place(home: Path, name: str, title: str) -> Path:
    """The gateway keeps a sent file under its hash for as long as a chat names it there."""

    title = re.sub(r"[\x00-\x1f`]+", "_", title)
    stem, suffix = os.path.splitext(title)
    return _kept_folder(home) / name / (stem[:60] + suffix[:20])


def _write_new(target: Path, data: bytes) -> None:
    from agent_runtime.devices import PACK_SPARE_BYTES, DeviceCopyRefused
    from hermes_dir_acl import make_user_dir

    make_user_dir(target.parent, mode=0o700, parents=True, exist_ok=True)
    if shutil.disk_usage(target.parent).free - len(data) < PACK_SPARE_BYTES:
        raise DeviceCopyRefused("disk_full", retryable=True)
    fresh = target.with_name(f".{sha256(target.name.encode()).hexdigest()[:16]}.new")
    fresh.unlink(missing_ok=True)
    with open(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600), "wb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    os.replace(fresh, target)


def with_new_places(parts: list[dict[str, Any]], places: Iterable[_Place]) -> list[dict[str, Any]]:
    """*parts* with each moved file told at its new place, wherever a message repeats the old one."""

    moves = sorted(((place.named.told, str(place.target)) for place in places if place.moved),
                   key=lambda move: len(move[0]), reverse=True)
    if not moves:
        return parts
    patterns = [(_repeated(told), new) for told, new in moves]
    return [{**part, "messages": [{key: value if key in SIGNED_FIELDS else _told_anew(value, patterns)
                                   for key, value in message.items()} for message in part["messages"]]} for part in parts]


def _repeated(told: str) -> re.Pattern[str]:
    """*told* where it stands whole: in an ``@file:`` mark, and anywhere when it is a full path. A relative one is also
    a word of its own, so elsewhere it stays."""

    path, end = re.escape(told), r"(?![\w\\/-]|\.\w)"
    mark = rf"(?P<mark>@(?:file|image):)(?:(?P<quote>[`\"']){path}(?P=quote)|{path}{end})"
    return re.compile(rf"{mark}|(?<![\w/\\.~-]){path}{end}" if os.path.isabs(told) or told.startswith("file:") else mark)


@singledispatch
def _told_anew(value: Any, patterns: list[tuple[re.Pattern[str], str]]) -> Any:
    return value


@_told_anew.register
def _fields_told_anew(value: dict, patterns: list[tuple[re.Pattern[str], str]]) -> dict:
    return {key: _told_anew(item, patterns) for key, item in value.items()}


@_told_anew.register
def _list_told_anew(value: list, patterns: list[tuple[re.Pattern[str], str]]) -> list:
    return [_told_anew(item, patterns) for item in value]


@_told_anew.register
def _text_told_anew(value: str, patterns: list[tuple[re.Pattern[str], str]]) -> str:
    for pattern, new in patterns:
        value = pattern.sub(lambda found, new=new: (found["mark"] or "") + (
            f"`{new}`" if found["mark"] and _NEEDS_QUOTES.search(new) else new), value)
    return value
