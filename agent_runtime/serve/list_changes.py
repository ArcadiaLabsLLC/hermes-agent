"""``runtime.lists.changed``: which list a subscribed Eternia should read again, and nothing else.

One push for every list Eternia reads by call (rows
RT-PKG-ETERNIA-HEARS-WHEN-THE-WORKSPACES-OR-REALMS-CHANGE-WITHOUT-THE-FRAME,
RT-PKG-ETERNIA-HEARS-WHEN-AN-AGENT-IS-ADDED-RENAMED-PLACED-OR-REMOVED-WITHOUT-THE-FRAME,
RT-PKG-ETERNIA-HEARS-WHEN-A-NEW-CHAT-IS-LISTED-WITHOUT-THE-FRAME). A notice names the list and the ids
that moved, never a row's content; the client re-reads that list:

=============  ==============================================  =======================================
kind           params beside ``kind``                          sent when / re-read
=============  ==============================================  =======================================
workspaces     ``workspace_id``, ``realm_id?``, ``change``     a workspace store event (created,
                                                               saved, renamed, archived, deleted,
                                                               activated); ``runtime.workspace.list``
realms         ``realm_id``, ``change``                        a realm store event (created, saved,
                                                               archived, activated, default set,
                                                               rekeyed); ``runtime.realm.list``
agents         ``persona_instance_id``, ``workspace_ids``      an agent row created, renamed, placed
                                                               or moved (both workspaces named), or
                                                               archived; ``runtime.persona.instance.list``
chats          ``persona_instance_id``, ``session_id``         a new chat of the agent's exists;
                                                               ``runtime.persona.chat.list``
=============  ==============================================  =======================================

A ``chats`` notice reaches only the connections whose account may read that chat (its recorded owner rides
the publish's facts, ``serve_workspace_subscriptions.OWNER_FACT``); the other kinds name nothing an account owns.

``change`` is the store event's type (``workspace.created``, ``realm.updated``, ...). The senders are the
stores' own write points, which call DOWN into listener lists (``store_events``,
``persona_instance_changes``); this lane registers into them when it loads, in the process that holds the
subscribers (``runtime.lists.subscribe``). With no subscriber it reads and sends nothing. It is not built
from the frame, so it outlives it (``RT-PKG-HERMES-STOPS-SENDING-THE-WHOLE-FRAME-ONCE-ETERNIA-READS-EVERYTHING-BY-CALL``).
Not sent: a workspace's last activity moving (a turn), a folder slot change, and the identity
reconciler's archive of a legacy-id or orphan row (``persona_instance_identity``: no offered list row moves).
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from typing import Any

from agent_runtime.agents import add_chat_listed_listener, add_listing_listener
from agent_runtime.serve_workspace_subscriptions import LIST_SUBSCRIPTIONS, LIST_WATCH_KEY, OWNER_FACT
from agent_runtime.store import add_store_event_listener

__layer__ = "lanes"

__all__ = ["ListKind", "publish_list_change"]


class ListKind(StrEnum):
    WORKSPACES = "workspaces"
    REALMS = "realms"
    AGENTS = "agents"
    CHATS = "chats"


#: A store event's type prefix -> the list it moves.
_EVENT_KINDS: dict[str, ListKind] = {"workspace.": ListKind.WORKSPACES, "realm.": ListKind.REALMS}


def publish_list_change(kind: ListKind, facts: Mapping[str, Any], *, owned_by: Mapping[str, Any] | None = None) -> int:
    """Tell every subscribed connection that the *kind* list moved; how many were told. ``owned_by``
    (``{OWNER_FACT: <scope or None>}``) names the moved thing's owner, so only its readers hear it."""

    if not LIST_SUBSCRIPTIONS.has_subscribers():
        return 0
    return LIST_SUBSCRIPTIONS.publish(LIST_WATCH_KEY, {"kind": kind.value, **facts}, owned_by)


def _store_event(event_type: str, payload: Mapping[str, Any]) -> None:
    kind = next((kind for prefix, kind in _EVENT_KINDS.items() if event_type.startswith(prefix)), None)
    if kind is None:
        return
    id_key = "workspace_id" if kind is ListKind.WORKSPACES else "realm_id"
    facts: dict[str, Any] = {id_key: payload.get(id_key), "change": event_type}
    if kind is ListKind.WORKSPACES and payload.get("realm_id"):
        facts["realm_id"] = payload["realm_id"]
    publish_list_change(kind, facts)


def _agent_listing(persona_instance_id: str, workspace_ids: tuple[str, ...]) -> None:
    publish_list_change(ListKind.AGENTS, {"persona_instance_id": persona_instance_id,
                                          "workspace_ids": list(workspace_ids)})


def _chat_listed(persona_instance_id: str, session_id: str, client_scope: str | None) -> None:
    publish_list_change(ListKind.CHATS, {"persona_instance_id": persona_instance_id, "session_id": session_id},
                        owned_by={OWNER_FACT: client_scope})


add_store_event_listener(_store_event)
add_listing_listener(_agent_listing)
add_chat_listed_listener(_chat_listed)
