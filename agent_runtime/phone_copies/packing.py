"""One pack of everything a phone holds for its owner's computer, and one bringing back.

:func:`pack` leaves the files and their list in this phone's own pack (``devices.device_copies``), from where Eternia
sends what the computer says it lacks. It says nothing of a phone whose store does not read whole. What the last list
held and this phone does not is one of two things: deleted here, as the store wrote down when it happened, and then the
new list names it as removed; or lost, and then the new list keeps the computer's own file of it.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Collection, Iterator, Mapping
from dataclasses import asdict
from typing import Any

from agent_runtime.phone_copies.pieces import LeftOut, TakenBack

__layer__ = "lanes"
__all__ = ["bring_back", "pack"]


def pack(client_scope: str | None, previous: str | None) -> dict[str, Any]:
    """Packs this phone's agents and chats. *previous* is the hash of the computer's last list, put in this phone's
    pack before; ``None`` when that computer holds no copy yet."""

    from agent_runtime.devices import MAX_COPY_BYTES, DeviceCopyRefused, clear_pack, pack_items, put_file, put_sources
    from agent_runtime.phone_copies.agents import deleted_agents, pack_agents
    from agent_runtime.phone_copies.chat_files import chat_of, pack_files
    from agent_runtime.phone_copies.chats import deleted_chats, pack_chats
    from agent_runtime.phone_copies.clean_chats import CleanChats

    held = pack_items(previous)[0] if previous is not None else {}
    clean = CleanChats()
    chats, chat_files = pack_chats(client_scope, clean)
    packed = [pack_agents(), chats]
    deleted = deleted_agents() | deleted_chats()
    left_out, too_big, items = [row for part in packed for row in part.left_out], [], {}
    for file in (file for part in packed for file in part.files):
        try:
            sha256 = put_file(file.data)
        except DeviceCopyRefused as refused:
            if refused.reason != "copy_too_big":
                raise
            left_out.append(LeftOut(file.title, "", "too_big_to_copy"))
            continue
        items[file.key] = {"key": file.key, "kind": file.kind, "title": file.title, "sha256": sha256,
                           "size": len(file.data)}
        if file.too_big:
            too_big.append(file.title or file.key)
    deleted |= {key for key, item in held.items() if item["kind"] == "media" and chat_of(key) in deleted}
    files = pack_files(chat_files, {key: item for key, item in held.items() if key not in deleted},
                       MAX_COPY_BYTES - sum(item["size"] for item in items.values()))
    items |= files.items
    left_out += files.left_out
    # MUTATION: count what is merely missing as removed and test_a_phone_that_lost_its_chats_keeps_them_in_the_copy
    # reddens.
    lost = [item for key, item in held.items() if key not in items and key not in deleted]
    # A picture goes from the phone by itself, so of a file that is kept nothing is said.
    left_out += [LeftOut(item["title"], "", "kept_from_before") for item in lost if item["kind"] != "media"]
    items |= {item["key"]: item for item in lost}
    said = {"format": 1, "items": [items[key] for key in sorted(items)],
            "removed": sorted(key for key in held if key not in items)}
    list_sha256 = put_file(json.dumps(said, sort_keys=True, separators=(",", ":")).encode())
    clean.save()
    clear_pack(keep={list_sha256, *(item["sha256"] for item in items.values())})
    put_sources(files.sources)
    kinds = Counter(item["kind"] for item in items.values())
    return {"list": list_sha256, "bytes": sum({item["sha256"]: item["size"] for item in items.values()}.values()),
            "agents": kinds["agent"], "chats": kinds["chat"], "media": kinds["media"], "removed": len(said["removed"]), "too_big": too_big,
            "left_out": [asdict(row) for row in left_out]}


class _FromPack(Mapping[str, bytes]):
    """The chosen items' files, read one at a time; a file that did not arrive whole reads as empty, so it is damaged."""

    def __init__(self, items: Mapping[str, dict[str, Any]], keys: Collection[str]) -> None:
        self._items = {key: item for key, item in items.items() if key in keys}

    def __getitem__(self, key: str) -> bytes:
        from agent_runtime.devices import DeviceCopyRefused, read_pack_piece

        data, size = b"", self._items[key]["size"]
        try:
            while True:
                piece, whole = read_pack_piece(self._items[key]["sha256"], len(data))
                data += piece
                if not piece or len(data) >= whole:
                    return data if len(data) == size else b""
        except DeviceCopyRefused:
            return b""

    def __iter__(self) -> Iterator[str]:
        return iter(self._items)

    def __len__(self) -> int:
        return len(self._items)


def bring_back(client_scope: str | None, list_sha256: Any, keys: Collection[str] | None = None,
               beside: Collection[str] = ()) -> list[TakenBack]:
    """Takes the files of a computer's copy, put in this phone's pack before, into this phone's stores: all of the list,
    or those *keys* names, so that a long one is brought back in turns. Agents come before chats, and a chat brings the
    files it names. Stopped at any point
    it is asked again and goes on: what is here already is said, never written again."""

    from agent_runtime.devices import pack_items
    from agent_runtime.phone_copies.agents import default_chats, take_back_agents
    from agent_runtime.phone_copies.chat_files import FilesBack
    from agent_runtime.phone_copies.chats import take_back_chats

    items = pack_items(list_sha256)[0]
    wanted = items.keys() if keys is None else items.keys() & set(keys)
    agents = {key for key, item in items.items() if item["kind"] in ("agent", "workspace", "skill")}
    taken = take_back_agents(_FromPack(items, wanted & agents), beside=beside) if wanted & agents else []
    everything = _FromPack(items, items)
    files = FilesBack(items, lambda key: data if len(data := everything[key]) == items[key]["size"] else None)
    if chats := {key for key in wanted if items[key]["kind"] == "chat"}:
        taken += take_back_chats(_FromPack(items, chats), client_scope,
                                 default_chats=default_chats(_FromPack(items, agents)), files_back=files)
    return taken
