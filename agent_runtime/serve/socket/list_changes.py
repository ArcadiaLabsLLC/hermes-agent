"""``runtime.lists.changed``: which list a subscribed Eternia should read again, and nothing else.

One push for every list Eternia reads by call (rows
RT-PKG-ETERNIA-HEARS-WHEN-THE-WORKSPACES-OR-REALMS-CHANGE-WITHOUT-THE-FRAME,
RT-PKG-ETERNIA-HEARS-WHEN-AN-AGENT-IS-ADDED-RENAMED-PLACED-OR-REMOVED-WITHOUT-THE-FRAME,
RT-PKG-ETERNIA-HEARS-WHEN-A-NEW-CHAT-IS-LISTED-WITHOUT-THE-FRAME). A notice names the list and the ids
that moved, never a row's content; the client re-reads that list:

=============  ==============================================  =======================================
kind           params beside ``kind``                          sent when / re-read
=============  ==============================================  =======================================
flow charts    graph_id, owner_instance_id, revision           flow_graph.changed, gated at delivery
workspaces     ``workspace_id``, ``realm_id?``, ``change``     a workspace store event (created,
                                                               saved, renamed, archived, deleted,
                                                               activated, used in another minute)
                                                               or a ``slots.`` event (a folder slot
                                                               declared, checked, bound, released);
                                                               ``runtime.workspace.list``
realms         ``realm_id``, ``change``                        a realm store event (created, saved,
                                                               archived, activated, default set,
                                                               rekeyed); ``runtime.realm.list``
agents         ``persona_instance_id``, ``workspace_ids``,     an agent row created, renamed, placed
               ``change?``                                     or moved (both workspaces named), or
                                                               archived; ``runtime.persona.instance.list``.
                                                               ``change`` is ``retired`` for the last and
                                                               absent otherwise: who did it is
                                                               ``runtime.persona.instance.removals``
agents         ``persona_id``                                  an agent profile added, renamed or edited;
                                                               ``runtime.persona.list``
chats          ``persona_instance_id``, ``session_id``,        a new chat of the agent's exists
               ``change``                                      (``created``), or a listed chat was
                                                               ``deleted``, ``archived``,
                                                               ``unarchived``, ``renamed`` or
                                                               ``titled`` (its automatic title), or its
                                                               standing rule was set or cleared
                                                               (``standing_rule_changed``), its scene or
                                                               setup was (``scene_changed``,
                                                               ``setup_changed``), or its
                                                               level was changed, a reply spending
                                                               one included (``permission_changed``), or
                                                               it got or lost its Chrome (``tools_changed``); or
                                                               a turn of it started or ended
                                                               (``turn_started``, ``turn_ended``),
                                                               or its question was ``asked`` or
                                                               ``answered`` (answered or dismissed);
                                                               ``runtime.operator.conversation.list``
calls          (none)                                          a paired computer's call opened, was
                                                               forgotten, or a dialer's state or last
                                                               failure moved, or a phone offered or took back
                                                               its agents; ``runtime.gateway.call.calls``,
                                                               ``runtime.gateway.reverse.lanes``
                                                               (this computer's operator only)
build          (none)                                          the checkout's ``HEAD`` or the ref it
                                                               names moved (an update, an edition
                                                               switch, a hand ``git pull``);
                                                               ``runtime.build.status``
engines        (none)                                          a process of this computer left an engine
                                                               out at its first use, for another reason,
                                                               or uses it after all; or another process
                                                               of the chats has its own and can be asked;
                                                               ``runtime.engines.in_use``
boards         ``workspace_id``, ``change``                    a task board's sync brought ``rows``, its
                                                               commit ``times`` are known, or what of it is
                                                               ``unsent`` moved; ``runtime.work.list``
schedules      (none)                                          a scheduled job ran, was stopped or ended by
                                                               itself; ``runtime.schedule.list``
=============  ==============================================  =======================================

A call's change is published here by the peer calls themselves (``peer_calls.pair_call.changes``), and a
build's by the follower's own watch on the checkout (``build_identity.BuildWatch``), made when the
follower starts and read on its poll, so it lives exactly as long as someone subscribes (rows RT-PKG-ETERNIA-HEARS-WHEN-A-PAIRED-COMPUTERS-CALL-OPENS-OR-DROPS,
RT-PKG-ETERNIA-HEARS-WHEN-THE-INSTALLED-HERMES-BUILD-CHANGES, RT-PKG-EVERY-BUILD-WATCHER-HEARS-THE-INSTALLED-BUILD-MOVE).

A workspace, realm, agent or chat can be changed by ANOTHER process (the command line), so each of those moves is
read off the event log, where every write announces it (the ``workspace.``, ``slots.``, ``realm.`` and
``persona.updated`` store events, ``persona_instance.listing_changed``, ``persona_chat.deleted``,
``persona_chat.metadata_updated``), and from there only: one sender, so one notice per write whoever wrote it.
:func:`follow_list_moves` tails the log from the first subscription until the last one leaves, every
time the log has another line (``store.rings``), and every
:data:`FOLLOW_LOOK_SECONDS` for a line nobody told of
(rows RT-PKG-THE-CHATS-LIST-PUSH-ALSO-FIRES-WHEN-A-CHAT-IS-DELETED-RENAMED-OR-ARCHIVED,
RT-PKG-AN-AGENT-RETIRED-FROM-THE-COMMAND-LINE-IS-PUSHED-TO-AN-OPEN-ETERNIA).

A turn runs on the session owner: that logs its start, end, questions and approvals, and the
same follower tells them on (``owner_activity``), also while only an agent or approvals watcher listens.

An office is another process's to write too (a command line), and the office
tells its watchers only inside the process that wrote: the follower tells them of the ``office.`` events this serve did
not write. Who may watch a workspace's office is asked at ``runtime.office.subscribe``.

A turn of the serve's own engine starts, ends, asks and is answered in this process: the
continuity registry and the clarify-ticket store tell ``chats.add_chat_activity_listener``'s listeners, and
:func:`_chat_activity` publishes the notice for a listed chat whose owner reads.

A ``chats`` notice reaches only the connections whose account may read that chat (its recorded owner rides
the publish's facts, ``serve_workspace_subscriptions.OWNER_FACT``).

``change`` is the store event's type (``workspace.created``, ``realm.updated``, ...). The store bus of the serve that
holds the subscribers wakes the follower (:func:`hear_store_writes`, from ``runtime.lists.subscribe``: the bus belongs
to that serve's scope). With no subscriber it reads and sends nothing. It is not built
from the frame, so it outlives it (``RT-PKG-HERMES-STOPS-SENDING-THE-WHOLE-FRAME-ONCE-ETERNIA-READS-EVERYTHING-BY-CALL``).
Not sent: the identity reconciler's archive of a legacy-id or orphan row (``persona_instance_identity``: no offered list row moves).
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Mapping
from enum import StrEnum
from typing import Any

from agent_runtime.chats import add_chat_activity_listener
from agent_runtime.providers import ENGINES_CHANGED, tell_engine_changes
from agent_runtime.running_work import CHAT_APPROVAL_SUBSCRIPTIONS
from agent_runtime.serve.socket.owner_activity import hear_turns
from agent_runtime.serve.socket.serve_workspace_subscriptions import (
    LIST_PUSHES, LIST_SUBSCRIPTIONS, LIST_WATCH_KEY, OWNER_FACT, PERSONA_INSTANCE_SUBSCRIPTIONS, publish_office_change)
from agent_runtime.store import RING_LOG, add_store_event_listener, wake_on
from agent_runtime.vocabulary import start_serve_thread

__layer__ = "lanes"

__all__ = ["FOLLOW_LOOK_SECONDS", "ListKind", "follow_list_moves", "hear_store_writes", "publish_list_change"]

logger = logging.getLogger(__name__)

#: How long the follower waits for a ring while anyone subscribes: a command line tells nobody, and its line comes
#: this late.
FOLLOW_LOOK_SECONDS = 5.0


class ListKind(StrEnum):
    WORKSPACES = "workspaces"
    REALMS = "realms"
    AGENTS = "agents"
    CHATS = "chats"
    FLOW = "flow_graph.changed"
    CALLS = "calls"
    BUILD = "build"
    ENGINES = "engines"
    BOARDS = "boards"
    SCHEDULES = "schedules"


#: A store event's type prefix -> the list it moves.
_EVENT_KINDS: dict[str, ListKind] = {"workspace.": ListKind.WORKSPACES, "slots.": ListKind.WORKSPACES,
                                     "realm.": ListKind.REALMS}


def publish_list_change(kind: ListKind, facts: Mapping[str, Any], *, owned_by: Mapping[str, Any] | None = None) -> int:
    """Tell every subscribed connection that the *kind* list moved; how many were told. ``owned_by``
    (``{OWNER_FACT: <scope or None>}``) names the moved thing's owner, so only its readers hear it."""

    if not LIST_SUBSCRIPTIONS.has_subscribers():
        return 0
    return LIST_PUSHES.publish(LIST_WATCH_KEY, {"kind": kind.value, **facts}, owned_by)


def _list_move(event: Any) -> tuple[ListKind, dict[str, Any]] | None:
    """The list a workspace, realm or agent event moves and what the notice says of it, else ``None``. A realm's
    sync counts are no list row: what a pull changed announces itself, one event per write."""

    if event is None:
        return None
    if event.type == "persona_instance.listing_changed":
        return ListKind.AGENTS, {key: event.payload[key] for key in ("persona_instance_id", "workspace_ids", "change")
                                  if key in event.payload}
    if event.type == ENGINES_CHANGED:
        return ListKind.ENGINES, {}
    if event.type == "work_board.changed":
        return ListKind.BOARDS, dict(event.payload)
    if event.type == "persona.updated":
        return ListKind.AGENTS, {"persona_id": event.payload["persona_id"]}
    kind = next((kind for prefix, kind in _EVENT_KINDS.items() if event.type.startswith(prefix)), None)
    if kind is None or event.type.startswith("realm.sync."):
        return None
    id_key = "workspace_id" if kind is ListKind.WORKSPACES else "realm_id"
    facts: dict[str, Any] = {id_key: event.payload.get(id_key), "change": event.type}
    if kind is ListKind.WORKSPACES and event.payload.get("realm_id"):
        facts["realm_id"] = event.payload["realm_id"]
    return kind, facts


#: Set when this serve's own store wrote: the follower reads the log at once, not at its next poll.
_written = threading.Event()


#: The office events this serve wrote, whose watchers the office itself told; the follower takes each off as it reads it.
_own_office: set[tuple[str, ...]] = set()


def _office_event(event_type: str, payload: Mapping[str, Any]) -> tuple[str, ...]:
    return event_type, *(str(payload.get(key)) for key in ("workspace_id", "actor_key", "revision"))


def _store_wrote(event_type: str, payload: Mapping[str, Any]) -> None:
    # MUTATION: drop this and test_an_office_write_of_the_serve_itself_is_told_once hears it twice.
    if event_type.startswith("office.") and _follower is not None:
        _own_office.add(_office_event(event_type, payload))


def _tell_office_watchers(event: Any) -> None:
    """Tell a workspace's map watchers of an office event another process wrote."""

    if event is None or not event.type.startswith("office."):
        return
    if (wrote := _office_event(event.type, event.payload)) in _own_office:
        _own_office.discard(wrote)
    elif isinstance(workspace_id := event.payload.get("workspace_id"), str):
        # An odd line of the log may name no workspace: skipped alone, not the notices behind it.
        publish_office_change(workspace_id)


def hear_store_writes() -> None:
    """Know this serve's own office writes (its store bus, ``store.add_store_event_listener``). Kept
    once per serve; called where a connection subscribes, inside the serve's scope."""

    add_store_event_listener(_store_wrote)


def publish_chat_change(persona_instance_id: str | None, session_id: str, change: str,
                        client_scope: str | None) -> int:
    """One ``chats`` notice, heard only by the connections whose account may read the chat."""

    return publish_list_change(ListKind.CHATS, {"persona_instance_id": persona_instance_id,
                                                "session_id": session_id, "change": change},
                               owned_by={OWNER_FACT: client_scope})


def _chat_move(event: Any) -> tuple[str | None, str, str, str | None] | None:
    """``(persona_instance_id, session_id, change, owner)`` for an event that moves a listed chat, else ``None``."""

    from agent_runtime.chat_binding import CHAT_LIST_MOVES

    payload = event.payload if isinstance(getattr(event, "payload", None), dict) else {}
    if event.type == "persona_chat.deleted" and payload.get("deleted_session"):
        session_id, change = payload.get("session_id"), "deleted"
    elif event.type == "persona_chat.metadata_updated" and payload.get("change_kind") in CHAT_LIST_MOVES:
        session_id, change = payload.get("root_chat_session_id"), CHAT_LIST_MOVES[payload["change_kind"]]
    else:
        return None
    if not isinstance(session_id, str) or not session_id:
        return None
    return payload.get("persona_instance_id"), session_id, change, payload.get("client_scope")


#: Whose subscribers keep the follower alive: the lists, and the feeds the session owner's turns and approvals move.
_FOLLOWED_FOR = (LIST_SUBSCRIPTIONS, PERSONA_INSTANCE_SUBSCRIPTIONS, CHAT_APPROVAL_SUBSCRIPTIONS)

_FOLLOW_LOCK = threading.Lock()
_follower: threading.Thread | None = None
#: ``root -> (agent, account)`` of the chats whose turns the follower told, its thread's alone: finding a chat of the
#: session owner opens store after store (0.1-0.4 s among 15 agents). A move of the chat forgets it.
_holders: dict[str, tuple[str, str | None]] = {}


def follow_list_moves() -> None:
    """Start tailing the event log for list and chart moves, from its end, and watching the installed build,
    unless a follower already runs.
    Called after a connection subscribes; the follower stops once no connection subscribes."""

    global _follower
    from agent_runtime.store import event_rotation

    tell_engine_changes()
    # MUTATION: drop this and test_chat_list_moves_push hears no turn start.
    add_chat_activity_listener(_chat_activity)
    with _FOLLOW_LOCK:
        if _follower is not None:
            return
        _follower = start_serve_thread(_follow, args=(event_rotation.log_end_offset(),), name="lists-moves")


def _follow(offset: int) -> None:
    global _follower
    from agent_runtime.build_identity import BuildWatch
    from agent_runtime.chat_binding import CHAT_MOVED_EVENT
    from agent_runtime.store import EventLog, event_rotation

    wake_on(RING_LOG, _written)
    _holders.clear()
    _own_office.clear()
    build = BuildWatch.of_running_build()
    while True:
        _written.clear()
        # MUTATION: drop this publish and test_the_list_push_tells_a_moved_build_once reddens.
        if build is not None and build.moved():
            publish_list_change(ListKind.BUILD, {})
        try:
            for offset, event in EventLog().iter_from_offset(offset):
                if event is not None and event.type == ListKind.FLOW:
                    publish_list_change(ListKind.FLOW, event.payload)
                # MUTATION: drop this and test_a_chat_another_process_made's map hears nothing of the new agent.
                _tell_office_watchers(event)
                if (moved := _list_move(event)) is not None:
                    publish_list_change(*moved)
                if (move := _chat_move(event)) is not None:
                    publish_chat_change(*move)
                    _holders.pop(move[1], None)
                elif event is not None and event.type == CHAT_MOVED_EVENT:
                    # MUTATION: keep it and test_a_chat_changed_on_the_session_owner's moved chat names the agent it left.
                    _holders.pop(event.payload["session_id"], None)
                hear_turns(event)
        except Exception:  # health: allow BLE001 -- a bad line or a moved log must not end the push
            # An unreadable line would stop every later read at it: skip to the log's end (a notice is a
            # hint to re-read, and the client's next read of the list is still whole).
            logger.warning("list move follower read failed at offset %s", offset, exc_info=True)
            offset = event_rotation.log_end_offset()
        with _FOLLOW_LOCK:
            if not any(feed.has_subscribers() for feed in _FOLLOWED_FOR):
                _follower = None
                return
        # MUTATION: wait for FOLLOW_LOOK_SECONDS alone and test_lists_changed_push waits for its notices.
        if _written.wait(FOLLOW_LOOK_SECONDS):
            time.sleep(0.05)  # a store names its own office write just after its line; and lines come in bursts


def _chat_activity(session_id: str, change: Any, _persona_instance_id: str | None) -> None:
    """A turn started or ended, or a question was asked or answered, in a chat: one ``chats`` notice to the
    chat's readers, when it is a listed chat whose owner reads (an owner-less notice would reach every account)."""

    from agent_runtime.chat_binding import listed_chat_owner

    if not session_id or not LIST_SUBSCRIPTIONS.has_subscribers():
        return
    here = threading.current_thread() is _follower
    if (chat := (_holders.get(session_id) if here else None) or listed_chat_owner(session_id)) is None:
        return
    if here:
        _holders[session_id] = chat
    publish_chat_change(chat[0], session_id, str(change), chat[1])  # the chat's recorded holder, as the list names it
