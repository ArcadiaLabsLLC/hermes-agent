"""An old chat the old engine compressed is adopted whole, under its first part's id.

The old engine left such a chat as several rows, each continuing the one before. Upstream's session authority adopts
the newest one alone and names the chat after it, so nothing that calls the chat by the id its owner knows it by
reached it. The three seams here make its receipt hold every part, as the one of a chat the authority compressed
itself does. Any other chat is adopted as upstream does.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agent_runtime.chats.sessions.chat_record import chat_holder, chat_in
from agent_runtime.chats.sessions.conversation_owner import ConversationOwnerError, recorded_client_scope
from agent_runtime.chats.sessions.switch_backup import ChatNotAdopted

__layer__ = "stores"
__all__ = ["bind_old_chat_parts", "follow_old_chat_parts", "old_chat_first_part", "old_chat_parts"]

#: What makes a row a chat of its own, not a part of the one it names.
_FORKS = ("_branched_from", "_delegate_from", "_reset_from")


def old_chat_first_part(store: Any, row: Any) -> Any:
    """The row to adopt for *row*: the first part of an agent's chat, else *row* itself."""

    first, seen = row, {row.session_id}
    while (first.parent_session_id and first.parent_session_id not in seen
           and not any((first.model_config or {}).get(key) for key in _FORKS)
           and (before := store.sessions.get(first.parent_session_id)) is not None
           and before.end_reason == "compression"):
        seen.add(before.session_id)
        first = before
    # MUTATION: leave out the agent check and test_a_plain_old_chat_goes_upstreams_way opens by its first part.
    if first is row or (chat := chat_in(store, first.session_id)) is None or chat.instance_id is None:
        return row
    _require_no_writer(store, seen)
    return first


def _require_no_writer(store: Any, parts: set[str]) -> None:
    """Refuse while another process writes in one of *parts*; upstream asks this for the first alone."""

    from gateway.session_local_migration import registry_unprovable, writer_held
    from hermes_cli.active_sessions import ActiveSessionRegistryError, active_session_holders_guard, is_authority_lease

    try:
        for part in parts:
            with active_session_holders_guard(part, registry_home=store.scope.profile_dir) as holders:
                if held := next((entry for entry in holders if not is_authority_lease(entry)), None):
                    raise writer_held(held)
    except ActiveSessionRegistryError as exc:
        raise registry_unprovable() from exc


def follow_old_chat_parts(authority: Any, session_id: str) -> None:
    """Move the turns of an adopted chat on to its newest part, with upstream's own catch-up. One cut short here is
    taken up by upstream when it next restores the chat."""

    from gateway.session_persistence import authority_persistence

    bindings = authority_persistence(authority).bindings
    # MUTATION: skip this and the first opening of test_an_old_chat_of_several_parts is refused.
    if bindings.binding_marks(session_id).policy and bindings.compression_adoptable(held := bindings.receipt(session_id)):
        bindings.adopt_untracked_compression(epoch=authority.epoch, session_id=session_id, expected=held)


def _next_parts(read: Any, row: dict[str, Any]) -> list[dict[str, Any]]:
    """The rows a compression of *row* went on in, as upstream walks them, but every one when there are two."""

    def forked(child: dict[str, Any]) -> bool:
        try:
            config = json.loads(child["model_config"] or "{}")
        except ValueError:
            return False  # a part that does not read
        return isinstance(config, dict) and any(config.get(key) is not None for key in _FORKS)

    if row["end_reason"] != "compression":
        return []
    children = [dict(child) for child in read("SELECT * FROM sessions WHERE parent_session_id=?", (row["id"],))]
    return [child for child in children if child["source"] != "tool" and child.get("created_source") != "subagent"
            and not forked(child)]


def old_chat_parts(read: Any, root: str) -> list[dict[str, Any]]:
    """Every part of the old chat *root*, first to newest, each as its stored row; none when the store does not hold it.
    *read* answers one SQL query. Raises :class:`ChatNotAdopted` for a chat that is not one line, holds a part that does
    not read, or one of another account."""

    parts, accounts = [dict(row) for row in read("SELECT * FROM sessions WHERE id=?", (root,))], []
    for part in parts:  # grows as it goes
        following = _next_parts(read, part)
        # MUTATION: take the first of two and the split chat of test_an_old_chat_that_is_not_one is opened.
        if len(following) > 1 or following and following[0]["id"] in {held["id"] for held in parts}:
            raise ChatNotAdopted("chat_diverged", f"{root}: two parts go on from {part['id']}")
        parts.extend(following)
        try:
            accounts.append((recorded_client_scope(part), part["user_id"]))
        except ConversationOwnerError:
            raise ChatNotAdopted("chat_unreadable", f"{root}: {part['id']}") from None
        # A part that lost its account is its chat's; one that names another is not.
        # MUTATION: drop this and the same test's chat with another account's part is opened.
        if any(own not in (None, first) for own, first in zip(accounts[-1], accounts[0])):
            raise ChatNotAdopted("conversation_owner_changed", f"{root}: {part['id']}")
    return parts


def bind_old_chat_parts(holder: Any, conn: Any, receipt: dict[str, Any], owner: Any) -> bool:
    """Bind every part of the agent's chat *receipt* names, inside the adoption's one write; False for a chat of one
    part or no agent's, which is upstream's to bind. Each part passes what upstream asks of the one it binds; when one
    does not, the chat is refused and nothing is written."""

    from persistence.core.canonical import canonical_json
    from persistence.core.errors import AuthorityRefusal
    from persistence.sqlite.authority._binding_history import BINDING_PREFIX
    from persistence.sqlite.authority._runtime_guards import require_idle
    from persistence.sqlite.conversation._store.local_migration import LEGACY_PREFIX
    from persistence_assembly import store_owner_name
    from session_rules.legacy_local import binding_names, client_history_row, validate_legacy_row

    root, principal = receipt["session_id"], receipt["principal_id"]
    if chat_holder(dict(conn.execute("SELECT * FROM sessions WHERE id=?", (root,)).fetchone())) is None:
        return False
    try:
        parts = old_chat_parts(lambda sql, values: conn.execute(sql, values).fetchall(), root)
    except ChatNotAdopted as refused:
        raise AuthorityRefusal(refused.reason, field="old_chat", detail=refused.detail) from refused
    if len(parts) == 1:
        return False
    own_profile = store_owner_name(Path(receipt["profile_id"]))
    for part in parts:
        validate_legacy_row(own_profile, part, subject=principal, rule=owner)
        imported = conn.execute("SELECT value FROM state_meta WHERE key=?", (BINDING_PREFIX + part["id"],)).fetchone()
        if imported and not binding_names(imported[0], principal, owner):
            raise AuthorityRefusal("permission_denied")
    # Its newest part's turn lease is the whole chat's.
    require_idle(holder, conn, [part["id"] for part in parts])
    if conn.execute("SELECT 1 FROM state_meta WHERE key=?", (LEGACY_PREFIX + root,)).fetchone():
        raise AuthorityRefusal("storage_unavailable")
    for part in parts:
        conn.execute(
            "UPDATE sessions SET source=?,session_key=?,chat_id=?,user_id=?,chat_type='dm',origin_json=? WHERE id=?",
            ("desktop" if client_history_row(part, owner) else part["source"], receipt["route"], root, principal,
             canonical_json(receipt["entry"]["origin"]), part["id"]))
    conn.execute("INSERT INTO state_meta(key,value) VALUES(?,?)", (LEGACY_PREFIX + root, canonical_json(
        {key: receipt[key] for key in ("session_id", "profile_id", "principal_id", "legacy_session_id")})))
    return True
