"""A chat's own facts: small values kept on the chat itself, each with a revision, read, compared, saved and announced
one way. The standing rule is the first.

A fact is one key of the chat root's ``model_config``, ``{**value, "revision": n}``. It is never deleted once set, so a
revision never repeats: a clear is a value of its own. A move and a rewind keep every fact; a branch the fork makes
copies all but :data:`BRANCH_LEAVES_BEHIND`. A fact that upstream's own branch, ``/new`` and a helper's chat have to
keep too is named in ``chats``' ``KEPT_BY_CONTINUATIONS``.

* :class:`ChatFact` — what a user of this module says of its value.
* :func:`chat_fact` — the value a read answers (``None`` when never set); :func:`fact_in` — the same of a config at hand.
* :func:`set_chat_fact` — the one writer: compare-and-set on the revision, the chat's owner rule first, then one notice
  to the chat's readers (``chat_list_moves``).
* :func:`chat_to_write` — the opening, locking and owner check alone, for a write that has no revision.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from agent_runtime.vocabulary import ERR_HANDLER_FAILED, ERR_INVALID_PARAMS, Refusal
from agent_runtime.upstream_doors import session_record_row

__layer__ = "stores"
__all__ = ["BRANCH_LEAVES_BEHIND", "ChatFact", "ChatFactRefused", "WritableChat", "chat_fact", "chat_to_write",
           "fact_in", "set_chat_fact", "stored_config"]

#: The facts a branch starts without (``chat_undo``'s branch takes them off its copy).
BRANCH_LEAVES_BEHIND = ("standing_rule",)


class ChatFactRefused(Refusal, Exception):
    """A typed refusal: ``reason`` is the wire's ``data.reason``; ``data`` rides beside it."""

    wire_codes = {"not_a_chat_root": ERR_INVALID_PARAMS, "chat_session_db_unavailable": ERR_HANDLER_FAILED}

    def __init__(self, reason: str, message: str, **data: Any):
        super().__init__(message)
        self.reason = reason
        self.data = data

    @property
    def wire_code(self) -> int:
        return ERR_HANDLER_FAILED if self.reason.endswith("_unreadable") else super().wire_code


@dataclass(frozen=True, slots=True)
class ChatFact:
    """One kind of fact. ``key``: its ``model_config`` key, which its refusals begin with (``<key>_unreadable``,
    ``<key>_revision_conflict``) unless ``refused_as`` says another word. ``called``: its name in a sentence.
    ``change_kind``: its notice's. ``reads``: the stored value without its revision, checked; ``ValueError`` when it is
    malformed."""

    key: str
    called: str
    change_kind: str
    reads: Callable[[Mapping[str, Any]], dict[str, Any]]
    refused_as: str = ""

    @property
    def refusal(self) -> str:
        return self.refused_as or self.key


@dataclass(frozen=True, slots=True)
class WritableChat:
    """An agent chat's root, open for writing under its config lock by an account that may."""

    db: Any
    session_id: str
    instance_id: str
    owner: str | None
    config: Mapping[str, Any]


def stored_config(raw: Any) -> dict[str, Any]:
    """A row's ``model_config``; ``ValueError`` when it does not read."""

    config = json.loads(raw) if isinstance(raw, str) and raw.strip() else (raw or {})
    if not isinstance(config, dict):
        raise ValueError("chat model_config is not an object")
    return config


def fact_in(fact: ChatFact, config: Mapping[str, Any]) -> dict[str, Any] | None:
    """The value of *fact* in a chat's ``model_config`` with its ``revision``, as :func:`chat_fact`."""

    stored = config.get(fact.key)
    if stored is None:
        return None
    revision = stored.get("revision") if isinstance(stored, dict) else None
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
        raise ValueError(f"stored {fact.called} is malformed")
    return {**fact.reads(stored), "revision": revision}


def chat_fact(fact: ChatFact, session_db: Any, root_session_id: str) -> dict[str, Any] | None:
    """The value of *fact* on chat root *root_session_id* with its ``revision``, or ``None`` when it was never set.
    Raises ``ValueError`` on an unreadable record: a read never guesses."""

    row = session_record_row(session_db, root_session_id)
    return None if row is None else fact_in(fact, stored_config(row.get("model_config")))


@contextmanager
def chat_to_write(session_id: str, client_scope: str | None, *, called: str, unreadable: str) -> Iterator[WritableChat]:
    """Agent chat root *session_id*, open for one short write. Raises :class:`ChatFactRefused` (``not_found``,
    ``not_a_chat_root``, ``chat_session_db_unavailable``, *unreadable*) and the owner rule's own
    ``conversation_owner_changed``. *called* is what is written, in a sentence."""

    from agent_runtime.store import chat_root_config_lock
    from agent_runtime.chats import ChatNotFound, ConversationOwnerError, chat_in, open_chat, open_chat_writer

    try:
        if client_scope is not None:  # before the lock: the answer may be another computer's
            with open_chat(session_id) as (asked, _):
                asked.require_owner(client_scope)
        with open_chat_writer(session_id) as db, chat_root_config_lock(session_id):
            if (chat := chat_in(db, session_id)) is None:
                raise ChatNotFound("session_not_found")
            # MUTATION: skip this call and the other-account rows redden.
            owner = chat.require_owner(client_scope)
            try:
                config = stored_config(chat.row.get("model_config"))
            except ValueError as exc:
                raise ChatFactRefused(unreadable, f"This chat's {called} is unreadable.") from exc
            # A compression continuation names its root; a fact lives only on the root an agent chat is.
            if not chat.is_root or not chat.instance_id:
                raise ChatFactRefused("not_a_chat_root", f"A {called} is set on an agent chat's root.")
            yield WritableChat(db, session_id, chat.instance_id, owner, config)
    except ChatNotFound as exc:
        if exc.reason == "session_not_found":
            raise ChatFactRefused("not_found", "This chat is no longer saved.") from exc
        raise ChatFactRefused("chat_session_db_unavailable", "This chat's store could not be opened.") from exc
    except ConversationOwnerError as exc:
        if exc.reason != "session_not_found":
            raise
        raise ChatFactRefused("not_found", "This chat is no longer saved.") from exc


def set_chat_fact(fact: ChatFact, value: Mapping[str, Any], *, session_id: str, expected_revision: int,
                  client_scope: str | None, allows: Callable[[Mapping[str, Any]], None] | None = None) -> dict[str, Any]:
    """Save *value* as *fact* of chat root *session_id* when its revision is still *expected_revision* (``0``: never
    set), tell the chat's readers and answer it with its new ``revision``. Raises what :func:`chat_to_write` does and
    ``<key>_revision_conflict`` with the current ``revision``. ``allows`` is asked with the chat's whole config as it
    would be saved, inside the same lock, and raises to refuse it."""

    unreadable = f"{fact.refusal}_unreadable"
    with chat_to_write(session_id, client_scope, called=fact.called, unreadable=unreadable) as chat:
        try:
            current = fact_in(fact, chat.config)
        except ValueError as exc:
            raise ChatFactRefused(unreadable, f"This chat's {fact.called} is unreadable.") from exc
        revision = current["revision"] if current else 0
        # MUTATION: drop this compare and the stale-revision row reddens.
        if expected_revision != revision:
            raise ChatFactRefused(f"{fact.refusal}_revision_conflict", f"The {fact.called} changed since it was read.",
                                  revision=revision)
        saved = {**value, "revision": revision + 1}
        if allows is not None:
            allows({**chat.config, fact.key: saved})
        chat.db.sessions.patch_model_config(session_id, {fact.key: saved})
    _announce(chat, fact.change_kind)
    return saved


def _announce(chat: WritableChat, change_kind: str) -> None:
    from agent_runtime.chat_binding import announce_chat_list_move

    persona_id = chat.config.get("persona_id")
    # MUTATION: pass client_scope=None and the other-account-hears-it row reddens.
    announce_chat_list_move(session_id=chat.session_id, persona_instance_id=chat.instance_id,
                            persona_id=persona_id if isinstance(persona_id, str) else None,
                            change_kind=change_kind, client_scope=chat.owner)
