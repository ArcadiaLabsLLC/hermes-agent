"""Packs each chat on this phone whole, says which were deleted, and takes them back through the store's own import.

A chat is one file: the rows of the chat and of every part a compaction made of it, first to last, with the turns that
were compacted or taken back. Known kinds of keys in what was said, called and thought are blanked. A chat whose rows
do not all read is named and never packed in part.
"""

from __future__ import annotations

import json
from collections.abc import Collection, Mapping
from itertools import pairwise
from typing import Any

from agent_runtime.phone_copies.chat_files import ChatFiles, FilesBack, named_files, with_new_places
from agent_runtime.phone_copies.clean_chats import CleanChats
from agent_runtime.phone_copies.pieces import SIGNED_FIELDS, LeftOut, Packed, PackedFile, PhoneCopyRefused, TakenBack, blanked

__layer__ = "lanes"
__all__ = ["deleted_chats", "pack_chats", "take_back_chats"]

_RETIRED = "gateway.retired_session.v1."
#: What the import reads of a row; the rest changes with every look at the chat and would send it again.
_ROW = ("id", "source", "user_id", "model", "model_config", "system_prompt", "parent_session_id", "started_at", "ended_at",
        "end_reason", "input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens", "reasoning_tokens", "cwd",
        "git_branch", "git_repo_root", "billing_provider", "billing_mode", "estimated_cost_usd",
        "actual_cost_usd", "cost_status", "cost_source", "pricing_version", "title", "api_call_count", "archived",
        "auto_archived", "pinned", "hidden", "project_id")
#: Of a row: what somebody wrote or chose.
_TOLD = ("title", "system_prompt", "model_config")
_SAID = ("content", "tool_calls")


def _key(root_id: str) -> str:
    return f"chat:{root_id}"


def _stores_or_damaged(stores: list) -> list:
    if any(db is None for _scope, db in stores):
        raise PhoneCopyRefused("store_damaged", "chats")
    return stores


def pack_chats(client_scope: str | None, clean: CleanChats) -> tuple[Packed, list[ChatFiles]]:
    """Every chat of this phone's agents that is *client_scope*'s or names no account, and what each names. A chat
    *clean* knows is not looked through for keys again."""

    from agent_runtime.chats import agent_chat_sql, chat_in, open_chat_stores
    from agent_runtime.upstream_doors import session_db_read_all

    packed, files = Packed(), []
    with open_chat_stores() as stores:
        for scope, db in _stores_or_damaged(stores):
            try:
                rows = session_db_read_all(db, f"SELECT id, title FROM sessions WHERE {agent_chat_sql()} ORDER BY id", [])
            except Exception as exc:
                raise PhoneCopyRefused("store_damaged", "chats") from exc
            for session_id, title in rows:
                try:
                    _pack_chat(packed, files, db, chat_in(db, session_id, scope), client_scope, clean)
                except Exception as exc:  # one chat that does not read is named; the others are packed
                    packed.left_out.append(LeftOut(title or session_id, type(exc).__name__, "unreadable"))
    return packed, files


def _pack_chat(packed: Packed, files: list[ChatFiles], db: Any, chat: Any, client_scope: str | None, clean: CleanChats) -> None:
    from agent_runtime.chats import recorded_client_scope

    if chat is None or not chat.is_root or recorded_client_scope(chat.root) not in (None, client_scope):
        return
    root_id = chat.root["id"]
    data, hidden, parts = _whole_chat(db, root_id, clean)
    title = next((part["title"] for part in reversed(parts) if part.get("title")), "")
    if hidden:
        packed.left_out.append(LeftOut(title or root_id, f"{hidden}", "key_blanked"))
    packed.files.append(PackedFile(_key(root_id), "chat", (title or "")[:300], data, _too_big(data)))
    files.append(ChatFiles(root_id, title, tuple({part["cwd"] for part in parts if part.get("cwd")}), named_files(parts),
                           parts[-1].get("started_at") or 0.0))


def _whole_chat(db: Any, root_id: str, clean: CleanChats) -> tuple[bytes, int, list[dict[str, Any]]]:
    """``(its file, how much in it was blanked, its parts as they are in the file)``."""

    lineage = db.maintenance.export_session_lineage(root_id, include_compacted=True, include_inactive=True)
    if lineage is None:
        raise LookupError(root_id)
    parts = []
    for part in lineage.segments:
        row, rows = part.session.as_dict(), [message.as_wire_row() for message in part.messages]
        # MUTATION: drop this and test_only_a_deletion_is_a_deletion packs what is left of a chat.
        # Counted with the turns taken back: the store does not always count those off again.
        if len(rows) < (row.get("message_count") or 0):
            raise LookupError("messages")
        messages = [{key: value for key, value in message.items() if value is not None and key not in ("id", "session_id")}
                    for message in rows]
        parts.append({**{key: row[key] for key in _ROW if row.get(key) is not None}, "messages": messages})
    hidden, data = 0, _chat_bytes(parts)
    if not clean.knows(data):
        hidden = sum(_blank(part, _TOLD) + sum(_blank(message, (*_SAID, *SIGNED_FIELDS)) for message in part["messages"])
                     for part in parts)
        if not hidden:
            clean.add(data)
        data = _chat_bytes(parts)
    return data, hidden, parts


def _chat_bytes(parts: list[dict[str, Any]]) -> bytes:
    data = json.dumps({"format": 1, "parts": parts}, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return data.encode("utf-8", "surrogatepass")


def _blank(record: dict[str, Any], fields: tuple[str, ...]) -> int:
    """Blanks the keys in *fields* of *record*; how many of them held one."""

    changed = 0
    for key in fields:
        if key in record and (clean := _clean_config(record[key]) if key == "model_config" else blanked(record[key])) != record[key]:
            changed += 1
            if key in SIGNED_FIELDS:
                del record[key]
            else:
                record[key] = clean
    return changed


def _clean_config(text: Any) -> Any:
    """A chat's own settings, as JSON text. The ``channel_key`` in them names a conversation, and is no key."""

    clean = blanked(text)
    try:
        said, kept = json.loads(text), json.loads(clean)
        if "channel_key" in said:
            kept["channel_key"] = blanked(said["channel_key"])
        return text if kept == said else json.dumps(kept, ensure_ascii=False)
    except (TypeError, ValueError):
        return clean


def _too_big(data: bytes) -> bool:
    """Whether the import would refuse the chat for its size: asked when it is packed, so that the person is told while
    the phone still has it."""

    from session_rules.imports import validate_import_payload

    return bool(validate_import_payload(json.loads(data)["parts"])[1])


def deleted_chats(*, swept: bool = False) -> set[str]:
    """The keys of the chats a person or an agent deleted here. The session owner writes one down in the store as it
    deletes it. A mark that ``expires`` is its own sweep's, which counts only with *swept*; the mark of a chat that is
    still here counts for nothing."""

    from agent_runtime.chats import open_chat_stores
    from agent_runtime.upstream_doors import session_db_read_all

    deleted: set[str] = set()
    here: set[str] = set()
    with open_chat_stores() as stores:
        for _scope, db in _stores_or_damaged(stores):
            try:
                marks = db.state_meta.list_prefix(_RETIRED)
                here |= {row[0] for row in session_db_read_all(db, "SELECT id FROM sessions", [])}
            except Exception as exc:
                raise PhoneCopyRefused("store_damaged", "chats") from exc
            for mark in marks:
                try:
                    said = json.loads(mark.value)
                except ValueError:
                    continue
                # MUTATION: count an expiring mark too and test_only_a_deletion_is_a_deletion takes a swept chat for one.
                if isinstance(said, dict) and (swept or not said.get("expires")):
                    deleted.add(mark.key[len(_RETIRED):])
    return {_key(session_id) for session_id in deleted - here}


def take_back_chats(files: Mapping[str, bytes], client_scope: str | None, *,
                    default_chats: Mapping[str, str] | None = None, files_back: FilesBack | None = None) -> list[TakenBack]:
    """Imports each packed chat into its agent's own store, and puts the pictures and files it names where it looks for
    them. One that is here stays as it is, one deleted here stays deleted, and one whose agent did not come back is
    ``no_agent``: asked again once the agent is here. A chat comes back whole or not at all. Then an agent with no chat of its own gets the one it had (*default_chats*)."""

    # The store takes no id back that it holds a mark of, a sweep's included.
    gone = deleted_chats(swept=True)
    files_back = files_back or FilesBack({}, lambda _key: None)
    return [row for key, data in files.items()
            for row in _take_back(key, data, client_scope, gone, dict(default_chats or {}), files_back)]


def _take_back(key: str, data: bytes, client_scope: str | None, gone: Collection[str],
               default_chats: Mapping[str, str], files_back: FilesBack) -> list[TakenBack]:
    from agent_runtime.chats import ChatNotFound, chat_holder, open_chat

    parts = _read_chat(key, data)
    if parts is None:
        return [TakenBack(key, "", "damaged")]
    root_id, title = parts[0]["id"], str(parts[-1].get("title") or "")
    if any(_key(part["id"]) in gone for part in parts):
        return [TakenBack(key, title, "deleted_here")]
    if refused := _refused_owner(parts, client_scope):
        return [TakenBack(key, title, refused)]
    try:
        with open_chat(root_id) as (_chat, db):
            here = _parts_here(db, root_id)
    except ChatNotFound as exc:
        if exc.reason != "session_not_found":
            raise PhoneCopyRefused("store_damaged", "chats") from exc
        here = None
    scope = _agents_store(chat_holder(parts[0]))
    places = files_back.places(root_id, parts, scope.head_home) if scope else []
    outcome = "already_here"
    if here is None:
        here = with_new_places([_for_this_phone(part) for part in parts], places)
        if (outcome := _import(here, scope)) != "restored":
            return [TakenBack(key, title, outcome)]
    _set_default(root_id, default_chats)
    # After the chat: a stop between the two leaves a chat that looks for its files, and the next run puts them there.
    return [TakenBack(key, title, outcome), *files_back.put(places, here)]


def _for_this_phone(part: dict[str, Any]) -> dict[str, Any]:
    """The part as a chat this phone opens. The session owner's route is not in the copy, and a ``local`` row without one
    is damaged to it: listed, and never opened. Without a route and a name it is adopted when it is opened. The name is the
    number the lost phone gave the app, and another phone gives another one."""

    # MUTATION: hand the part on as it is and test_a_chat_that_came_back_opens_on_another_phone finds it refused.
    kept = {key: value for key, value in part.items() if key != "user_id"}
    return {**kept, "source": "desktop"} if part.get("source") == "local" else kept


def _parts_here(db: Any, root_id: str) -> list[dict[str, Any]]:
    lineage = db.maintenance.export_session_lineage(root_id, include_compacted=True, include_inactive=True)
    return [{"cwd": part.session.as_dict().get("cwd"), "messages": [message.as_wire_row() for message in part.messages]}
            for part in (lineage.segments if lineage else ())]


def _read_chat(key: str, data: bytes) -> list[dict[str, Any]] | None:
    try:
        said = json.loads(data)
        parts = said["parts"]
        whole = said["format"] == 1 and parts and all(
            isinstance(part, dict) and isinstance(part["id"], str) and isinstance(part["messages"], list) for part in parts)
        # Each part goes on from the one before it: a row that names some other chat as its parent is not of this one.
        chained = whole and all(part.get("parent_session_id") == before["id"] for before, part in pairwise(parts))
        return parts if chained and key == _key(parts[0]["id"]) else None
    except (ValueError, KeyError, TypeError, RecursionError):
        return None


def _refused_owner(parts: list[dict[str, Any]], client_scope: str | None) -> str:
    from agent_runtime.chats import ConversationOwnerError, recorded_client_scope

    try:
        # MUTATION: drop this and test_a_chat_of_another_account_does_not_come_back finds it here.
        if any(recorded_client_scope(part) not in (None, client_scope) for part in parts):
            return "other_account"
    except ConversationOwnerError:
        return "damaged"
    return ""


def _import(parts: list[dict[str, Any]], scope: Any | None) -> str:
    from agent_runtime.chats import SessionDbAccess, open_chat_session_db

    if scope is None:
        return "no_agent"
    db = open_chat_session_db(scope, access=SessionDbAccess.WRITE)
    if db is None:
        raise PhoneCopyRefused("store_damaged", "chats")
    try:
        done = db.maintenance.import_sessions(parts)
    finally:
        db.close()
    if done.ok:
        return "restored"
    return "too_big" if any("limit" in str(error) for error in done.errors) else "damaged"


def _agents_store(instance_id: str | None) -> Any | None:
    """Where the agent's own chats lie; ``None`` when it is not on this phone."""

    from agent_runtime.agents import AgentStore, PersonaInstanceStore
    from agent_runtime.chats import ChatHeadSource, ChatSessionScope
    from agent_runtime.vocabulary import NotFound
    from hermes_cli.profiles import get_profile_dir

    try:
        persona = AgentStore().get(PersonaInstanceStore().get(instance_id or "").persona_id)
    except (NotFound, FileNotFoundError):
        return None
    home = get_profile_dir(persona.hermes_profile) if persona.hermes_profile else None
    return ChatSessionScope(home, ChatHeadSource.INSTANCE_RECORDED) if home is not None and home.is_dir() else None


def _set_default(root_id: str, default_chats: Mapping[str, str]) -> None:
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.chat_binding import bind_chat
    from agent_runtime.vocabulary import NotFound

    store = PersonaInstanceStore()
    for instance_id in (agent for agent, chat in default_chats.items() if chat == root_id):
        try:
            agent = store.get(instance_id)
        except (NotFound, FileNotFoundError):
            continue
        if not agent.default_chat_session_id:
            bind_chat(store, persona_id=agent.persona_id, persona_instance_id=agent.id, session_id=root_id)
