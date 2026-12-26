"""The pictures and files a phone's chats name go into the copy and come back where the chat looks for them. The chats
themselves are ``test_phone_copies``."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from agent_runtime.chat_media import attached_paths
from agent_runtime.phone_copies import chat_files
from agent_runtime.phone_copies.chat_files import FilesBack, _item_key, named_files, with_new_places
from hermes_cli.profiles import get_profile_dir
from persistence.conversation.messages import NewMessage
from persistence_assembly import open_persistence, profile_scope
from tests._downstream.state_db_scope import open_test_store
from tests.agent_runtime.test_phone_copies import KEY, _back, _file, _packed, _taken, ask, homes, new_phone, phone

PNG = b"\x89PNG\r\n\x1a\n"
SENT, MADE, NOTES = PNG + b"sent", PNG + b"made", b"buy milk"
NAMES = ["a picture.png", "made.png", "my notes.txt"]


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def _say(db, chat, role, content):
    db.messages.append(chat, NewMessage(role=role, content=content))


@pytest.fixture
def pictured(phone):
    """``(store, the chat "kept" with a sent picture, a sent file and a picture its agent made, their places)``."""
    db, chats, _seat = phone
    home, chat = get_profile_dir("neko"), chats["kept"]
    sent = _write(home / "cache/documents/native-inputs" / hashlib.sha256(SENT).hexdigest() / NAMES[0], SENT)
    made = _write(home / "cache/generated/image" / NAMES[1], MADE)
    notes = _write(home / "attachments" / NAMES[2], NOTES)
    _say(db, chat, "user", f"look\n\n[Image attached at: {sent}]\n[screenshot]")
    _say(db, chat, "user", f"read @file:`{notes}`\n\n--- Attached Context ---\n\nbuy milk")
    _say(db, chat, "assistant", f"Read {notes}. Here:\nMEDIA:{made}")
    return db, chat, [sent, made, notes]


def _media(items):
    return {item["title"]: item for item in items.values() if item["kind"] == "media"}


def _next(previous):
    """The items, the removed keys and the answer of the next pack, whose kept files are not on this phone."""
    answer = ask("pack", previous=previous)
    said = json.loads(_file(answer["list"]))
    return {item["key"]: item for item in said["items"]}, said["removed"], answer


def _named(chat):
    """``{told: bytes}`` of what the chat names on this phone."""
    lineage = open_test_store(db_path=get_profile_dir("neko") / "state.db").maintenance.export_session_lineage(chat)
    parts = [{"messages": [message.as_wire_row() for message in part.messages]} for part in lineage.segments]
    return {named.where: named.where.read_bytes() if named.where.exists() else None for named in named_files(parts)}


def _outcomes(said):
    return sorted(outcome for key, outcome in said.items() if key.startswith("media:"))


def test_a_chat_comes_back_with_its_pictures_and_files(pictured, new_phone, monkeypatch):
    _db, chat, places = pictured
    answer, files, items, _removed = _packed()
    assert answer["media"] == 3 and sorted(_media(items)) == NAMES
    assert _packed(answer["list"])[0]["list"] == answer["list"]

    new_phone()
    late = _media(items)[NAMES[1]]["sha256"]  # does not arrive this time
    _taken({sha: data for sha, data in files.items() if sha != late})
    first = _back(answer["list"])
    assert first[f"chat:{chat}"] == "restored" and _outcomes(first) == ["damaged", "restored", "restored"]
    _taken({late: files[late]})
    assert _outcomes(_back(answer["list"])) == ["already_here", "already_here", "restored"]
    back = _named(chat)
    assert sorted(back.values()) == sorted([SENT, MADE, NOTES]) and sorted(path.name for path in back) == NAMES
    home = get_profile_dir("neko").resolve()
    assert all(path.is_relative_to(home) for path in back) and not back.keys() & set(places)
    # The gateway's own clean-up keeps what a chat names, however old it is.
    from gateway import session_ingress_media

    monkeypatch.setattr(session_ingress_media, "native_inputs_store", lambda: home / "cache/documents/native-inputs")
    with open_persistence(profile_scope(home=home), eager=True) as store:
        session_ingress_media.release_unheld_media(
            store, [{"path": str(path), "sha256": path.parent.name} for path in back])
    assert _named(chat) == back


def test_a_sent_picture_stays_in_the_copy(pictured, tmp_path):
    """The gateway deletes a sent picture after a day; the copy holds it until its chat is deleted."""
    db, chat, (sent, made, notes) = pictured
    first, files, before, _removed = _packed()
    sent.unlink()
    notes.write_bytes(b"")
    items, removed, answer = _next(first["list"])
    assert items == before and removed == [] and answer["media"] == 3
    _taken(files)
    assert _outcomes(_back(first["list"])) == ["already_here", "already_here", "restored"]
    assert (sent.read_bytes(), made.read_bytes(), notes.read_bytes()) == (SENT, MADE, b"")  # nothing is written over
    db.sessions.delete(chat, media_root=str(tmp_path))
    items, removed, _answer = _next(first["list"])
    assert not _media(items) and len([key for key in removed if key.startswith("media:")]) == 3


def test_only_what_was_sent_or_made_goes_along(phone, tmp_path):
    """A path in a chat is only words: what lies there may be Hermes' own, no picture, or hold a key."""
    db, chats, _seat = phone
    home, chat = get_profile_dir("neko"), chats["kept"]
    settings = _write(home / "own.yaml", b"theme: dark")
    keyed = _write(home / "attachments/deploy.txt", f"api_key={KEY}".encode())
    letters = _write(home / "attachments/letters.txt", f"BMW api_key={KEY}".encode())
    linked = home / "attachments/linked.txt"
    linked.symlink_to(settings)
    for path in (settings, keyed, letters, linked, home / "attachments/gone.txt"):
        _say(db, chat, "user", f"see @file:{path}")
    _say(db, chat, "assistant", f"MEDIA:{_write(tmp_path / 'words.png', b'no picture')}")
    answer, files, items, _removed = _packed()
    assert not _media(items) and not [data for data in files.values() if KEY.encode() in data or b"theme: dark" == data]
    said = {(row["title"], row["why"]) for row in answer["left_out"]} - {("long", "key_blanked")}
    assert said == {("own.yaml", "withheld"), ("linked.txt", "withheld"), ("deploy.txt", "secret_file"), ("letters.txt", "secret_file"),
                    ("words.png", "withheld"), ("kept", "files_gone")}


def test_the_copy_writes_only_into_the_media_folders(pictured, new_phone):
    """The chat's words come from another computer: a place it names outside them is not written to."""
    _db, chat, (_sent, made, _notes) = pictured
    _answer, files, items, _removed = _packed()
    new_phone()
    wanted = get_profile_dir("neko") / "SOUL.png"
    told = json.loads(files[items[f"chat:{chat}"]["sha256"]].replace(str(made).encode(), str(wanted).encode()))
    item = _media(items)[NAMES[1]]
    places = FilesBack({_item_key(chat, str(wanted)): item}, lambda _key: MADE).places(chat, told["parts"], wanted.parent)
    assert [(place.moved, place.target.parent.name) for place in places] == [(True, item["sha256"])]
    assert Path(wanted).parent in places[0].target.parents


def test_a_file_told_from_the_chats_folder_is_found_at_its_new_place(tmp_path):
    """The words around it stay, and a place with a space in it still reads as one."""
    told = ".hermes/attachments/a.txt"
    said = f"{told} is what I mean: @file:{told}"
    parts = [{"cwd": "/data/old", "messages": [{"role": "user", "content": said, "reasoning": f"see {told}"}]}]
    item = {"key": _item_key("c", ".hermes/attachments/a.txt"), "kind": "media", "title": "a.txt", "sha256": "0" * 64, "size": 4}
    home = tmp_path / "new home"
    places = FilesBack({item["key"]: item}, lambda _key: b"milk").places("c", parts, home)
    message = with_new_places(parts, places)[0]["messages"][0]
    assert attached_paths(message["content"]) == {str(places[0].target)} and places[0].target.is_relative_to(home)
    assert message["content"].startswith(".hermes/attachments/a.txt is what")
    assert message["reasoning"] == parts[0]["messages"][0]["reasoning"]  # a provider signed it


def test_the_files_never_crowd_out_the_chats(pictured, monkeypatch):
    db, chat, (sent, _made, _notes) = pictured
    first, _files, items, _removed = _packed()
    more = _write(sent.parents[4] / "attachments/more.png", PNG + b"more")
    _say(db, chat, "user", f"see @file:{more}")
    monkeypatch.setattr(chat_files, "MOST_BYTES", sum(item["size"] for item in _media(items).values()))
    now, _removed, answer = _next(first["list"])
    assert _media(now) == _media(items) and ("kept", "no_room") in {(row["title"], row["why"]) for row in answer["left_out"]}
    ask("clear")  # and nothing of the phone can be read through the pack any more
    assert ask("give", sha256=_media(items)[NAMES[0]]["sha256"])["reason"] == "file_not_found"
