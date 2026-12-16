"""``runtime.agent.create`` / ``place`` / ``retire`` / ``duplicate`` / ``delete`` — the agent lifecycle verbs,
and ``idle_instances``, the reuse read a new chat asks before placing one more.

``create`` makes a NEW agent (its own persona and profile) and seats it, or,
with no ``workspace_id``, makes it unseated;
``place`` seats an EXISTING agent once more (one instance, no new persona or
profile — owner 2026-11-19). Both are the one ``agent_create`` sequence.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_CONSOLE

from agent_runtime.serve.rpc.serve_rpc.protocol import RpcContext, err, ok
from agent_runtime.serve.rpc.serve_rpc.identity import edit_reply
from agent_runtime.serve.rpc.serve_rpc.registry import method

__layer__ = "lanes"

__all__ = [
    "_runtime_agent_create",
    "_runtime_agent_delete",
    "_runtime_agent_duplicate",
    "_runtime_agent_idle_instances",
    "_runtime_agent_place",
    "_runtime_agent_retire",
]


@method("runtime.agent.directory", tier=TIER_CONSOLE)
def _runtime_agent_directory(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Every instance on this install, account-wide: ``{install_id, instance_conversations, agents: [row]}``.

    A row names the instance (``instance_id``, ``persona_id``, ``display_name``, ``workspace_id``), its
    profile and availability, its use facts (``last_used_at``, ``in_running_group_chat``) and its mission
    (``state``, ``goal_id``, ``current_chat_goal``, the frame summary row's own values)."""
    from agent_runtime.agents import prepare_instance_catalog, InstanceCatalogUnavailable, enrich_agent_read
    from agent_runtime.serve.rpc.serve_rpc.protocol import ERR_INVALID_PARAMS, ERR_HANDLER_FAILED

    if set(params) - {"client_scope"}:
        return err(rid, ERR_INVALID_PARAMS, "Invalid directory parameters.")
    try:
        catalog = prepare_instance_catalog(seated=_running_group_chat_seats)
    except InstanceCatalogUnavailable as exc:
        return err(rid, ERR_HANDLER_FAILED, "Agents could not be loaded. Try again.", {"reason": str(exc)})
    return ok(rid, enrich_agent_read(catalog, caller=getattr(context, "caller", None), client_scope=params.get("client_scope")))


# New chat's instance resolver: it serves only starting a chat
# (RT-FU-A-COMPUTER-GIVEN-RUN-CHATS-OPENS-THE-CHAT-IT-STARTED-AND-STARTS-ONE-BY-AGENT, review w1122b.5).
@method("runtime.agent.idle_instances", tier=TIER_CONSOLE, takes_client_scope=False)
def _runtime_agent_idle_instances(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Which idle instances of an agent a new chat reuses, in the order to try them.

    Params: ``persona_id``, ``workspace_id`` (both required). Result:
    ``{persona_id, workspace_id, instances: [{persona_instance_id, display_name,
    default_chat_session_id}]}``, the first the one to reuse; an empty list means
    place a new instance. Refusal: ``invalid_params``.

    A TRANSLATION SHIM over ``agent_create.staff.idle_instances`` — the ONE "reuse
    idle, else new" rule the ``agent_add_instance`` tool also reads (row
    ``RT-ETERNIA-ASKS-THE-RUNTIME-WHICH-IDLE-INSTANCE-A-NEW-CHAT-REUSES``, review
    w1118a.53 D8). Busy and order are decided there and nowhere here.
    """
    from agent_runtime.agents import idle_instances
    from agent_runtime.serve.rpc.serve_rpc.protocol import ERR_INVALID_PARAMS

    persona_id, workspace_id = params.get("persona_id"), params.get("workspace_id")
    if (set(params) - {"persona_id", "workspace_id"} or not isinstance(persona_id, str) or not persona_id.strip()
            or not isinstance(workspace_id, str) or not workspace_id.strip()):
        return err(rid, ERR_INVALID_PARAMS, "Expected persona_id and workspace_id.", {"reason": "invalid_params"})
    # MUTATION: answer ``idle_instances(...)[::-1]`` and test_the_verb_answers_the_tools_order reddens.
    instances = idle_instances(persona_id.strip(), workspace_id.strip(), seated=_running_group_chat_seats)
    return ok(rid, {
        "persona_id": persona_id.strip(),
        "workspace_id": workspace_id.strip(),
        "instances": [
            {
                "persona_instance_id": instance.id,
                "display_name": instance.display_name,
                "default_chat_session_id": instance.default_chat_session_id,
            }
            for instance in instances
        ],
    })


def _running_group_chat_seats(install_id: str) -> frozenset[str] | None:
    """Instances seated in a running discussion room (read from the head home's store); ``None`` with no store."""
    from agent_runtime.agents import running_group_chat_seats

    return running_group_chat_seats(install_id)


@method("runtime.agent.edit.preview", tier=TIER_CONSOLE)
def _runtime_agent_edit_preview(rid, params, context=None):
    return edit_reply(rid, params, context, "runtime.agent.edit.preview")


@method("runtime.agent.duplicate", tier=TIER_CONSOLE)
def _runtime_agent_duplicate(rid, params, context=None):
    return edit_reply(rid, params, context, "runtime.agent.duplicate")


@method("runtime.agent.delete", tier=TIER_CONSOLE)
def _runtime_agent_delete(rid, params, context=None):
    return edit_reply(rid, params, context, "runtime.agent.delete")


@method("runtime.agent.templates", tier=TIER_CONSOLE, takes_client_scope=False)
def _runtime_agent_templates(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """The same persisted persona catalog that validates agent.create."""
    from agent_runtime.agents import PersonaRosterUnavailable, agent_template_rows
    from agent_runtime.serve.rpc.serve_rpc.protocol import ERR_INVALID_PARAMS, ERR_HANDLER_FAILED

    if params:
        return err(rid, ERR_INVALID_PARAMS, "No parameters expected.")
    try:
        templates = agent_template_rows()
    except PersonaRosterUnavailable:
        return err(rid, ERR_HANDLER_FAILED, "Agent templates are unavailable.", {"reason": "persona_roster_unavailable"})
    return ok(rid, {"templates": templates})


# ── runtime.agent.create ─────────────────────────────────────────────────────


@method("runtime.agent.create", tier=TIER_CONSOLE)
def _runtime_agent_create(
    rid: Any, params: dict, context: RpcContext | None = None
) -> dict:
    """ONE call places an agent: roster row, chat root and placement together.

    Supply persona_id, display_name and either request_id with install_id or
    idempotency_key. A workspace creates one seat, chat root and map actor.
    Without a workspace the result is a template only, with no seat or chat.
    Placement, position and skill overrides require a workspace.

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

    ``skills`` ABSENT leaves the new instance inheriting its persona's skills; a
    list assigns ``skill_overrides`` at the instance tier after the placement,
    installing and hash-verifying every canonical id first (plan D5). It rides
    the RPC params rather than a CLI-only flag precisely so a remote connector,
    which can never run the install's CLI, gets the whole verb over ``call``.
    Two refusals are its own — ``skill_unresolved`` (-32602, with ``data.skill``
    and ``data.status``) and ``skill_install_diverged`` (-32000, with both
    hashes) — and both carry ``phase: "skills"`` with ``rolled_back: false``:
    the agent is PLACED and kept, and the same ``idempotency_key`` resumes the
    phase.

    Result::

        {persona_instance_id, persona_id, placement_id, display_name,
         default_chat_session_id, actor_key, revision, workspace_id,
         position: [x, y], actor: {...},
         skills: {assigned: [...], installed: [{skill, changed, installed_hash}]},
         actor_fresh: bool,
         phases: {instance_ms, placement_ms, skills_ms, total_ms},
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
    The sequence (reserve → mint → place → compensate/resume) lives in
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

    from agent_runtime.agents import perform_agent_create

    # ``context.caller`` travels INTO the service (Stage A6): the front-door
    # gate above has already refused a caller without the console tier, and the
    # service checks the same predicate again with the same caller. That is the
    # point of a backstop — the guarantee stops being a property of this
    # dispatcher and becomes a property of the verb. Passing the caller rather
    # than a "the gate already ran" flag is what keeps it non-bypassable: a flag
    # is something a caller could eventually set.
    outcome = perform_agent_create(
        params, caller=context.caller if context is not None else None
    )
    return _placed_reply(rid, outcome, context, op="runtime.agent.create")


@method("runtime.agent.place", tier=TIER_CONSOLE)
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

    from agent_runtime.agents import perform_agent_place

    outcome = perform_agent_place(
        params, caller=context.caller if context is not None else None
    )
    return _placed_reply(rid, outcome, context, op="runtime.agent.place")


def _placed_reply(rid: Any, outcome: Any, context: RpcContext | None, *, op: str) -> dict:
    """The envelope both seating verbs answer with: refusal verbatim, else log + prewarm."""

    if outcome.refusal is not None:
        refusal = outcome.refusal
        return err(rid, refusal.code, refusal.message, refusal.data)
    _log_created_placement(outcome.result, op=op)
    _prewarm_created_chat_root(outcome.result, context)
    return ok(rid, outcome.result)


def _log_created_placement(result: Any, *, op: str = "runtime.agent.create") -> None:
    """The create's office write in the serve child's log, as every other office write has.

    A palette drop's ONE token (the placement's) rode the create into the store's events,
    but the serve log named no write for it, so ``scripts/correlation_id_acceptance.py``
    found no serve hop (RT-PALETTE-DROP-SPLITS-ITS-CORRELATION-TOKEN). Here at the serve
    door, beside the prewarm — the service runs with no serve. ``noop=1`` on an idempotent
    replay: that call wrote nothing.
    """

    if not isinstance(result, dict):
        return
    from agent_runtime.serve.rpc.serve_rpc.office_read import log_office_write

    # MUTATION: drop this call and test_a_create_logs_its_office_write_naming_the_token reddens.
    log_office_write(
        op=op,
        correlation_id=result.get("correlation_id"),
        workspace=result.get("workspace_id"),
        actor_key=result.get("actor_key"),
        revision=result.get("revision"),
        noop=1 if result.get("idempotent_replay") else 0,
    )


def _prewarm_created_chat_root(result: Any, context: RpcContext | None) -> None:
    """Queue the minted chat root's resident actor (h-turn1 A1).

    A drop is the operator's gesture, exactly as an open is
    (``chat_open._prewarm_chat_actor_for_open``): the chat it mints has no turn
    that is not its first, and the boot pass ran before it existed. Here, at the
    serve door, never inside ``perform_agent_create`` — the service runs with no
    serve. The connection the gesture arrived on rides along so the prewarm
    builds the tool contract the first turn will build (as ``runtime.persona.
    instance.open_chat`` does). Inert without a registry; best effort — a create
    never fails because a warm could not be queued.
    """

    root = result.get("default_chat_session_id") if isinstance(result, dict) else None
    if not root:
        return
    try:
        from agent_runtime.console import launcher_link_of
        from agent_runtime.chat_turn import request_chat_actor_prewarm

        request_chat_actor_prewarm(
            root,
            launcher_link=launcher_link_of(
                context.launcher_request if context is not None else None
            ),
        )
    except Exception:
        pass


# ── runtime.agent.retire ─────────────────────────────────────────────────────


@method("runtime.agent.retire", tier=TIER_CONSOLE)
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

    from agent_runtime.agents import perform_agent_retire

    # Stage A6's backstop, exactly as ``_runtime_agent_create`` threads it.
    outcome = perform_agent_retire(
        params, caller=context.caller if context is not None else None
    )
    if outcome.refusal is not None:
        refusal = outcome.refusal
        return err(rid, refusal.code, refusal.message, refusal.data)
    return ok(rid, outcome.result)
