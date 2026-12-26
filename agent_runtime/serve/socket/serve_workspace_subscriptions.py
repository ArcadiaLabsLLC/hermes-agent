"""Per-workspace push to this serve's own connected clients: subscribe, then ``changed``.

The shape is ``runtime.gateway.peers.subscribe`` / ``.changed``'s
(:mod:`agent_runtime.serve.socket.serve_peer_directory_subscriptions`): a connection registers its frame sink, a
store change fans one JSON-RPC notification out to every registered sink, a failed sink is
dropped, and the serve's connection teardown releases the connection (``release_all``). What
this adds is the WORKSPACE: a subscription names the workspace it watches, and a change is
written only to connections watching that workspace. The feed itself is the vocabulary's
``WorkspaceSubscriptions`` (``vocabulary.workspace_feeds``); a feature whose own writes are the
change owns its feed and publishes into it, and the serve only subscribes connections to it.

A notification carries ids, counters and states, never message text: it tells a client WHAT
moved so it reads the thing once, instead of asking every few seconds whether anything did.

The feeds:

* :data:`DISCUSSION_SUBSCRIPTIONS` — ``runtime.discussion.changed`` (row
  RT-FU-HERMES-TELLS-A-CONNECTED-ETERNIA-WHEN-A-WORKSPACES-DISCUSSION-CHANGES), published by
  ``discussions.service.DiscussionService``.
* :data:`PERSONA_INSTANCE_SUBSCRIPTIONS` — ``runtime.persona.instance.changed`` (row
  RT-FU-HERMES-SAYS-WHETHER-EACH-AGENT-IS-WORKING-AND-READY-AND-PUSHES-THE-CHANGE).
* :data:`LENS_SUBSCRIPTIONS` — ``runtime.lens.changed`` (row
  RT-PKG-ETERNIA-HEARS-WHEN-THE-LENS-CHANGES-WITHOUT-THE-FRAME), published by :func:`publish_lens_change`, the Lens store's change listener. The Lens is
  one store, so every subscription watches the one key :data:`LENS_WATCH_KEY`.
* ``CHAT_APPROVAL_SUBSCRIPTIONS`` — ``runtime.operator.conversation.approvals.changed``, keyed by chat
  root: lives in running work (``running.approval_presence``, beside ``_publish_change``, its one
  publisher), read here through the ``agent_runtime.running_work`` door.
* :data:`LIST_SUBSCRIPTIONS` — ``runtime.lists.changed`` (rows
  RT-PKG-ETERNIA-HEARS-WHEN-THE-WORKSPACES-OR-REALMS-CHANGE-WITHOUT-THE-FRAME,
  RT-PKG-ETERNIA-HEARS-WHEN-AN-AGENT-IS-ADDED-RENAMED-PLACED-OR-REMOVED-WITHOUT-THE-FRAME,
  RT-PKG-ETERNIA-HEARS-WHEN-A-NEW-CHAT-IS-LISTED-WITHOUT-THE-FRAME), published by
  ``serve.list_changes``. One feed for every list, under :data:`LIST_WATCH_KEY`.
* :data:`OFFICE_SUBSCRIPTIONS` — ``runtime.office.patch`` ``{workspace_id}`` (row
  RT-PKG-HERMES-STOPS-SENDING-THE-WHOLE-FRAME-ONCE-ETERNIA-READS-EVERYTHING-BY-CALL), published by
  :func:`publish_office_change`, the office's change listener (``office.changes``): a subscribed Eternia re-reads
  ``runtime.office.get`` for that workspace. :data:`OFFICES_TO_COME` holds the watches whose subscribe was answered
  "unknown workspace" because the workspace was not there yet, so its first agent is heard; at most
  :data:`MOST_OFFICES_TO_COME` a connection.

An account's office, agents, lists or discussions watch asks its right again at each push (``asked_pushes``).

WHO hears a notice (row RT-PKG-A-SUBSCRIBED-CONNECTION-HEARS-ONLY-OF-WHAT-ITS-ACCOUNT-MAY-READ): a notice that
names an account-owned thing (a chat, a Lens monitor) carries its recorded owner in the publish's ``facts``
under :data:`OWNER_FACT`, and a lists watch (:func:`account_accepts`) hears it only when the
one owner rule (``conversation_owner.owner_admits``) would let its account read that thing: an unscoped
operator hears everything, a scoped connection its own account's and the untagged ones. An owner the
publisher could not read (any value that is not an account scope) reaches only unscoped connections. A
notice with no owner fact names nothing account-owned and reaches every subscriber.
"""

from __future__ import annotations

import json
from typing import Any, Callable

from agent_runtime.chats import ConversationOwnerError, owner_admits
from agent_runtime.running_work import CHAT_APPROVAL_SUBSCRIPTIONS
from agent_runtime.serve.socket.asked_pushes import AskedFeed
from agent_runtime.vocabulary import WorkspaceSubscriptions

__layer__ = "lanes"

__all__ = [
    "DISCUSSION_CHANGED_METHOD",
    "DISCUSSION_SUBSCRIPTIONS",
    "LENS_CHANGED_METHOD",
    "LENS_SUBSCRIPTIONS",
    "LENS_WATCH_KEY",
    "LISTS_CHANGED_METHOD",
    "LIST_SUBSCRIPTIONS",
    "LIST_WATCH_KEY",
    "MOST_OFFICES_TO_COME",
    "OFFICES_TO_COME",
    "OFFICE_PATCH_METHOD",
    "DISCUSSION_PUSHES",
    "LIST_PUSHES",
    "OFFICE_PUSHES",
    "account_accepts",
    "OFFICE_SUBSCRIPTIONS",
    "OWNER_FACT",
    "PERSONA_INSTANCE_CHANGED_METHOD",
    "PERSONA_INSTANCE_SUBSCRIPTIONS",
    "publish_lens_change",
    "publish_office_change",
    "release_all",
]

DISCUSSION_CHANGED_METHOD = "runtime.discussion.changed"
PERSONA_INSTANCE_CHANGED_METHOD = "runtime.persona.instance.changed"
LENS_CHANGED_METHOD = "runtime.lens.changed"
LENS_WATCH_KEY = "lens"
LISTS_CHANGED_METHOD = "runtime.lists.changed"
LIST_WATCH_KEY = "lists"
OFFICE_PATCH_METHOD = "runtime.office.patch"
#: The publish ``facts`` key naming the recorded owner of the account-owned thing a notice names.
OWNER_FACT = "client_scope"

DISCUSSION_SUBSCRIPTIONS = WorkspaceSubscriptions(DISCUSSION_CHANGED_METHOD)
PERSONA_INSTANCE_SUBSCRIPTIONS = WorkspaceSubscriptions(PERSONA_INSTANCE_CHANGED_METHOD)
LENS_SUBSCRIPTIONS = WorkspaceSubscriptions(LENS_CHANGED_METHOD)
LIST_SUBSCRIPTIONS = WorkspaceSubscriptions(LISTS_CHANGED_METHOD)
OFFICE_SUBSCRIPTIONS = WorkspaceSubscriptions(OFFICE_PATCH_METHOD)
OFFICES_TO_COME = WorkspaceSubscriptions(OFFICE_PATCH_METHOD)
#: Anyone may name a workspace that never comes to be: how many such watches one connection keeps.
MOST_OFFICES_TO_COME = 32
OFFICE_PUSHES = AskedFeed((OFFICE_SUBSCRIPTIONS, OFFICES_TO_COME), subject=lambda params: params["workspace_id"])
#: Every id and the change: a chat's "deleted" is no older word for its "turn_ended".
LIST_PUSHES = AskedFeed((LIST_SUBSCRIPTIONS,), subject=lambda params: json.dumps(
    {key: value for key, value in params.items() if key != "revision"}, sort_keys=True, default=str))
#: A run's change, or that a table or preset of the workspace moved.
DISCUSSION_PUSHES = AskedFeed((DISCUSSION_SUBSCRIPTIONS,), subject=lambda params: params["workspace_id"] + "/" + str(
    params.get("run_id") or ""))
_ALL = (DISCUSSION_SUBSCRIPTIONS, PERSONA_INSTANCE_SUBSCRIPTIONS, CHAT_APPROVAL_SUBSCRIPTIONS, LENS_SUBSCRIPTIONS,
        LIST_SUBSCRIPTIONS, OFFICE_SUBSCRIPTIONS, OFFICES_TO_COME)


def release_all(key: Any) -> None:
    """A connection left: drop it from every per-workspace feed."""

    for subscriptions in _ALL:
        subscriptions.release(key)


def publish_lens_change(kind: str, store_revision: int, monitor_id: str | None, owner: str | None) -> int:
    """Push one Lens change (``runtime.lens.changed`` ``{store_revision, kind, monitor_id}``, no Lens data) to the
    Lens subscribers whose account may read the monitor it names (``owner``, its original creator). Only shared shelf changes
    reach all subscribers. The Lens's change listener: the serve
    registers it on the Lens store's listener list (``runtime.lens.subscribe``), so the Lens imports nothing above
    it."""

    if not LENS_SUBSCRIPTIONS.has_subscribers():
        return 0
    # MUTATION: return 0 here and test_a_lens_write_pushes_one_notice_to_a_subscriber reddens.
    params = {"store_revision": store_revision, "kind": kind, "monitor_id": monitor_id}
    # Only an explicit shelf change is shared. Private adoption carries a monitor id.
    owned = {"shared_recipe": True} if kind == "recipe" and not monitor_id else {OWNER_FACT: owner}
    # Missing facts fail closed even on an authenticated connection.
    return LENS_SUBSCRIPTIONS.publish(LENS_WATCH_KEY, params, owned)


def publish_office_change(workspace_id: str) -> int:
    """Push ``runtime.office.patch`` ``{workspace_id}`` (no office data) to the connections watching that workspace;
    with nobody watching it nothing is built. The office's change listener: the serve registers it on the office's
    listener list (``runtime.office.subscribe``), so the office imports nothing above it."""

    return OFFICE_PUSHES.publish(workspace_id, {"workspace_id": workspace_id})


def account_accepts(client_scope: str | None) -> Callable[[Any], bool] | None:
    """Which notices a connection acting as ``client_scope`` may hear by their recorded owner (None: all)."""

    if client_scope is None:
        return None

    def accepts(facts: Any) -> bool:
        if OWNER_FACT not in facts:
            return True
        try:
            # MUTATION: return True here and test_a_device_hears_no_notice_of_another_accounts_chat_or_monitor
            # reddens (account B's device hears account A's chat and monitor ids).
            return owner_admits(facts[OWNER_FACT], client_scope)
        except ConversationOwnerError:
            return False

    return accepts
