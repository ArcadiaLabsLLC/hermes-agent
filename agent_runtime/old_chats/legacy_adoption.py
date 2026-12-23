"""Moves an agent's older chat out of the chat head's store into its own profile's, where the session authority runs it.

A chat from before agents kept their chats in their own profile lies in the chat head's ``state.db``, which no
persona's owner reads. :func:`adopt_chat` moves one with upstream's ``lineage_adoption``: every row, its metadata (so
its account) and its goal go over, and the head's copy is archived, never deleted. A chat the old engine kept, there or
already in its profile's store, is settled once (:func:`_settle_old_chat`) so the session authority runs and lists it as that
engine did. Nothing sweeps at a start: whoever is about to list the chats asks, and the session authority itself before
it opens one (:func:`settle_before_opening`), so no way in gets ahead of it. The first of all makes the namespace's
backup (``switch_backup``): once upstream has opened an old chat, the engine it came from refuses it.
"""

from __future__ import annotations

import asyncio
import functools
import logging
import time
from collections.abc import Collection, Iterator, Mapping, Sequence
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import Any

from agent_runtime.agents import PersonaInstanceStore, agent_home
from agent_runtime.chats import (
    PERSONA_CHAT_SESSION_SOURCE, SETTLED_MARK, UNSTAMPED, ConversationOwnerError, PersonaChatBusyError,
    agent_chat_sql, chat_holder, chat_in, chat_session_db, owner_row, persona_chat_root_lease, recorded_chat_holder,
    recorded_client_scope, root_of_home, row_metadata)
from agent_runtime.chat_settings import (
    apply_chat_model_override, chat_model_override_from_config, chat_session_model_config, stored_reasoning_effort)
from agent_runtime.chat_history import mark_compacted_rows
from agent_runtime.old_chats.old_chat_parts import follow_old_chat_parts, old_chat_parts
from agent_runtime.old_chats.switch_backup import ChatNotAdopted, backup_chats_once
from agent_runtime.upstream_doors import session_db_execute_write, session_db_read_all, session_record_row
from persistence.conversation.sessions import END_REASON_ADOPTED

__layer__ = "lanes"
__all__ = ["adopt_chat", "adopt_legacy_chats", "adopt_legacy_chats_rpc", "settle_before_opening",
           "settled_effort", "unsettled_config"]

logger = logging.getLogger(__name__)

#: Home's prepared chat (``home_next_chat``: an account's own independent chat) with a person's message in it. A group
#: discussion's member chat, also hidden, is not independent; Eternia offers no way to hide a chat.
_FINISHED_BUT_HIDDEN = """hidden=1 AND archived=0 AND json_valid(model_config)
    AND json_extract(model_config,'$.independent_conversation')=1
    AND COALESCE(json_extract(model_config,'$.client_scope'),'')<>''
    AND EXISTS (SELECT 1 FROM messages m WHERE m.session_id=sessions.id AND m.role='user'
                AND COALESCE(m.display_kind,'')<>'hidden')"""

#: The effort a person picked for a chat that follows its agent's model, which upstream's opening drops.
_EFFORT = "old_engine_effort"
#: True when the agent runs the one kind of model that has the effort ``persistent``, asked as its chat is opened.
_PERSISTENT_FITS = "old_engine_effort_fits"

#: How long a second caller waits for the first one's move of the same chat, and how long for anything else that holds
#: it: a turn runs for minutes, a check whether one does is over at once.
_WAIT_S, _CHECK_S = 10.0, 0.5


def adopt_chat(profile_home: Path, session_id: str, *, wait_s: float | None = None) -> bool:
    """Whether the store of the profile at *profile_home* holds chat *session_id* now, moved there when the chat head
    held it for an agent, live or retired, of that profile. False when neither store has it for one.

    Safe to repeat and to call from two processes at once. Raises :class:`ChatNotAdopted` when nothing may be settled or
    the move fails, or ``PersonaChatBusyError`` while a turn runs in the chat (after *wait_s*): its lease is held for
    the whole move."""

    return _adopt(profile_home, session_id, wait_s)


@contextmanager
def _leased(session_id: str, wait_s: float | None) -> Iterator[None]:
    """The chat's lease, for the whole move. ``PersonaChatBusyError`` when a turn runs in it, without waiting for that."""

    start, wait = time.monotonic(), _WAIT_S if wait_s is None else wait_s
    with ExitStack() as held:
        while True:
            try:
                held.enter_context(persona_chat_root_lease(session_id, observer_kind="adoption"))
                break
            except PersonaChatBusyError as busy:
                # MUTATION: wait alike for both and test_a_page_of_old_chats_never_waits_for_a_running_one is slow.
                moving = busy.owner.get("observer_kind") == "adoption"
                if time.monotonic() - start >= (wait if moving else min(wait, _CHECK_S)):
                    raise
                time.sleep(0.02)
        yield


def _adopt(profile_home: Path, session_id: str, wait_s: float | None, *, one_of_many: bool = False) -> bool:
    from lineage_adoption import adopt_session_lineage
    from persistence_assembly import open_persistence, profile_scope

    head = _old_store_of(profile_home)
    if _same_home(head, profile_home) or not (agent := _held_for(head, profile_home, session_id)):
        if session_id in _unsettled(profile_home, session_id):
            _require_one_chat(session_id, profile_home)
            backup_chats_once(profile_home)
            with (_leased(session_id, wait_s),
                  open_persistence(profile_scope(home=profile_home)) as store):
                _settle_old_chat(store, head, session_id)
        return _holds(profile_home, session_id)
    _require_one_chat(session_id, head, profile_home)
    backup_chats_once(profile_home)
    with _leased(session_id, wait_s):
        if not _holds(head, session_id):  # another caller moved it meanwhile
            return _holds(profile_home, session_id)
        with (open_persistence(profile_scope(home=profile_home)) as store,
              open_persistence(profile_scope(home=head)) as donor):
            # The goal goes first: a move cut short is taken up again from the head's copy, until that one is archived.
            # MUTATION: skip this and test_an_older_chat_moves's chat loses its goal.
            for item in donor.lineage.chain(session_id):
                key = f"goal:{item}"
                if store.state_meta.get(key) is None and (goal := donor.state_meta.get(key)) is not None:
                    store.state_meta.set(key, goal)
            _settle_old_chat(donor, head, session_id)
            if store.sessions.get(session_id) is not None:  # moved before, wholly or not
                _bring_newer_messages(store, donor, session_id)
                _settle_old_chat(store, head, session_id)
                adopt_session_lineage(store, donor, session_id, retire_donor=False)
                _follow_the_heads_parts(store, donor, session_id)
            moved = adopt_session_lineage(store, donor, session_id)
            # ``donor_retired`` False: the head's copy grew meanwhile, and those messages are there alone.
            if not moved["adopted"] or not moved["donor_retired"]:
                raise ChatNotAdopted("chat_move_failed", f"{session_id}: {moved.get('error') or moved.get('errors')}")
    if not one_of_many:
        _keep_new_chats_here(profile_home, agent=agent)
    return True


def _require_readable(session_id: str, home: Path) -> None:
    """Refuse a chat with a part whose metadata the owner check cannot read: every writer after this reads it as empty
    and writes it anew, and a chat without its account in it is open to every account."""

    from persistence_assembly import open_persistence_reader

    with open_persistence_reader(home) as db:
        for part in db.lineage.chain(session_id):
            try:
                # MUTATION: skip this and the like check in old_chat_parts, and test_a_chat_that_does_not_read_stays_nobodys reddens.
                recorded_client_scope(session_record_row(db, part) or {})
            except ConversationOwnerError as unread:
                raise ChatNotAdopted("chat_unreadable", part) from unread


def _require_one_chat(session_id: str, *homes: Path) -> None:
    """Refuse, before anything is written, an old chat whose parts, in any of *homes*, are not one readable chat's
    (:func:`old_chat_parts`), or that both engines compressed since it moved from the first of *homes* to the second."""

    from persistence_assembly import open_persistence_reader

    held = []
    for home in homes:
        if (home / "state.db").is_file():
            with open_persistence_reader(home) as db:
                parts = old_chat_parts(lambda sql, values: session_db_read_all(db, sql, values), session_id)
                held.append([part["id"] for part in parts])
    if len(held) == 2 and held[1]:
        theirs, here = held
        missing = next((at for at, part in enumerate(theirs) if part not in here), 0)
        # MUTATION: leave this to the move and test_a_chat_the_older_engine_compressed_after_the_move finds the head's
        # words in the refused one.
        if missing and here[-1] != theirs[missing - 1]:
            raise ChatNotAdopted("chat_diverged", session_id)


def _bring_newer_messages(store: Any, donor: Any, session_id: str) -> None:
    """Append what an older engine wrote into the head's copy after the chat had moved: everything past the last
    message both copies hold, in order, after the turns the profile's own copy ran since."""

    from persistence.conversation.messages import NewMessage, RowVisibility, TranscriptRead, TranscriptView

    every = TranscriptRead(view=TranscriptView.ALL)
    held = {row.message_uid for part in store.lineage.chain(session_id) for row in store.messages.read_transcript(part, every)}
    # A part only the head has comes over whole with the move.
    theirs = [row for part in donor.lineage.chain(session_id) if store.sessions.get(part) is not None
              for row in donor.messages.read_transcript(part, every)]
    shared = max((at for at, row in enumerate(theirs) if row.message_uid in held), default=-1)
    newer = [NewMessage.from_live(row.as_wire_row()) for row in theirs[shared + 1:]
             if row.visibility is not RowVisibility.REWOUND]
    if newer:
        # MUTATION: drop this and test_turns_an_older_engine_wrote_after_the_move_come_over loses them.
        store.messages.append_batch(store.lineage.tip(session_id), newer)


def _follow_the_heads_parts(store: Any, donor: Any, session_id: str) -> None:
    """A chat the older engine compressed after the move goes on in the head's newest part, now here too."""

    theirs = donor.lineage.chain(session_id)
    for part, following in zip(theirs, theirs[1:]):
        if following in store.lineage.chain(session_id):
            continue
        if store.lineage.tip(session_id) != part:
            raise ChatNotAdopted("chat_diverged", session_id)  # both engines compressed it since the check
        store.sessions.reopen(part)
        store.sessions.end(part, "compression")
        # The session authority takes on a part that carries the marks of the chat it already runs.
        # MUTATION: skip this and the chat of test_a_chat_the_older_engine_compressed_after_the_move no longer opens.
        marks = "source,session_key,chat_id,user_id,chat_type,origin_json"
        session_db_execute_write(store, lambda conn: conn.execute(
            f"UPDATE sessions SET ({marks})=(SELECT {marks} FROM sessions WHERE id=?1) "
            "WHERE id=?2 AND (SELECT chat_id FROM sessions WHERE id=?1) IS NOT NULL", (part, following)))


def _keep_new_chats_here(home: Path, *, agent: str | None = None, left: Collection[str | None] = ()) -> None:
    """Point each agent of the profile at *home* whose chats all left the head at its own store. An agent placed before
    agents had one (``chat_head_kind`` null or ``process``) names the head, and an older engine goes on writing there.
    ``agent``: that one alone, and the head is asked; else ``left``, the agents the caller found chats of there."""

    from agent_runtime.vocabulary import CHAT_HEAD_KIND_PER_PROFILE

    head = _old_store_of(home)
    if _same_home(head, home):
        return
    for seat in PersonaInstanceStore().list_all():
        if (seat.chat_head_kind == CHAT_HEAD_KIND_PER_PROFILE or seat.id in left or agent not in (None, seat.id)
                or not _runs_here(home, seat.id) or agent and _head_holds_one_of(head, agent)):
            continue
        backup_chats_once(home)
        PersonaInstanceStore().patch_fields(seat.id, chat_head_home=str(home), chat_head_kind=CHAT_HEAD_KIND_PER_PROFILE)


def _head_holds_one_of(head: Path, agent: str) -> bool:
    """Whether the store at *head* still holds a chat of *agent*; stops at the first. Its minted ids are asked first,
    so that only an agent whose last chat left has every row looked at, once."""

    from persistence_assembly import open_persistence_reader

    minted = f"persona_chat_{agent}_"
    with open_persistence_reader(head) as db:
        return any(chat_holder(row) == agent and (chat := chat_in(db, row["id"])) is not None and chat.is_root
                   for among in (("id BETWEEN ? AND ?", minted, f"{minted}~"), ("1",)) for row in _chat_rows(db, *among))


def _chat_rows(db: Any, among: str, *facts: str) -> Iterator[dict[str, Any]]:
    """What says whose each agent chat in *db* is, a hundred rows read at a time."""

    after = ""
    while rows := session_db_read_all(
            db, f"SELECT id, source, model_config FROM sessions WHERE {among} AND id>? AND {agent_chat_sql()} "
                "ORDER BY id LIMIT 100", [*facts, after]):
        yield from ({"id": item, "source": source, "model_config": config} for item, source, config in rows)
        after = rows[-1][0]


async def settle_before_opening(authority: Any, session: Any) -> None:
    """The session authority's first step when it opens the chat *session* names, by its id, a part's, or its title:
    settle it if it is an old one. Raises ``AuthorityRefusal`` with the reason, and the chat stays closed and as it is,
    when that cannot be done now. A chat the authority already ran stays open while it is busy."""

    if isinstance(session, str) and session:
        # Off the event loop: a move, or the first one's backup, takes seconds.
        await asyncio.to_thread(_settle_before_opening, authority, session)


def _settle_before_opening(authority: Any, session: str) -> None:
    from persistence.core.errors import AuthorityRefusal

    home = Path(str(authority.profile_id))
    head = _old_store_of(home)
    ran_here = False
    try:
        found = _root_of(home, session) or _root_of(head, session)
        if found is None:
            return
        session_id, ran_here = found
        _adopt(home, session_id, 0.0 if ran_here else None)
        if not ran_here:
            _note_whether_persistent_fits(home, session_id)
        if ran_here:
            follow_old_chat_parts(authority, session_id)
    except PersonaChatBusyError:
        if not ran_here:
            raise AuthorityRefusal("session_busy", field="old_chat") from None
    except ChatNotAdopted as refused:
        if ran_here and refused.reason == "chat_move_failed":
            return  # its own copy is whole; what the head holds beyond it waits for the next call
        raise AuthorityRefusal(refused.reason, field="old_chat", detail=refused.detail or str(refused.facts)) from refused


def _note_whether_persistent_fits(home: Path, session_id: str) -> None:
    """For :func:`settled_effort`: upstream refuses to open a chat that asks for ``persistent`` on a model without it, and
    the agent's model may have changed since the chat was settled."""

    from agent.reasoning_effort import route_supports_persistent_reasoning
    from agent_runtime.runtime_config import configuration_at
    from persistence_assembly import open_persistence, profile_scope

    with open_persistence(profile_scope(home=home)) as store:
        row = store.sessions.get(session_id)
        config = (row.model_config if row is not None else None) or {}
        if config.get(_EFFORT) != "persistent":
            return
        # The profile's own model, which is the one upstream checks: an agent that takes its install's has none there.
        # With the install's read too, such a chat was refused as it was opened.
        model = configuration_at(home).get("model")
        model = model if isinstance(model, dict) else {"default": model}
        fits = route_supports_persistent_reasoning(
            model.get("provider"), model.get("default"), model.get("api_mode"), model.get("base_url"))
        if config.get(_PERSISTENT_FITS) is not fits:
            store.sessions.patch_model_config(session_id, {_PERSISTENT_FITS: fits})


def _root_of(home: Path, session: str) -> tuple[str, bool] | None:
    """The agent's chat *session* names in the store at *home*, and whether the session authority opened it before."""

    from persistence_assembly import open_persistence_reader

    if not (home / "state.db").is_file():
        return None
    with open_persistence_reader(home) as db:
        chat = chat_in(db, session) or ((named := db.sessions.resolve_by_title(session)) and chat_in(db, named)) or None
    if chat is not None:  # one the session authority runs already too: it would write the metadata anew
        _require_readable(str(chat.root["id"]), home)
    # MUTATION: answer None for one no agent holds and the authority rewrites it with no backup made.
    old = chat is not None and chat.root.get("source") == PERSONA_CHAT_SESSION_SOURCE
    if old and (chat.root.get(UNSTAMPED) or not chat.instance_id and row_metadata(chat.root).get("persona_instance_id")):
        # The chat it goes on from is gone, or its id and its metadata name two agents: nobody can say whose it is.
        # MUTATION: open it and test_a_chat_that_never_said_its_root loses it from the lists.
        raise ChatNotAdopted("agent_unreadable", str(chat.root["id"]))
    return (str(chat.root["id"]), not old) if old or chat is not None and chat.instance_id else None


def _settle_old_chat(db: Any, head: Path, session_id: str) -> None:
    """Record in the chat's rows, once, what the old engine kept elsewhere. Its model: the one picked for this chat,
    else its agent's current one; unsettled, upstream freezes the route that last billed the chat, and refuses to open
    one that names no model. Its place in the lists: Home's prepared chat stayed hidden after the person wrote in it.
    An effort picked with no model is noted for :func:`settled_effort`. Whose it is, where only its label and its id
    said so (:func:`_whose`): opening replaces the label. A chat about to move is settled on the head's
    rows, so a move cut short repeats it."""

    from agent_runtime.runtime_config import load_agent_runtime_config
    from agent_runtime.store import chat_root_config_lock
    from persistence.conversation.sessions import ReplaceSessionConfig

    if (db.sessions.get(session_id).model_config or {}).get(SETTLED_MARK):
        return
    pick = chat_model_override_from_config(chat_session_model_config(db, session_id)) or {}
    if pick.get("model"):
        mark, model = {}, pick["model"]
        if pick["provider"]:
            mark["gateway_runtime"] = {"provider": pick["provider"], "model": model}
        if pick["reasoning_effort"]:
            mark["reasoning_config"] = {"enabled": True, "effort": pick["reasoning_effort"]}
    else:
        # The name only lets upstream open the chat; a chat that follows its agent never runs on it.
        mark, model = {"follow_profile_config": True}, load_agent_runtime_config(head / "config.yaml").default_model
        if pick.get("reasoning_effort"):
            mark[_EFFORT] = pick["reasoning_effort"]
    with chat_root_config_lock(session_id):
        whose = _whose(db, session_id)
        if session_db_read_all(db, f"SELECT 1 FROM sessions WHERE id=? AND {_FINISHED_BUT_HIDDEN}", [session_id]):
            db.sessions.set_hidden(session_id, False)
        for item in reversed(db.lineage.chain(session_id)):  # the root, whose mark says settled, goes last
            row = db.sessions.get(item)
            name = model if pick.get("model") or not row.model else None
            config = row.model_config or {}
            # MUTATION: leave ``short`` out and test_a_chat_that_never_said_its_root's chats leave every list.
            short = {key: fact for key, fact in whose.items() if not config.get(key)}
            if pick.get("model"):  # the endpoint that billed the last reply is not the pick's
                db.usage.set_billing_route(item, provider=pick["provider"] or "", base_url="")
            mark_compacted_rows(db, item)
            db.sessions.replace_session_config(item, ReplaceSessionConfig(
                model_config={**config, **short, **mark, SETTLED_MARK: True}, model=name or None))


def _whose(db: Any, session_id: str) -> dict[str, str]:
    """The agent, the root and the account of the old chat *session_id*, as the lists and the owner check read them now,
    for each of its rows that is short of one. None is made up: empty for a chat whose id and metadata name two agents
    with no move recorded, that names none, or that only the operator may read, which one fact would open to everyone."""

    row = owner_row(db, session_id) or {}
    if PERSONA_CHAT_SESSION_SOURCE not in (row.get("source"), (config := row_metadata(row)).get("source")):
        return {}
    # MUTATION: stamp an UNSTAMPED row and the orphan of the same test is every account's.
    if row.get(UNSTAMPED) or not (holder := recorded_chat_holder(session_id, config)):
        return {}
    facts = {key: config[key] for key in ("client_scope", "peer_install_id", "lens_monitor_id") if config.get(key)}
    return {**facts, "mission_chat_root_id": session_id, "persona_instance_id": holder}


#: What the session owner writes about a chat's own runs and its settling.
_OWNERS_FACTS = ("_context_route", "_usage_anchor", "gateway_runtime", "provider", "follow_profile_config",
                 "reasoning_config", SETTLED_MARK, _EFFORT, _PERSISTENT_FITS)


def unsettled_config(config: Mapping[str, Any], picked: dict[str, Any] | None) -> dict[str, Any]:
    """The metadata a branch takes from *config*, that of a chat the session owner runs: the branch starts as an old
    engine's chat, and is settled when it is first opened. ``picked``: the model and effort chosen for the first chat,
    None when it runs its agent's."""

    kept = {key: value for key, value in config.items() if key not in _OWNERS_FACTS}
    return apply_chat_model_override(kept, picked or {"clear": True})


def settled_effort(model_config: Any) -> dict[str, str]:
    """``{"reasoning": effort}`` for upstream's create request of a chat settled here that follows its agent's model with
    an effort of its own; empty for every other chat, and for an effort that is no level. ``persistent`` is one model's
    alone, and upstream opens no chat that asks for it on another: there the chat takes its agent's
    (:func:`_note_whether_persistent_fits`)."""

    kept = row_metadata({"model_config": model_config})
    effort = stored_reasoning_effort(kept.get(_EFFORT)) if kept.get(SETTLED_MARK) is True else None
    # MUTATION: drop the mark and a chat with "persistent" on another model no longer opens.
    return {"reasoning": effort} if effort and (effort != "persistent" or kept.get(_PERSISTENT_FITS) is True) else {}


def adopt_legacy_chats_rpc(params: dict[str, Any], **_context: Any) -> dict[str, Any]:
    """RPC ``chat_owner.adopt {session_ids?, limit?}``: :func:`adopt_legacy_chats` for this profile."""

    from hermes_constants import get_hermes_home

    ids, limit = params.get("session_ids"), params.get("limit")
    only = ids if isinstance(ids, list) else None
    # A page is for the list: a chat that cannot move now is shown from where it lies, and is asked for by name when opened.
    return adopt_legacy_chats(Path(get_hermes_home()), only=only, wait_s=0.0 if only is None else None,
                              limit=limit if type(limit) is int and limit >= 0 else None)


def adopt_legacy_chats(home: Path, *, only: Sequence[str] | None = None, limit: int | None = None,
                       wait_s: float | None = None) -> dict[str, Any]:
    """``{adopted, waiting, left}``: moves the chats the chat head still holds for the agents of the profile at *home*
    there, newest first, and settles the old engine's chats already there, *limit* at most done. ``waiting``: the reason of
    each one it could not, for the next call; of a page, not one that another caller is settling right then. ``left``: how many are still to do. ``only``: these chats alone, in the
    order named; no other is looked at, so the answer has no ``left``. When none may be settled now, ``refused`` says why
    (:class:`ChatNotAdopted`'s reason and facts)."""

    moving, unread, settling = _named_chats(home, only) if only is not None else (*_legacy_chats(home), _unsettled(home))
    due = [*moving, *(item for item in settling if item not in moving)]
    done, waiting, answer = [], dict.fromkeys(unread, "agent_unreadable"), {}
    try:
        if due:
            backup_chats_once(home)
    except ChatNotAdopted as refused:
        answer = {"refused": {"reason": refused.reason, **refused.facts}}
    for session_id in due if not answer else ():
        if len(done) == limit:  # MUTATION: count the ones that cannot move too and a page never gets behind them
            break
        try:
            if _adopt(home, session_id, wait_s, one_of_many=only is None):
                done.append(session_id)
        except PersonaChatBusyError as busy:
            # Another caller settles it this moment, or took it so lately that it has not said what for: it stays in
            # ``left``, and is no chat that could not be brought over.
            # MUTATION: name it too and test_a_chat_settled_by_its_opening_is_not_said_to_be_held_up reddens.
            if only is not None or busy.owner.get("observer_kind", "adoption") != "adoption":
                waiting[session_id] = "session_busy"
        except Exception as exc:  # health: allow BLE001 -- one chat that cannot move must not keep the others
            logger.warning("chat %s was not settled for the session authority: %s", session_id, type(exc).__name__)
            waiting[session_id] = exc.reason if isinstance(exc, ChatNotAdopted) else "chat_move_failed"
    adopted = [item for item in done if item in moving]
    if only is None:
        if not answer and (adopted or not due):
            _keep_new_chats_here(home, left={agent for item, agent in moving.items() if item not in adopted})
        answer["left"] = len({*due, *unread} - {*done})
    return {"adopted": adopted, "waiting": waiting, **answer}


def _named_chats(home: Path, named: Sequence[str]) -> tuple[dict[str, str], list[str], list[str]]:
    """:func:`_legacy_chats` and :func:`_unsettled` of the chats *named* alone."""

    head = _old_store_of(home)
    moving, unread, settling = {}, [], []
    for session_id in dict.fromkeys(named):
        try:
            agent = None if _same_home(head, home) else _held_for(head, home, session_id)
        except ChatNotAdopted:  # its agent's record does not read
            unread.append(session_id)
            continue
        if agent:
            moving[session_id] = agent
        settling += _unsettled(home, session_id)
    return moving, unread, settling


def _legacy_chats(home: Path) -> tuple[dict[str, str], list[str]]:
    """``(chats, unread)``: the chats the chat head holds for the agents of the profile at *home*, newest first, each
    with its agent; and those of an agent whose record does not read, so nobody can say which profile it runs in."""

    head = _old_store_of(home)
    if _same_home(head, home) or not (head / "state.db").is_file():
        return {}, []
    from persistence_assembly import open_persistence_reader

    own: dict[str | None, bool | None] = {}
    with open_persistence_reader(head) as db:
        rows = session_db_read_all(db, f"SELECT id FROM sessions WHERE {agent_chat_sql()} ORDER BY started_at DESC, id", [])
        chats, unread = {}, []
        for (session_id,) in rows:
            if (chat := chat_in(db, session_id)) is None or not chat.is_root:
                continue
            if chat.instance_id not in own:
                own[chat.instance_id] = _runs_here(home, chat.instance_id)
            if own[chat.instance_id]:
                chats[session_id] = chat.instance_id
            elif own[chat.instance_id] is None:
                unread.append(session_id)
    return chats, unread


def _runs_here(home: Path, instance_id: str | None) -> bool | None:
    """Whether the agent *instance_id* is, or was, a copy of runs in the profile at *home*; None when nobody can say
    which one does: no agent is named, its record does not read or is gone, or the agent has no profile."""

    try:
        # MUTATION: answer False for an agent nobody can name and test_no_old_chat_is_left_out_in_silence reddens.
        own = agent_home(agent) if (agent := PersonaInstanceStore().holder_agent(instance_id)) else None
    except (OSError, ValueError):
        return None
    return None if own is None else _same_home(own, home)


def _unsettled(home: Path, session_id: str | None = None) -> list[str]:
    """The old engine's chats in the store at *home*, or *session_id* alone when it is one, that were never settled;
    newest first. One the session authority opened before that lost its row's label, not the one in its metadata.
    Without *session_id*, only chats somebody wrote in: a new agent's chat starts in the same form, nothing in it waits
    to be brought over, and its opening settles it as it does an empty old one."""

    from persistence_assembly import open_persistence_reader

    if not (home / "state.db").is_file():
        return []
    written = "EXISTS (SELECT 1 FROM messages m WHERE m.session_id=sessions.id)"
    with open_persistence_reader(home) as db:
        rows = session_db_read_all(
            db, "SELECT id FROM sessions WHERE CASE WHEN json_valid(model_config) THEN ?1 IN "
                "(source, json_extract(model_config,'$.source')) "
                f"AND json_extract(model_config,'$.{SETTLED_MARK}') IS NULL ELSE source=?1 END "
                # MUTATION: list the empty ones too and test_a_new_agents_chat_is_no_old_one reddens.
                f"AND COALESCE(end_reason,'')<>?2 AND {written if session_id is None else 'id=?3'} "
                "ORDER BY started_at DESC, id",
            [PERSONA_CHAT_SESSION_SOURCE, END_REASON_ADOPTED, *([] if session_id is None else [session_id])])
        return [item for (item,) in rows if (chat := chat_in(db, item)) is not None and chat.is_root]


def _holds(home: Path, session_id: str) -> bool:
    from persistence_assembly import open_persistence_reader

    if not (home / "state.db").is_file():
        return False
    with open_persistence_reader(home) as db:
        return chat_in(db, session_id) is not None


def _held_for(head: Path, home: Path, session_id: str) -> str | None:
    """The agent, of the profile at *home*, whose chat the store at *head* holds as *session_id*."""

    from persistence_assembly import open_persistence_reader

    if not (head / "state.db").is_file():
        return None
    with open_persistence_reader(head) as db:
        chat = chat_in(db, session_id)
    if chat is None or not chat.is_root:
        return None
    # MUTATION: drop the profile compare and test_an_older_chat_moves's other profile takes the chat.
    if (here := _runs_here(home, chat.instance_id)) is None:
        raise ChatNotAdopted("agent_unreadable", session_id)
    return chat.instance_id if here else None


def _old_store_of(home: Path) -> Path:
    """The chat head's home, whose store older chats of the profile at *home* may lie in; *home* itself when the head is
    another Hermes root's, as it can be for a copied home: a move archives the chat where it was, and that chat is not
    this root's. However the head was named, and said once in the log."""

    head = chat_session_db.chat_session_db_path().parent
    # MUTATION: answer ``head`` always and test_no_chat_is_moved_out_of_another_root_even_when_it_is_named archives the original's.
    if _same_home(root_of_home(head), root_of_home(home)):
        return head
    _say_left_alone(head, home)
    return home


@functools.lru_cache(maxsize=None)
def _say_left_alone(head: Path, home: Path) -> None:
    logger.warning("older chats in %s are left where they are: %s is not of the same Hermes root", head, home)


def _same_home(left: Path, right: Path) -> bool:
    return left.resolve() == right.resolve()
