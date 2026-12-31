"""``runtime.agent.create`` / ``place`` / ``retire`` / ``duplicate`` / ``delete`` — the agent lifecycle verbs.

``create`` makes a NEW agent (its own persona and profile) and seats it, or,
with no ``workspace_id``, makes it unseated;
``place`` seats an EXISTING agent once more (one instance, no new persona or
profile — owner 2026-11-19). Both are the one ``agent_create`` sequence.
"""

from __future__ import annotations

import functools
from dataclasses import replace
from typing import Any

from agent_runtime.vocabulary import TIER_CONSOLE

from agent_runtime.serve_methods import RpcContext, err, ok
from agent_runtime.rpc_methods.identity import edit_reply
from agent_runtime.serve_methods import method
from agent_runtime.rpc_methods.account_fence import changes, workspace_reader

__layer__ = "lanes"

__all__ = [
    "_runtime_agent_create",
    "_runtime_agent_delete",
    "_runtime_agent_duplicate",
    "_runtime_agent_place",
    "_runtime_agent_retire",
]


@method("runtime.agent.directory", tier=TIER_CONSOLE)
def _runtime_agent_directory(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Every instance here that the asking account may read: ``{install_id, instance_conversations, agents: [row]}``.

    A row names the instance (``instance_id``, ``persona_id``, ``display_name``, ``workspace_id``), its
    profile and availability, its use facts (``last_used_at``, ``in_running_group_chat``), ``for_bot`` and its mission
    (``state``, ``goal_id``, ``current_chat_goal``, the frame summary row's own values)."""
    from agent_runtime.agent_views import prepare_instance_catalog
    from agent_runtime.agent_actions import enrich_agent_read
    from agent_runtime.agent_lifecycle import put_away_agents_of_deleted_profiles
    from agent_runtime.serve_methods import ERR_INVALID_PARAMS, defer_read

    if set(params) - {"client_scope"}:
        return err(rid, ERR_INVALID_PARAMS, "Invalid directory parameters.")
    scope, reads = params.get("client_scope"), workspace_reader(context)

    def answer() -> dict:
        def as_read(instances: list) -> list:
            # MUTATION: keep every agent and test_lists_answer_only_the_readers_rows' stranger is told of the team's.
            seen = instances if reads is None else [item for item in instances if reads(item.workspace_id)]
            return _as_read_by(seen, scope)

        put_away_agents_of_deleted_profiles()
        catalog = prepare_instance_catalog(seated=_running_group_chat_seats, as_read=as_read)
        return ok(rid, enrich_agent_read(catalog, authority=getattr(context, "authority", None), client_scope=scope))

    # A paired account's membership may be asked of the backend, so off the reader lane.
    return answer() if reads is None else defer_read(rid, "runtime.agent.directory", context, answer)


def _as_read_by(instances: list, client_scope: str | None) -> list:
    """The roster as *client_scope* reads it: an agent whose bound chat the owner rule does not open to that
    account keeps no chat and none of that chat's goal, as if it had none."""

    if client_scope is None:
        return instances
    from dataclasses import replace

    from agent_runtime.chats import readable_chat_ids

    readable = readable_chat_ids((item.default_chat_session_id for item in instances), client_scope=client_scope)
    # MUTATION: return *instances* unchanged and test_a_device_reaches_only_its_accounts_chats reads another account's goal.
    return [item if not item.default_chat_session_id or item.default_chat_session_id in readable
            else replace(item, default_chat_session_id=None, current_chat_goal=None, goal_id=None)
            for item in instances]


def _running_group_chat_seats(install_id: str) -> frozenset[str] | None:
    """Instances seated in a running discussion room (read from the head home's store); ``None`` with no store."""
    from agent_runtime.chat_start import running_group_chat_seats

    return running_group_chat_seats(install_id)


@method("runtime.agent.edit.preview", tier=TIER_CONSOLE)
@changes("subject.id", "copy.workspace_id")
def _runtime_agent_edit_preview(rid, params, context=None):
    return edit_reply(rid, params, context, "runtime.agent.edit.preview")


@method("runtime.agent.duplicate", tier=TIER_CONSOLE)
@changes("instance_id")
def _runtime_agent_duplicate(rid, params, context=None):
    return edit_reply(rid, params, context, "runtime.agent.duplicate")


@method("runtime.agent.delete", tier=TIER_CONSOLE)
@changes("persona_id")
def _runtime_agent_delete(rid, params, context=None):
    return edit_reply(rid, params, context, "runtime.agent.delete")


@method("runtime.agent.templates", tier=TIER_CONSOLE, takes_client_scope=False)
def _runtime_agent_templates(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """The same persisted persona catalog that validates agent.create."""
    from agent_runtime.agents import agent_template_rows
    from agent_runtime.serve_methods import ERR_INVALID_PARAMS

    if params:
        return err(rid, ERR_INVALID_PARAMS, "No parameters expected.")
    return ok(rid, {"templates": agent_template_rows()})


def adds_where_it_may_publish(handler):
    """Over ``@changes``: a paired device's add to a workspace whose realm it may only read is refused in the create
    sequence's own words (``gates.refuse_only_read``), where ``@changes`` would say ``not_found`` before it ran."""

    @functools.wraps(handler)
    def asked(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
        from agent_runtime.rpc_methods.account_fence import _asker, _server_realms
        from agent_runtime.serve_methods import defer_or_inline, is_machine_owner

        realms = _server_realms("workspace_id", params) if context is not None and isinstance(params, dict) else []
        if not realms:
            return handler(rid, params, context)

        def answer() -> dict:
            from agent_runtime.agent_lifecycle import only_read_refusal
            from agent_runtime.workspace_access import may_only_read

            if not is_machine_owner(context.caller):
                reader = _asker(context)
                for workspace_id, realm in realms:
                    # A realm with no record is ``@changes``' to answer.
                    if realm is not None and may_only_read(reader, realm):
                        refusal = only_read_refusal(workspace_id).refusal
                        return err(rid, refusal.code, refusal.message, refusal.data)
            return handler(rid, params, replace(context, spawn_reply=None))

        # The backend may be asked, here or in the sequence, so off the reader lane.
        return defer_or_inline(rid, "agent.adds_where_it_may_publish", context, answer)

    return asked


# ── runtime.agent.create ─────────────────────────────────────────────────────


@method("runtime.agent.create", tier=TIER_CONSOLE)
@adds_where_it_may_publish
@changes("workspace_id", "source_instance_id")
def _runtime_agent_create(
    rid: Any, params: dict, context: RpcContext | None = None
) -> dict:
    """ONE call places an agent: roster row, chat root and placement together.

    Supply persona_id, display_name and either request_id with install_id or
    idempotency_key. A workspace creates one seat, chat root and map actor.
    Without a workspace the result is a template only, with no seat or chat.
    Placement and position require a workspace.

    The new agent's name is its maker's: no (or a blank) ``display_name`` is
    refused -32602 ``{reason: agent_name_required, rolled_back: true}``, and a
    name any agent of the install already has (ignoring case and spacing) 4090
    ``{reason: agent_name_taken, name, placement_id, phase: "instance",
    rolled_back: true}`` — never a numbered name (review w1118a.41 D8).

    ``position`` ABSENT (omitted or ``null``) means the client did not aim, and
    the service resolves the slot through ``agent_runtime.office.layout_policy``
    — the same lattice the launcher predicts with, pinned across the two repos
    by ``tests/fixtures/office_layout/cases.json`` (plan D2). Present, it is
    taken verbatim, exactly as before.

    Result::

        {persona_instance_id, persona_id, placement_id, display_name,
         default_chat_session_id, actor_key, revision, workspace_id,
         position: [x, y], actor: {...},
         actor_fresh: bool,
         phases: {instance_ms, placement_ms, total_ms},
         idempotent_replay}

    On an ``idempotent_replay`` the ``actor``/``revision``/``position`` are
    RE-READ off the live row rather than echoed from the receipt — the recorded
    ones can be arbitrarily old, and a client that adopts them would adopt a
    stale ``revision`` into its ``expect_revision`` bookkeeping. ``actor_fresh``
    is ``false`` exactly when that re-read could not be made (the actor was
    archived, the surface is gone), and the recorded row is then returned
    unchanged rather than invented.

    ``actor_key``/``revision`` mirror ``runtime.office.upsert``'s light ack on
    purpose, so the launcher's existing prediction and ``expect_revision``
    bookkeeping keeps working with no new decoder.

    ``position`` is what was WRITTEN — policy or verbatim — and ``actor`` is the
    row as STORED, in the SAME item shape ``runtime.office.get`` renders
    (``office_models.office_actor_wire_row``, which that method's projection now
    also flattens through). Both keys are ADDITIVE: an old client ignores them,
    ``RPC_CONTRACT_VERSION`` does not move, and no name joins the manifest's
    ``methods`` list.

    UC-H1 — this is a TRANSLATION SHIM and nothing else
    ---------------------------------------------------
    The sequence (ask → agent → chat → desk) lives in
    ``agent_create.perform_agent_create``, which runs with no serve in the
    picture (the argv ``harness agent create`` was deleted 2026-10-02). Everything
    below is JSON-RPC envelope work: the reply dict and every ``data.reason``
    string come out of the service unchanged, because the launcher's
    ``missionAgentCreateReasonFrom`` decoder is the fielded consumer that pins
    them. If a refusal string ever needs to change, it changes in the service —
    a second spelling here would be the copy the hoist exists to abolish.

    Note the deliberate absence of a ``try``: ``KeyboardInterrupt`` and every
    other ``BaseException`` must keep propagating exactly as they did inline,
    since the crash-between-the-two-writes property is asserted by letting one
    escape.
    """

    from agent_runtime.agent_lifecycle import perform_agent_create

    # ``context.authority`` travels INTO the service (Stage A6, option A): the
    # front-door gate minted it on its allow, and the service asks the same
    # policy again through it. A token only the serve's mint can build, rather
    # than a "the gate already ran" flag, keeps it non-bypassable.
    outcome = perform_agent_create(
        params, authority=context.authority if context is not None else None
    )
    return _placed_reply(rid, outcome, context, op="runtime.agent.create")


@method("runtime.agent.place", tier=TIER_CONSOLE)
@adds_where_it_may_publish
@changes("workspace_id")
def _runtime_agent_place(
    rid: Any, params: dict, context: RpcContext | None = None
) -> dict:
    """ONE call puts an EXISTING agent on a desk: one more instance of it, its
    chat root and its placement — no new persona, no new profile.

    Params, result and refusals are ``runtime.agent.create``'s (less
    ``source_instance_id``, and ``display_name`` stays optional: a seat with no
    name takes the seat label, "QA Agent · 2"); ``persona_id`` in the reply is
    the agent placed.
    A translation shim over ``agent_create.perform_agent_place``.
    """

    from agent_runtime.agent_lifecycle import perform_agent_place

    outcome = perform_agent_place(
        params, authority=context.authority if context is not None else None
    )
    return _placed_reply(rid, outcome, context, op="runtime.agent.place")


def _placed_reply(rid: Any, outcome: Any, context: RpcContext | None, *, op: str) -> dict:
    """The envelope both seating verbs answer with: refusal verbatim, else log + prewarm."""

    if outcome.refusal is not None:
        refusal = outcome.refusal
        return err(rid, refusal.code, refusal.message, refusal.data)
    _log_created_placement(outcome.result, op=op)
    return ok(rid, outcome.result)


def _log_created_placement(result: Any, *, op: str = "runtime.agent.create") -> None:
    """The create's office write in the serve child's log, as every other office write has.

    A palette drop's ONE token (the placement's) rode the create into the store's events,
    but the serve log named no write for it (RT-PALETTE-DROP-SPLITS-ITS-CORRELATION-TOKEN). Here at the serve
    door, beside the prewarm — the service runs with no serve. ``noop=1`` on an idempotent
    replay: that call wrote nothing.
    """

    if not isinstance(result, dict):
        return
    from agent_runtime.rpc_methods.office_read import log_office_write

    log_office_write(
        op=op,
        correlation_id=result.get("correlation_id"),
        workspace=result.get("workspace_id"),
        actor_key=result.get("actor_key"),
        revision=result.get("revision"),
        noop=1 if result.get("idempotent_replay") else 0,
    )


# ── runtime.agent.retire ─────────────────────────────────────────────────────


@method("runtime.agent.retire", tier=TIER_CONSOLE)
@changes("persona_instance_id")
def _runtime_agent_retire(
    rid: Any, params: dict, context: RpcContext | None = None
) -> dict:
    """ONE call retires an agent: the roster row AND every actor bound to it.

    Params: ``persona_instance_id`` (required); ``reason``, ``requested_by``,
    ``correlation_id`` (optional).

    Result::

        {persona_instance_id, persona_id, display_name, mode, reason,
         requested_by, archive_path, archive_dir, archived_actor_keys: [...],
         office_archive_failures: [{actor_key, workspace_id, error}],
         already_retired, correlation_id?}

    ``correlation_id`` (S8b) rides onto the ``office.actor.removed`` event this
    call produces, and is echoed on the
    ack when sent. Until it existed this was the ONLY level-mutating verb with
    no gesture token, so a launcher's create half and delete half could not be
    joined by one grep — see ``agent_retire.perform_agent_retire``.

    The INVERSE of ``runtime.agent.create``, and the join its absence left
    unmade: the launcher removed a deliberate placement through two unjoined
    lanes (a ``persona.instance.retire`` argv capability AND
    ``runtime.office.remove``), so a half-state — actor archived with the row
    still live, or the reverse — was representable and nothing detected it. One
    call now archives both halves, and ``archived_actor_keys`` /
    ``office_archive_failures`` make the office half — best-effort inside the
    store, and until plan D7 also SILENT — visible on the ack.

    Idempotent under retry: a second retire of an archived id answers the same
    ack with ``already_retired: true`` rather than ``not_found``, because a
    remote client that lost the first ack must be able to ask again.

    Refusals are ``PersonaInstanceRetireError``'s codes one-to-one:
    ``not_found`` → ``ERR_NOT_FOUND``; ``instance_active`` → ``ERR_CONFLICT`` with ``data.reason`` carrying the
    code verbatim. (The two assignment refusals this list carried until AX2 left
    with the store guards that raised them, 2026-08-31.)

    **Authorization scope (placement plan §A.11, owner decision D10-iv):
    ``console``.** It mutates the level exactly as ``runtime.office.*`` does, and
    it is deliberately NOT on any peer-tier allowlist — an agent on install A
    never retires an agent on install B; a remote OPERATOR (device tier) does.

    A TRANSLATION SHIM and nothing else, exactly like ``_runtime_agent_create``:
    the sequence lives in ``agent_retire.perform_agent_retire``, which is the
    same function ``harness persona instance retire`` calls with no serve in
    the picture. Adding this name to the manifest
    GROWS the set without moving ``RPC_CONTRACT_VERSION`` — a manifest is a set
    plus an integer, and the integer moves only when an existing method's shape
    changes incompatibly.
    """

    from agent_runtime.agent_lifecycle import perform_agent_retire

    # Stage A6's backstop, exactly as ``_runtime_agent_create`` threads it.
    outcome = perform_agent_retire(
        params, authority=context.authority if context is not None else None
    )
    if outcome.refusal is not None:
        refusal = outcome.refusal
        return err(rid, refusal.code, refusal.message, refusal.data)
    return ok(rid, outcome.result)
