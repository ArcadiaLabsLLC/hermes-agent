"""The messages the old engine's queue still held when the install's chats moved to the session owner.

Nothing runs them any more, and none is ever sent by itself: the chat's own account is answered them until Eternia says
it showed them, and the person sends again what they still want. Read off the files the old engine left under the store
root: its queue of a busy chat (``chat_root_send_queue``), the words added to a turn that then died
(``mission_chat_steer``) and, in its turn journal, a question no answer followed. A file that was shown moves to
``chat_waited_shown``, beside them; none is deleted.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from agent_runtime.chat_media import OPERATOR_FILES_DIRNAME
from agent_runtime.chats.sessions.authority_chat_owner import _named_account, _profile_home, readable_profile_chats
from agent_runtime.chats.sessions.conversation_owner import ConversationOwnerError
from agent_runtime.install_roots import roots, safe_path_token, session_owner_chats
from agent_runtime.store import (
    CHAT_ROOT_SEND_QUEUE_DIRNAME, MISSION_CHAT_STEER_DIRNAME, TURN_JOURNAL_DIRNAME, chat_root_send_queue_lock)
from agent_runtime.vocabulary import iso_timestamp

__layer__ = "lanes"
__all__ = ["waited_messages_rpc", "waited_shown_rpc"]

_SHOWN_DIRNAME = "chat_waited_shown"
#: What a queued send's ``requested_by`` starts with when no person of this chat sent it -> the word a turn's facts say.
_SENDERS = {"work": "work", "schedule": "schedule", "messaging": "messaging", "agent": "agent", "dispatch": "agent",
            "peer": "agent", "harness-delivery": "delivery"}


def waited_messages_rpc(params: dict[str, Any], *, session_id: str | None) -> dict[str, Any]:
    """RPC ``chat_owner.waited {session_id, client_scope}`` -> ``{session_id, waited, others, unreadable, question}``.

    ``waited``: the person's own messages, oldest first, ``{id, text, queued_at, attachments: [{name}]}``. ``others``:
    ``{kind, ids}`` of those somebody else sent. ``unreadable``: the ids of the files that do not read. ``question``:
    ``{id, text, choices}`` when the agent asked one and nothing was said since, else None. Every id goes back in
    ``chat_owner.waited_shown``. A chat still in the chat head's store is opened first (``session.resume`` moves it)."""

    root, said = _chat(params, session_id)
    waited, others, unreadable = [], {}, []
    for path, item in _waiting_files(root):
        if item is None:
            unreadable.append(_file_id(path))
        elif item["id"] in said:
            _set_aside(root, path)  # its turn began: the chat has it, and a waiting file reads as a busy chat
        elif item["kind"] != "user":
            others.setdefault(item["kind"], []).append(item["id"])
        else:
            waited.append({key: item[key] for key in ("id", "text", "queued_at", "attachments")})
    return {"session_id": session_id, "waited": sorted(waited, key=lambda item: item["queued_at"] or ""),
            "others": [{"kind": kind, "ids": ids} for kind, ids in others.items()], "unreadable": unreadable,
            "question": _open_question(root, said)}


def waited_shown_rpc(params: dict[str, Any], *, session_id: str | None) -> dict[str, Any]:
    """RPC ``chat_owner.waited_shown {session_id, client_scope, ids}`` -> ``{session_id}``: those are not answered
    again. Safe to repeat."""

    ids = params.get("ids")
    if not isinstance(ids, list) or not all(isinstance(item, str) for item in ids):
        raise ValueError("chat_owner.waited_shown names what was shown: ids")
    root, said = _chat(params, session_id)
    for path, item in _waiting_files(root):
        # MUTATION: move every file and test_what_waited_is_shown_until_it_was loses the message never shown.
        if (item["id"] if item else _file_id(path)) in ids:
            _set_aside(root, path)
    question = _open_question(root, said)
    if question is not None and question["id"] in ids:
        mark = _question_mark(root, question["id"])
        mark.parent.mkdir(parents=True, exist_ok=True)
        mark.write_text(json.dumps(question), encoding="utf-8")
    return {"session_id": session_id}


def _chat(params: dict[str, Any], session_id: str | None) -> tuple[str, list[str]]:
    """The chat's root and the ids of the messages said in it, oldest first, when the account may read it."""

    from agent_runtime.upstream_doors import transcript_rows
    from persistence.conversation.messages import TranscriptRead, TranscriptView
    from persistence_assembly import open_persistence_reader

    home = _profile_home()
    # MUTATION: skip this and test_what_waited_is_shown_until_it_was's other account reads the words.
    if not session_id or not readable_profile_chats(home, [session_id], client_scope=_named_account(params)):
        raise ConversationOwnerError("session_not_found")
    with open_persistence_reader(home) as db:
        root = next(iter(db.lineage.lineage(session_id)), session_id)
        rows = transcript_rows(db, db.lineage.resolve_resume_target(root),
                               TranscriptRead(view=TranscriptView.DISPLAY, include_lineage=True))
    return root, [str(row.get("platform_message_id") or "") for row in rows if row.get("role") == "user"]


def _waiting_files(root: str) -> Iterator[tuple[Path, dict[str, Any] | None]]:
    """Every file waiting for the chat with its message, None for one that does not read. None at all while the old
    engine still runs them."""

    if not session_owner_chats():
        return
    store, token = roots.store_root(), safe_path_token(root)
    for folder, read in ((store / CHAT_ROOT_SEND_QUEUE_DIRNAME / token, _queued),
                         (store / MISSION_CHAT_STEER_DIRNAME / token / "accepted", _added)):
        for path in sorted(folder.glob("*.json")):
            try:
                yield path, read(json.loads(path.read_text(encoding="utf-8")))
            except FileNotFoundError:
                continue  # another window's call set it aside meanwhile
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                yield path, None


def _queued(raw: dict[str, Any]) -> dict[str, Any]:
    args = raw["args"]
    sender, colon, _ref = str(args.get("requested_by") or "").partition(":")
    return {"id": str(raw["client_message_id"]), "queued_at": iso_timestamp(raw["queued_at"]),
            "kind": _SENDERS.get(sender, "other") if colon else "user", "text": str(args.get("message") or ""),
            "attachments": [{"name": _name(ref)} for key in ("files", "images") for ref in args.get(key) or ()]}


def _added(raw: dict[str, Any]) -> dict[str, Any]:
    """Words added to a running turn; a notice of a finished process went the same way."""

    return {"id": str(raw["client_message_id"]), "queued_at": iso_timestamp(raw["accepted_at"]), "attachments": [],
            "kind": "notice" if raw.get("notification") is True else "user", "text": str(raw["message"])}


def _name(ref: str) -> str:
    """The name of a stored attachment (``sha256:<hex>.<ext>``); a picture was stored without one."""

    stored = Path(ref.removeprefix("sha256:"))
    try:
        path = roots.store_root() / OPERATOR_FILES_DIRNAME / f"{stored.stem}.name.json"
        return str(json.loads(path.read_text(encoding="utf-8"))["name"])
    except (OSError, ValueError, KeyError, TypeError):
        return f"attachment{stored.suffix}"


def _open_question(root: str, said: list[str]) -> dict[str, Any] | None:
    """The question the old engine's last turn asked, while its own message is still the last one in the chat."""

    if not session_owner_chats() or not said or not said[-1]:
        return None
    digest = hashlib.sha256(root.encode()).hexdigest()[:12]
    for path in (roots.store_root() / TURN_JOURNAL_DIRNAME).glob(f"*_{digest}.json"):
        try:
            asked = json.loads(path.read_text(encoding="utf-8"))[said[-1]]["auxiliary_result"]["clarify"]
            if asked["question"] and not asked.get("dismissed_at") and not _question_mark(root, said[-1]).exists():
                return {"id": said[-1], "text": asked["question"], "choices": list(asked.get("choices") or [])}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return None


def _question_mark(root: str, token: str) -> Path:
    return _shown_dir(root) / f"question-{hashlib.sha256(token.encode()).hexdigest()}.json"


def _shown_dir(root: str) -> Path:
    return roots.store_root() / _SHOWN_DIRNAME / safe_path_token(root)


def _file_id(path: Path) -> str:
    return f"file:{path.name}"


def _set_aside(root: str, path: Path) -> None:
    aside = _shown_dir(root)
    aside.mkdir(parents=True, exist_ok=True)
    with chat_root_send_queue_lock(root):
        try:
            os.replace(path, aside / path.name)
            path.parent.rmdir()
        except OSError:
            pass  # set aside already, or others wait beside it
