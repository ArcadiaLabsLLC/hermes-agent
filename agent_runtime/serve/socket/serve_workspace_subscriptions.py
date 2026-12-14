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
* ``DISPATCH_DELIVERY_SUBSCRIPTIONS`` — ``runtime.operator.channel.deliveries.changed`` (row
  RT-PKG-ETERNIA-HEARS-WHEN-AN-OPERATOR-CHANNELS-DELIVERIES-CHANGE-WITHOUT-THE-FRAME): lives in running
  work (``dispatch_delivery.forge``, beside ``announce_delivery``, its one publisher), read here through
  the ``agent_runtime.running_work`` door. Every agent's channel is watched at once, under
  ``DISPATCH_DELIVERY_WATCH_KEY``.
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
  ``runtime.office.get`` for that workspace.

WHO hears a notice (row RT-PKG-A-SUBSCRIBED-CONNECTION-HEARS-ONLY-OF-WHAT-ITS-ACCOUNT-MAY-READ): a notice that
names an account-owned thing (a chat, a Lens monitor) carries its recorded owner in the publish's ``facts``
under :data:`OWNER_FACT`, and a connection subscribed through :func:`watch_as_account` hears it only when the
one owner rule (``conversation_owner.owner_admits``) would let its account read that thing: an unscoped
operator hears everything, a scoped connection its own account's and the untagged ones. An owner the
publisher could not read (any value that is not an account scope) reaches only unscoped connections. A
notice with no owner fact names nothing account-owned and reaches every subscriber.
"""

from __future__ import annotations

from typing import Any, Callable

from agent_runtime.chats import ConversationOwnerError, owner_admits
from agent_runtime.running_work import CHAT_APPROVAL_SUBSCRIPTIONS, DISPATCH_DELIVERY_SUBSCRIPTIONS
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
    "OFFICE_PATCH_METHOD",
    "OFFICE_SUBSCRIPTIONS",
    "OWNER_FACT",
    "publish_lens_change",
    "publish_office_change",
    "PERSONA_INSTANCE_CHANGED_METHOD",
    "PERSONA_INSTANCE_SUBSCRIPTIONS",
    "release_all",
    "watch_as_account",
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
_ALL = (DISCUSSION_SUBSCRIPTIONS, PERSONA_INSTANCE_SUBSCRIPTIONS, CHAT_APPROVAL_SUBSCRIPTIONS, LENS_SUBSCRIPTIONS,
        DISPATCH_DELIVERY_SUBSCRIPTIONS, LIST_SUBSCRIPTIONS, OFFICE_SUBSCRIPTIONS)


def release_all(key: Any) -> None:
    """A connection left: drop it from every per-workspace feed."""

    for subscriptions in _ALL:
        subscriptions.release(key)


def publish_lens_change(kind: str, store_revision: int, monitor_id: str | None, owner: str | None) -> int:
    """Push one Lens change (``runtime.lens.changed`` ``{store_revision, kind, monitor_id}``, no Lens data) to the
    Lens subscribers whose account may read the monitor it names (``owner``, its sealing account); a change naming
    no monitor reaches every subscriber; with no subscriber nothing is built. The Lens's change listener: the serve
    registers it on the Lens store's listener list (``runtime.lens.subscribe``), so the Lens imports nothing above
    it."""

    if not LENS_SUBSCRIPTIONS.has_subscribers():
        return 0
    # MUTATION: return 0 here and test_a_lens_write_pushes_one_notice_to_a_subscriber reddens.
    params = {"store_revision": store_revision, "kind": kind, "monitor_id": monitor_id}
    owned = {OWNER_FACT: owner} if monitor_id else None
    # MUTATION: publish with no facts here and test_a_device_hears_no_notice_of_another_accounts_chat_or_monitor
    # reddens (account B's device hears account A's monitor).
    return LENS_SUBSCRIPTIONS.publish(LENS_WATCH_KEY, params, owned)


def publish_office_change(workspace_id: str) -> int:
    """Push ``runtime.office.patch`` ``{workspace_id}`` (no office data) to the connections watching that workspace;
    with nobody watching it nothing is built. The office's change listener: the serve registers it on the office's
    listener list (``runtime.office.subscribe``), so the office imports nothing above it."""

    if not OFFICE_SUBSCRIPTIONS.watching(workspace_id):
        return 0
    return OFFICE_SUBSCRIPTIONS.publish(workspace_id, {"workspace_id": workspace_id})


def watch_as_account(subscriptions: WorkspaceSubscriptions, key: Any, emit: Callable[[dict], None] | None,
                     watch_key: str, client_scope: str | None) -> bool:
    """Subscribe a connection acting as ``client_scope`` (the caller's checked account,
    ``serve_rpc.channel.caller_client_scope``); ``False`` when it has no push channel."""

    return subscriptions.register(key, emit, watch_key, _account_accepts(client_scope))


def _account_accepts(client_scope: str | None) -> Callable[[Any], bool] | None:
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
