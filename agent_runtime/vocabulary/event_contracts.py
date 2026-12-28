"""Canonical Mission Control event contracts.

The old AgentDecision/object/HUD registry shared this module until the runtime
stopped consuming typed model decisions.  Only the live append-time event
contract remains: historical de-registered rows are still readable because the
catalog gates writes, never reads.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

__layer__ = "policy"


CONTRACT_SCHEMA_VERSION = 1


@dataclass(frozen=True, slots=True)
class EventContract:
    event_type: str
    display_label: str
    summary_fields: tuple[str, ...] = ()
    detail_fields: tuple[str, ...] = ()
    redacted_fields: tuple[str, ...] = ()

    def manifest(self) -> dict[str, Any]:
        return {
            key: value
            for key, value in {
                "event_type": self.event_type,
                "display_label": self.display_label,
                "summary_fields": list(self.summary_fields),
                "detail_fields": list(self.detail_fields),
                "redacted_fields": list(self.redacted_fields),
            }.items()
            if value not in (None, "", [], {}, ())
        }


def event_catalog() -> dict[str, dict[str, Any]]:
    return {
        event_type: contract.manifest()
        for event_type, contract in _EVENT_CONTRACTS.items()
    }


def allowed_event_types() -> frozenset[str]:
    return frozenset(_EVENT_CONTRACTS)


def validate_event_payload(event_type: str, payload: object) -> tuple[str, ...]:
    """Return required summary fields missing from a registered event payload."""

    contract = _EVENT_CONTRACTS.get(str(event_type))
    if contract is None:
        return ()
    body = payload if isinstance(payload, dict) else {}
    return tuple(
        field for field in contract.summary_fields if field not in body
    )


def contract_manifest() -> dict[str, Any]:
    return {
        "schema_version": CONTRACT_SCHEMA_VERSION,
        "events": event_catalog(),
        "contract_hash": contract_hash(),
    }


def contract_hash() -> str:
    payload = {
        "schema_version": CONTRACT_SCHEMA_VERSION,
        "events": {
            key: value.manifest()
            for key, value in _EVENT_CONTRACTS.items()
        },
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


_EVENT_CONTRACTS: dict[str, EventContract] = {
    # S32 de-registered decision_contract.parity behind its emitter: S27
    # (5c16417f6) cut the simplified-contract projection half out of
    # simplified_contract.py, and _record_parity — which only that half called —
    # was the only writer that ever produced the type. It compared the public
    # and execution decision types for the deterministic executor deleted in S5.
    # Unlike run.opened / repo_bundle.delivered there is no operator-summary row
    # or formatter arm to retire with it.
    # NOT the same thing: agent_runtime/vocabulary/projection_accountant.py is the read-model
    # ProjectionAccountant and never emitted this (or any) event type.
    "persona_instance.created": EventContract("persona_instance.created", "Persona instance created", ("persona_instance_id",), ("persona_id",)),
    # What an agent's list row shows moved (added, renamed, re-placed, archived, its model or skills): written by the
    # instance store beside the write, followed by ``serve/socket/list_changes.py``.
    "persona_instance.listing_changed": EventContract("persona_instance.listing_changed", "Agent list row changed", ("persona_instance_id", "workspace_ids"), ()),
    # A replication mint is a THIRD intent class, neither authored create nor
    # diagnostic repair (instance-replication plan §3.5), so it gets its own
    # type rather than reusing ``persona_instance.created`` — which means "this
    # machine authored an agent" to every consumer that reads it, and would make
    # one realm pull look like N creates in the log an operator greps.
    # ``action`` distinguishes the three writes the one door takes (a fresh
    # ``replicated``, an ``adopted`` travelling surface, a phase-two
    # ``steered``); ``source`` is always ``realm_sync``, the ``updated_by``
    # precedent. Emitter: ``persona_instance_sync.replicate.replicate_instance`` /
    # ``apply_replicated_steering``.
    "persona_instance.replicated": EventContract("persona_instance.replicated", "Persona instance replicated from a realm peer", ("persona_instance_id", "source", "realm_id", "action"), ("persona_id", "steered_by")),
    "persona_instance.steered": EventContract("persona_instance.steered", "Persona instance steering edge changed", ("persona_instance_id", "goal_id"), ("persona_id", "steered_by", "added", "removed", "detached")),
    "persona_instance.chat_binding_cleared": EventContract("persona_instance.chat_binding_cleared", "Persona instance unbound from a chat session (operator delete, or a binding whose session SessionDB no longer has)", ("persona_instance_id", "session_id", "reason"), ("persona_id", "cleared_fields", "mode_before", "mode_after")),
    # A saved chat moved to another instance of its agent (``persona_chat_move.move_chat``,
    # RT-A-SAVED-CHAT-CAN-MOVE-TO-ANOTHER-INSTANCE-OF-ITS-AGENT); appended on the TARGET.
    "persona_instance.chat_moved": EventContract("persona_instance.chat_moved", "Saved chat moved to another instance of the same agent", ("persona_instance_id", "session_id", "from_persona_instance_id", "to_persona_instance_id"), ("persona_id", "requested_by")),
    "persona_instance.retired": EventContract("persona_instance.retired", "Placement-backed persona instance retired (end-of-life) to the archive on placement removal", ("persona_instance_id", "reason", "requested_by"), ("persona_id", "mode", "activity", "archive_dir")),
    # The persona-instance reconciler's phase-5 graph reap
    # (persona_instance_graph_prune.prune_owner_less_flow_graphs). A runtime flow
    # graph is keyed on its OWNER instance (``runtime:<owner>``), so reaping a
    # row strands the canvas it owned; the phase archives the doc into
    # ``flow_graphs_stale/<ts>_graph_prune/`` and rides this event. The three
    # summary fields are what every emission carries — ``reason`` is the typed
    # constant from board/flow_graph.py, never free text. No persona rides the Event
    # envelope: by construction the owner no longer resolves to a row.
    "engines.changed": EventContract("engines.changed", "An engine is left out or used again"),
    "flow_graph.changed": EventContract("flow_graph.changed", "Chart committed", ("graph_id", "owner_instance_id", "revision")),
    "steer.returned": EventContract("steer.returned", "Steer returned", ("action_id", "verb", "source_node_id", "target_node_id"), ("result", "stage_id", "persona_instance_id")),
    "persona_instance.chat_opened": EventContract("persona_instance.chat_opened", "Persona instance chat opened", ("persona_instance_id", "session_id"), ("persona_id",)),
    "persona_chat.metadata_updated": EventContract("persona_chat.metadata_updated", "Persona chat session metadata updated", ("persona_instance_id", "root_chat_session_id", "change_kind"), ("client_scope",)),
    # C1h-bis (2026-09-05). The turn's own two publishes, and the reason they are
    # a PAIR of types rather than one type with a ``change_kind``: the
    # ``running_work`` chat_turn row APPEARS on one and DISAPPEARS on the other,
    # so "how many turns began here" and "which of them settled" are different
    # questions about different rows and a log an operator greps should answer
    # them separately. The precedent is one lane over in the SAME projection —
    # ``dispatch.recorded`` / ``dispatch.completed`` — which is exactly why that
    # lane's rows reach a subscriber's screen and, until these landed, the chat
    # lane's did not: the hub publishes when the event log moves, and a turn
    # running a model appends nothing of its own between its write-ahead record
    # and its projection commit. No new FRAME kind rides with them — the
    # running_work delta the existing pipeline already builds IS the frame.
    # Emitter: ``agent_runtime.chats.sessions.owner_events``. ``state`` on the end row is how the turn ended.
    "persona_chat.turn_started": EventContract("persona_chat.turn_started", "Persona chat turn started", ("persona_instance_id", "root_chat_session_id", "client_message_id", "turn_id"), ("active_session_id",)),
    "persona_chat.turn_ended": EventContract("persona_chat.turn_ended", "Persona chat turn left the in-flight set", ("persona_instance_id", "root_chat_session_id", "client_message_id", "turn_id", "state"), ("active_session_id", "refusal_class", "fix_hint", "summary", "provider_refusal", "person_row_id", "reply_row_id")),
    # A question a turn asks on the session owner, and its end (answered, timed out, withdrawn). Emitter:
    # ``agent_runtime.chats.sessions.owner_events``.
    "persona_chat.question_asked": EventContract("persona_chat.question_asked", "Persona chat asked a question", ("persona_instance_id", "root_chat_session_id", "question_id"), ()),
    "persona_chat.question_settled": EventContract("persona_chat.question_settled", "Persona chat question no longer waits", ("persona_instance_id", "root_chat_session_id", "question_id"), ()),
    # RT-EMIT-RUNNING-WORK-CHAT (plan p10-turn-2026-10-19 §2 S2). The terminal
    # lane's pair, the chat-turn pair one lane over: a background process entered
    # / left the ``running_work`` terminal rows. Emitter:
    # ``agent_runtime.running_work.running.process_presence._on_lifecycle``, called by the
    # additive ``ProcessRegistry.add_lifecycle_listener`` seam after the checkpoint
    # write.
    "running_work.process_started": EventContract("running_work.process_started", "Background process started", ("process_session_id", "work_id", "pid", "command", "owner_task_id", "started_at"), ()),
    "running_work.process_ended": EventContract("running_work.process_ended", "Background process left the running set", ("process_session_id", "work_id", "pid", "command", "owner_task_id", "started_at", "exit_code", "completion_reason"), ()),
    # RT-FU-A-PENDING-APPROVAL-ARRIVES-AS-AN-UPDATE: a chat's approval was raised / left the
    # gateway queue. Emitter: ``agent_runtime.running_work.running.approval_presence``. A batch of only
    # these rides the ``running_work`` section frame (``pending_approvals``).
    "running_work.approval_raised": EventContract("running_work.approval_raised", "Chat approval raised", ("root_chat_session_id", "approval_id"), ()),
    "running_work.approval_settled": EventContract("running_work.approval_settled", "Chat approval left the pending set", ("root_chat_session_id", "approval_id", "reason"), ()),
    # The chat delete (chats chat_verbs.chat_delete.delete_chat). It was
    # emitted but never registered, so the append raised inside its own
    # try/except and the delete left no durable record while the per-instance
    # unbind (persona_instance.chat_binding_cleared) did land — a split trail.
    # Summary fields are the two keys the verb always passes; the three list/
    # actor fields are details. The persona rides the Event envelope's
    # persona_id column, not the payload.
    "persona_chat.deleted": EventContract("persona_chat.deleted", "Persona chat session deleted", ("session_id", "deleted_session"), ("requested_by", "persona_instance_id", "client_scope")),
    "persona_instance.profile_updated": EventContract("persona_instance.profile_updated", "Persona instance runtime profile updated", ("persona_instance_id",), ("persona_id", "display_name", "current_chat_goal", "goal_id", "skill_overrides", "provider", "model", "api_mode", "requested_by")),
    "persona_assignment.created": EventContract("persona_assignment.created", "Persona assignment created", ("assignment_id", "persona_instance_id", "kind"), ("state",)),
    "persona_assignment.closed": EventContract("persona_assignment.closed", "Persona assignment closed", ("assignment_id", "state"), ("kind",)),
    # Realm store mutations. Every RealmStore write MUST ride one of
    # these: the stream/read-model pipeline is watermark-gated on the
    # EventLog, so an event-less mutation is invisible to every consumer
    # (launcher snapshot, serve read model) until an unrelated event
    # happens to advance the offset.
    "realm.adopted": EventContract("realm.adopted", "Realm adopted", ("realm_id", "name"), ("server_id",)),
    "realm.created": EventContract("realm.created", "Realm created", ("realm_id", "name"), ("server_id",)),
    "realm.updated": EventContract("realm.updated", "Realm updated", ("realm_id", "change"), ("server_id",)),
    # ``realm_rekey.rekey_realm``: a realm that turned local took its own ids. ``realm_id`` is the NEW id;
    # the maps are old -> new, the same the realm row carries as ``rekeyed_from``.
    "realm.rekeyed": EventContract("realm.rekeyed", "Realm took its own ids", ("realm_id", "realm_id_was", "at"),
                                   ("workspaces", "agents")),
    # RealmStore.archive — the one realm mutation whose event was emitted but
    # never registered, so its append raised and was swallowed by
    # store_events.emit_store_event's best-effort wrapper and the archive stayed invisible
    # to watermark-gated consumers. ``name`` rides in detail_fields because
    # emit_store_event drops None values. Mirrors workspace.archived.
    "realm.archived": EventContract("realm.archived", "Realm archived", ("realm_id",), ("name",)),
    # Activation events carry realm_id/workspace_id when a scope is activated
    # and {"cleared": true} when the active pointer is cleared — so the ids
    # live in detail_fields, not summary_fields (Stage 12 slice D validates
    # summary_fields on append).
    "realm.activated": EventContract("realm.activated", "Active realm changed", (), ("realm_id", "name", "cleared")),
    "workspace.created": EventContract("workspace.created", "Workspace created", ("workspace_id", "name"), ("realm_id",)),
    "workspace.updated": EventContract("workspace.updated", "Workspace updated", ("workspace_id", "change"), ("name", "persona_id")),
    # Last used (a chat's turn ended in it, or its board moved) in another minute than before.
    "agent.terminal_change": EventContract("agent.terminal_change", "An agent ran a harness command that changes something, from its terminal", ("actor", "command"), ()),
    "workspace.used": EventContract("workspace.used", "Workspace last used", ("workspace_id",), ()),
    # A task board of the workspace has news: ``change`` is ``rows``, ``times`` or ``unsent``.
    "work_board.changed": EventContract("work_board.changed", "Task board changed", ("workspace_id", "change"), ()),
    "workspace.archived": EventContract("workspace.archived", "Workspace archived", ("workspace_id",), ("name",)),
    # Hard delete (archive stays the reversible path). ``reason`` is
    # "operator_delete" or "realm_sync_tombstone" — the resurrection-guard
    # ledger application on pull rides the same store chokepoint.
    "workspace.deleted": EventContract("workspace.deleted", "Workspace deleted", ("workspace_id",), ("name", "realm_id", "reason")),
    "workspace.activated": EventContract("workspace.activated", "Active workspace changed", (), ("workspace_id", "name", "cleared")),
    # A workspace's folder slots: declared or checked, and bound or released on this machine (``workspaces.slots``).
    "slots.written": EventContract("slots.written", "Workspace folder slots written", ("workspace_id",), ()),
    "slots.bound": EventContract("slots.bound", "Workspace folder slot bound here", ("workspace_id",), ()),
    "slots.unbound": EventContract("slots.unbound", "Workspace folder slot released here", ("workspace_id",), ()),
    "realm.sync.pulled": EventContract("realm.sync.pulled", "Realm pulled", ("realm_id", "changed"), ("artifacts",)),
    "realm.sync.published": EventContract("realm.sync.published", "Realm published", ("realm_id", "changed"), ("artifacts", "commit")),
    # Lens store transitions (RT-LENS-SNAPSHOT-SECTION-NO-PUSH-ON-STORE-WRITE): a monitor's
    # lifecycle, an Episode opening or changing state, a receipt written or settled. They move the
    # EventLog watermark the stream is gated on, so the snapshot's ``lens`` section refreshes on the
    # write; feed reads (every poll) and an active Episode's last_seen ticks emit NOTHING — they
    # would demote a full core per poll (the 2026-08-21 reconcile storm). Each carries the Lens
    # store revision (``store_revision``, ``lens.store.bump_store_revision``) it was written at.
    "lens.monitor.changed": EventContract("lens.monitor.changed", "Lens monitor changed", ("monitor_id", "change"), ("state", "revision", "store_revision")),
    "lens.episode.changed": EventContract("lens.episode.changed", "Lens episode changed", ("monitor_id", "episode_id", "state"), ("rule_id", "ordinal", "store_revision")),
    "lens.receipt.changed": EventContract("lens.receipt.changed", "Lens receipt changed", ("monitor_id", "episode_id", "outcome"), ("store_revision",)),
    # A workspace's shared-recipe shelf moved under ``runtime.lens.recipe.share`` / ``.withdraw``, or
    # this PC added a recipe (``.add``): the cue to re-read ``runtime.lens.recipe.list``
    # (``agent_runtime.lens.recipe_shelf.announce``; change: shared | withdrawn | added).
    "lens.recipe.changed": EventContract("lens.recipe.changed", "Lens shared recipe changed", ("workspace_id", "recipe_id", "change"), ("store_revision",)),
    # Mission Office events — the OfficeStore chokepoint emits one on EVERY
    # mutation (same standing store rule as boards; realm-synced the same way).
    # See EterniaLauncher docs/archive/mission_control/2026-08-22-pre-consolidation/OFFICE_LAYOUT_REALM_SYNC_PLAN_2026-07-17.md.
    "office.surface.created": EventContract("office.surface.created", "Office surface created", ("workspace_id",), ()),
    "office.surface.updated": EventContract("office.surface.updated", "Office surface updated", ("workspace_id", "change"), ("revision",)),
    "office.actor.upserted": EventContract("office.actor.upserted", "Office actor placement upserted", ("workspace_id", "actor_key"), ("persona_id", "items", "revision")),
    "office.actor.removed": EventContract("office.actor.removed", "Office actor placement archived", ("workspace_id", "actor_key", "reason", "requested_by"), ()),
    "office.actor.restored": EventContract("office.actor.restored", "Office actor placement restored", ("workspace_id", "actor_key"), ()),
    "office.actor.conflict_resolved": EventContract("office.actor.conflict_resolved", "Office actor sync conflict resolved", ("workspace_id", "actor_key", "take"), ("revision",)),
    "persona.updated": EventContract("persona.updated", "Persona updated", ("persona_id",), ("display_name",)),
    # ``runtime.default_model.set`` (``agent_runtime.providers.default_model``): the
    # serve profile's ``model.default``/``model.provider`` moved through the
    # serve op of the same name. Deliberately NOT patch-covered: the runtime
    # default feeds every derived ``effective_model``, so its batch degrades to
    # a full core.
    "runtime.default_model.set": EventContract(
        "runtime.default_model.set",
        "Runtime default model set on the serve profile",
        ("provider", "model", "profile"),
        ("previous_provider", "previous_model", "requested_by"),
    ),
    # The persona ⇄ Hermes-profile rebind chokepoint
    # (``persona_profile_binding.rebind_persona_profile``). ONE event per
    # operation: it moves the persona authority through ``AgentStore.save``;
    # every placement reads its persona's profile, so none is named.
    "persona.profile_rebound": EventContract(
        "persona.profile_rebound",
        "Persona rebound to a different Hermes profile",
        ("persona_id", "from_profile", "to_profile"),
        ("actor",),
    ),
    # Peer-store mutations (S2c, R-IP12). Every write door in
    # ``gateway_peers`` rides one of these, for the standing store reason: the
    # stream/read-model pipeline is watermark-gated on the EventLog, so an
    # event-less peer write is invisible to every consumer until an unrelated
    # event happens to advance the offset — and a CLI ``peers join`` beside a
    # running serve is exactly that write. Emitting from the WRITING process
    # (the ``realm.sync.*`` precedent) is what makes the join visible with no
    # restart.
    #
    # **Ids and counts only.** No secret, no endpoint list, no roster body, no
    # display name — the 4096-byte cap is a hard append-time refusal, and these
    # rows describe a credential store that a person who was not there will
    # read later. What a row holds is in the row; what happened to it is here.
    # ``grant_id`` rides detail on all five (R-IP17: one errand, one token, every
    # party writes it), and ``store_revision`` so an operator correlating an
    # external edit with a mtime has the number in the same place.
    "gateway.peer.recorded": EventContract("gateway.peer.recorded", "Peer install recorded", ("peer_install_id", "source"), ("grant_id", "store_revision")),
    "gateway.peer.revoked": EventContract("gateway.peer.revoked", "Peer install revoked", ("peer_install_id", "announced"), ("grant_id", "store_revision")),
    # ``store`` is "trust" or "cache" and ``change`` names WHICH fact moved, so
    # a reader can tell an announced rename from a fingerprint rotation from an
    # external write without opening either file.
    "gateway.peer.updated": EventContract("gateway.peer.updated", "Peer row updated", ("store", "change"), ("peer_install_id", "grant_id", "store_revision")),
    "gateway.peer.roster": EventContract("gateway.peer.roster", "Peer roster cached", ("peer_install_id", "count"), ("workspace_id", "fetched_at", "grant_id", "store_revision")),
    "gateway.peer.reachability": EventContract("gateway.peer.reachability", "Peer reachability changed", ("peer_install_id", "reachability"), ("unreachable_since", "error", "grant_id", "store_revision")),
}
