"""``runtime.lens.*`` — Eternia Lens on the method lane (plan ``eternia-lens-in-hermes.md`` §3).

The one-import seam the plan names: Lens's verbs register here, in fork-owned
``serve_rpc/``, so no upstream file is edited. Tier ``console`` for every verb: a
monitor names the operator's own systems, and a credential is theirs. Every method accepts
an optional client_scope. The verified account owns the monitor from the first durable draft.

=====================  ================================================================
verb                   params -> result
=====================  ================================================================
list                   {workspace_id?} -> {monitors, feed_kinds}; a monitor row is {monitor_id,
                       state, updated_at_ms, revision, has_draft, workspace_id} — ``has_draft``
                       is true while a draft waits for seal: a new proposal, or a SEALED
                       monitor's next revision
create                 {manifest, workspace_id?} -> monitor (the manifest becomes its DRAFT; a
                       NEW monitor belongs to ``workspace_id``, else the active workspace)
seal                   {monitor_id} -> monitor (freezes the draft and preserves its creator)
draft.drop             {monitor_id} -> monitor (a SEALED monitor's pending next-revision draft
                       is forgotten; the sealed revision and its state stand. ``no_draft``
                       without one, ``not_sealed`` for a never-sealed proposal: retire it)
enable / pause         {monitor_id} -> monitor (polling of the sealed revision on / off)
retire                 {monitor_id} -> monitor (stopped for good; its data stays)
get                    {monitor_id} -> monitor + credentials: [{feed_id, ref, set, rotated_at, host}]
                       (``set``: the value would be sent to THIS feed's address; ``host``: the
                       address it is saved for, null when none or saved before addresses were kept;
                       the rows are the sealed revision's feeds, else the draft's)
                       + draft_credentials: null | [the same rows for a SEALED monitor's waiting
                       next-revision draft] — what Seal would run with, so a draft that moves a
                       source to another site reads ``set: false`` there until it is signed in
                       + equivalence_evidence: null | {draft_digest, stale, members:
                       {<feed_id>: {why, cited}}} (a proposal's W5 justification; source-derived)
                       + guidance: {text, source: monitor|workspace|shipped, draft: null | {text,
                       source}} (the rules the sealed revision runs under, else the draft's;
                       ``draft`` is a waiting next revision's). A monitor's own rules are its
                       manifest's ``guidance`` key, written by ``create`` and frozen by ``seal``
                       + act_tools: null (not an act monitor) | {persona_id, missing: [tool] |
                       null (unreadable), restore_hint, persona_missing?} — the listed actions
                       the persona's bounded chat cannot reach (``lens/act_tools.py``)
guidance.default.get   {workspace_id?} -> {workspace_id, text, source: workspace|shipped,
                       updated_at_ms, shipped_text} (absent ``workspace_id``: the active workspace)
guidance.default.set   {workspace_id?, text: str | null} -> the same (``null`` forgets the workspace's
                       text and the shipped text applies; ``lens.guidance``, kept in the Lens store)
preview                {manifest} -> {feeds: [{feed_id, status, number, reason, http_status}]}
                       (one read per feed, typed as the poller would store it;
                       NOTHING is written)
latest                 {monitor_id} -> {latest: [row per feed]}
range                  {monitor_id, feed_id, start_ms, end_ms} -> {series, observations, rollups, points}
                       (``points``: both merged, oldest first, gaps kept; ``store_observations.merged_points``)
episodes               {monitor_id?, state?, workspace_id?} -> {episodes}; each row also carries
                       ``workspace_id`` (its monitor's) and ``orphan``: null, or why nothing will
                       ever observe it again (monitor_gone | monitor_retired | monitor_paused)
episode.decide         {episode_id, decision: dismiss|investigate|snooze15m} -> the Episode
                       (the operator's settle, ``lens.store_decisions``; a dismissed ORPHAN is
                       resolved; ``episode_not_found``, ``episode_settled`` for one already
                       closed or resolved)
episodes.close_orphans {workspace_id?} -> {closed: [Episode]} (every orphaned open Episode
                       resolved in one call, ``lens.store_scope``)
episode.close          {episode_id, workspace_id?} -> {closed: [Episode]} (ONE orphaned open
                       Episode resolved, the per-pill Close; ``episode_not_found`` for an id
                       no Episode carries or one outside ``workspace_id``, ``episode_settled``
                       for one already closed or resolved, ``episode_not_orphaned`` for one
                       its monitor still observes, ``episode_contended``)
fold                   {workspace_id?} -> the Mission Control fold (``lens.snapshot_fold``)
subscribe              {watch?: bool (default true)} -> {subscribed, store_revision}; while subscribed the
                       connection gets ``runtime.lens.changed {store_revision, kind: monitor|episode|
                       receipt|reading|recipe|action|ingress, monitor_id}`` once per Lens transition (``serve_workspace_subscriptions.publish_lens_change``), no Lens data:
                       re-read ``fold``. ``watch: false`` stops it; a caller with no push channel is
                       refused ``no_push_channel``
credential.set         {ref, scheme, secret, username?, monitor_id?, revision?: sealed|draft} ->
                       {ref, set, rotated_at, host}
                       (write-only: no verb returns a credential value. Saved for the ONE address
                       the live monitors naming ``ref`` read — scheme://name:port, never a request
                       param — and sent nowhere else: ``credential_host_unknown`` when no monitor
                       names it, ``credential_host_ambiguous`` when they read several addresses; a
                       feed at another address reads ``credential_host_mismatch``. ``monitor_id``
                       and ``revision``, given together, say WHICH manifest the sign-in is for:
                       that monitor's sealed revision or its waiting draft, so a draft that moved
                       a source is signed in before Seal and the sealed revision's own sign-in
                       stands — a name holds one sign-in per address, ``lens/credentials.py``;
                       ``monitor_not_found``, ``monitor_retired``, ``not_sealed``, ``no_draft``)
receipt                {episode_id} -> the exit door's receipt for that Episode (stage L2); a receipt that
                       ran a turn carries ``budget``: {tokens_used, token_limit, calls_used,
                       call_limit, stopped_by: null|tokens|calls}, else null
budget.get             {monitor_id?, workspace_id?} -> {lens: {limits, today: {tokens, turns}, bounds},
                       workspace: {workspace_id, limits, bounds}, monitor?: {monitor_id, limits,
                       today: {tokens}, bounds}} — each limit is {value, source: monitor |
                       workspace | lens | config}; ``workspace`` is the given one, else the
                       monitor's, else the active one (``lens/budget.py``)
budget.set             {scope: monitor|workspace|lens, monitor_id? | workspace_id?, limits: {key: int
                       | null}} -> budget.get's answer for that scope (monitor/workspace keys:
                       episode_tokens, episode_calls, daily_tokens; lens keys: daily_tokens,
                       daily_turns; null clears back to the next layer; stored in the Lens store,
                       so it survives a restart; takes effect from the next Episode)
receipts               {monitor_id?, limit?, workspace_id?} -> {receipts} (newest first; limit
                       <= 256; each row carries its monitor's ``workspace_id``)
actions                {episode_id?, monitor_id?, workspace_id?, limit?, filter?, cursor?} -> {actions, next_cursor} (an ``act`` turn's
                       action receipts, newest first, limit <= 256, only ``workspace_id``'s monitors'
                       when it is given — RT-LENS-ACTIONS-TAKE-A-WORKSPACE; a row is {action_id, episode_id,
                       monitor_id, turn_id, tool, arguments_digest, arguments (a proposal's only,
                       else null), verdict: approve|deny|escalate|null, decided_by: rules|owner,
                       result: running|ran|failed|refused|proposed|approved|denied|expired, why: null|untrusted_text|
                       not_listed|cannot_be_undone|rules_unsure|rules_denied|owner_approved, undoable,
                       undo_handle, undone_by, created_ms, finished_ms, answered_ms, expires_ms (an open
                       proposal's, else null), follow_up_turn_id} — ``lens/store_actions.py``;
                       filter: all (default), pending_proposals (answerable now), or proposal_history (every proposal).
                       Proposal rows carry answerable at server read time. Continue with next_cursor and the same
                       scope/filter; null ends the list. Ties retain insertion order, newest first.
proposal.answer        {action_id, decision: approve|deny} -> the action row (result approved |
                       denied, answered_ms). An approval owes ONE follow-up turn in the Episode's
                       chat with that call pre-admitted once; the door claims it on its next tick
                       (``follow_up_turn_id``), and the call itself lands as a new action row
                       (decided_by owner, why owner_approved). ``proposal_not_found`` (not found),
                       ``proposal_settled`` (already answered or past its 24 h), ``episode_has_no_chat``
undo                   {action_id} -> {action (now with undone_by), receipt} — restores the file
                       an act action wrote from the before image Lens took (``undo_handle``:
                       {kind: file, path, existed}; a created file is removed) and writes an undo
                       receipt (tool undo, decided_by owner, result ran|failed, why undo);
                       ``action_not_found``, ``action_cannot_be_undone`` (no image, or it never
                       ran), ``action_already_undone`` (``lens/undo.py``)
artifact               {episode_id, name} -> {name, media_type, size_bytes, sha256, encoding, content}
                       (one file from the Episode's folder only; 1 MiB, text and images)
ingress.register       {monitor_id, kind, mapping?, auth?} -> {route_id, url, secret, kind, mapping,
                       auth, weaker, ...} (stage L3; the secret is in this answer ONCE, then
                       only in the home's credential file as ``ingress:<route_id>``;
                       ``auth: bearer``, alertmanager and a local bind only, is ``weaker``)
ingress.list           {monitor_id?} -> {routes, listener, auth_choices}. auth_choices is keyed by route
                       kind: allowed [{auth, weaker}], refused {auth: {reason, detail}}, for this bind.
                       No route secret is listed. Listener =
                       {host, port, listening, bound_since_ms, url_base, maximum_body_bytes,
                       bind_error}; bind_error is null or, while a route wants the door and
                       the last bind failed, {reason: address_in_use | permission_denied |
                       other, host, port, errno, at_ms}
ingress.revoke         {route_id} -> the route + revoked (its secret is forgotten)
ingress.bind           {host, port} -> listener (loopback or a private address only; the
                       running listener moves, a door whose bind failed is retried there;
                       written to the head home's ``lens/ingress.json``, so each serve's
                       home holds its own port — the default is 127.0.0.1:47652)
=====================  ================================================================

``workspace_id`` (RT-LENS-WORKSPACE-SCOPE-AND-ORPHANS): given, a read answers only that
workspace's monitors and their Episodes and receipts; absent, every workspace — the
all-workspaces read, and the answer these verbs always gave.

The four ``runtime.lens.recipe.*`` verbs (share a monitor with its workspace, list, withdraw, add
one as a DRAFT) are ``serve_rpc/lens_recipes.py``'s; their table is in that module.

Every refusal is ONE frame, whichever part of Lens refused (``_lens_call``; row
``RT-LENS-RPC-REFUSALS-FIVE-EXCEPTION-SHAPES``): ``data: {reason, detail}``. ``reason`` is the
value of the refusing module's Enum (``WireRefusal``, ``StoreRefusal``, ``OwnerRefusal``,
``RecipeRefusal``, ``ArtifactRefusal``); ``detail`` names the field or feed — never a value — and
is ``""`` when the refusal names none. The error code is the refusal's kind: invalid params,
not found, or conflict. Pinned by ``tests/agent_runtime/lens/test_lens_refusal_frames.py``.
"""

from __future__ import annotations

from typing import Any, Callable
from functools import wraps

from agent_runtime.vocabulary import TIER_CONSOLE
from agent_runtime.serve.rpc.serve_rpc.protocol import ERR_CONFLICT, ERR_INVALID_PARAMS, ERR_NOT_FOUND, RpcContext, err, ok
from agent_runtime.serve.rpc.serve_rpc.registry import method

__layer__ = "lanes"

__all__ = ["_runtime_lens_list"]

#: The error code of each ``lens.wire_value.RefusalKind`` value — the one rule for every Lens verb.
_REFUSAL_CODES = {"invalid": ERR_INVALID_PARAMS, "not_found": ERR_NOT_FOUND, "conflict": ERR_CONFLICT}

def _lens_call(rid: Any, body: Callable[[], dict]) -> dict:
    """Run ``body``; turn a Lens refusal — every one is a ``lens.wire_value.LensRefusal`` — into
    its frame: the error code of its kind (:data:`_REFUSAL_CODES`), its ``summary``, and
    ``data: {reason, detail}``.

    The caller wraps the result with the visible revision read before execution.
    """
    from agent_runtime.lens import LensRefusal

    try:
        return ok(rid, body())
    except LensRefusal as exc:
        return err(rid, _REFUSAL_CODES[exc.kind.value], exc.summary,
                   {"reason": exc.reason.value, "detail": exc.detail})


def _monitor_id(params: dict) -> str:
    from agent_runtime.lens import opaque_id

    return opaque_id((params or {}).get("monitor_id"))


def _caller_store(params: dict, context: RpcContext | None):
    """Bind once, including strict methods. Only a proved local caller may act unscoped."""
    from agent_runtime.chats import ConversationOwnerError
    from agent_runtime.lens import LensOwnerError, LensPrincipal, LensStore, OwnerRefusal
    from agent_runtime.vocabulary import CALLER_LOCAL_CONSOLE, CALLER_STDIO_OWNER, CALLER_DEVICE
    from agent_runtime.serve.rpc.serve_rpc.caller_scope import caller_client_scope

    caller = getattr(context, "caller", None)
    if getattr(caller, "kind", None) not in (CALLER_LOCAL_CONSOLE, CALLER_STDIO_OWNER, CALLER_DEVICE):
        raise LensOwnerError(OwnerRefusal.OPERATOR_REQUIRED)
    try:
        scope = caller_client_scope(params, caller)
    except ConversationOwnerError as exc:
        raise LensOwnerError(OwnerRefusal(exc.reason)) from exc
    return LensStore(principal=LensPrincipal(scope))


def _scoped(operation):
    """Keep the transport's verified identity separate from the verb's checked arguments."""
    @wraps(operation)
    def invoke(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
        def run() -> dict:
            store = _caller_store(params or {}, context)
            revision = store.visible_revision()
            fields = dict(params or {})
            fields.pop("client_scope", None)
            return operation(store, fields) | {"store_revision": revision}

        return _lens_call(rid, run)

    return invoke


@method("runtime.lens.list", tier=TIER_CONSOLE)
@_scoped
def _runtime_lens_list(store, params: dict) -> dict:
    from agent_runtime.lens import monitor_list, workspace_param

    return monitor_list(store, workspace_param(params))


@method("runtime.lens.create", tier=TIER_CONSOLE)
@_scoped
def _runtime_lens_create(store, params: dict) -> dict:
    from agent_runtime.lens import active_workspace_id, workspace_param

    workspace_id = workspace_param(params) or active_workspace_id()
    return store.create((params or {}).get("manifest"), workspace_id=workspace_id)


@method("runtime.lens.seal", tier=TIER_CONSOLE)
@_scoped
def _runtime_lens_seal(store, params: dict) -> dict:
    return store.seal(_monitor_id(params))


@method("runtime.lens.draft.drop", tier=TIER_CONSOLE)
@_scoped
def _runtime_lens_draft_drop(store, params: dict) -> dict:
    return store.drop_draft(_monitor_id(params))


def _state_verb(state_name: str) -> Callable[..., dict]:
    @_scoped
    def handler(store, params: dict) -> dict:
        from agent_runtime.lens import MonitorState

        return store.set_state(_monitor_id(params), MonitorState(state_name))

    return handler


_runtime_lens_enable = method("runtime.lens.enable", tier=TIER_CONSOLE)(_state_verb("enabled"))
_runtime_lens_pause = method("runtime.lens.pause", tier=TIER_CONSOLE)(_state_verb("paused"))
_runtime_lens_retire = method("runtime.lens.retire", tier=TIER_CONSOLE)(_state_verb("retired"))


@method("runtime.lens.get", tier=TIER_CONSOLE)
@_scoped
def _runtime_lens_get(store, params: dict) -> dict:
    from agent_runtime.lens import monitor_detail

    return monitor_detail(store, _monitor_id(params))


def _default_workspace(params: dict) -> str | None:
    from agent_runtime.lens import active_workspace_id, workspace_param

    return workspace_param(params) or active_workspace_id()


@method("runtime.lens.guidance.default.get", tier=TIER_CONSOLE)
@_scoped
def _runtime_lens_guidance_default_get(store, params: dict) -> dict:
    from agent_runtime.lens import workspace_guidance

    return workspace_guidance(store, _default_workspace(params))


@method("runtime.lens.guidance.default.set", tier=TIER_CONSOLE)
@_scoped
def _runtime_lens_guidance_default_set(store, params: dict) -> dict:
    from agent_runtime.lens import checked_object, set_workspace_guidance

    m = checked_object(params if params is not None else {}, {"text"}, {"workspace_id"})
    return set_workspace_guidance(store, _default_workspace(m), m["text"])


@method("runtime.lens.preview", tier=TIER_CONSOLE)
@_scoped
def _runtime_lens_preview(store, params: dict) -> dict:
    from agent_runtime.lens import preview_monitor

    return preview_monitor(store, (params or {}).get("manifest"))


@method("runtime.lens.latest", tier=TIER_CONSOLE)
@_scoped
def _runtime_lens_latest(store, params: dict) -> dict:
    return store.latest_reads(_monitor_id(params))


@method("runtime.lens.range", tier=TIER_CONSOLE)
@_scoped
def _runtime_lens_range(store, params: dict) -> dict:
    """A bounded series with EXPLICIT gaps (the Generative UI chart's one read, plan §6a)."""

    from agent_runtime.lens import bounded_int, opaque_id

    params_ = params or {}
    return store.series(_monitor_id(params_), opaque_id(params_.get("feed_id")),
                           start_ms=bounded_int(params_.get("start_ms")), end_ms=bounded_int(params_.get("end_ms")))


@method("runtime.lens.episodes", tier=TIER_CONSOLE)
@_scoped
def _runtime_lens_episodes(store, params: dict) -> dict:
    from agent_runtime.lens import enum_value, episode_page, EpisodeState, workspace_param

    params_ = params or {}
    monitor_id = None if params_.get("monitor_id") is None else _monitor_id(params_)
    state = None if params_.get("state") is None else enum_value(params_["state"], EpisodeState)
    return episode_page(store, monitor_id, state, workspace_param(params_))


@method("runtime.lens.episodes.close_orphans", tier=TIER_CONSOLE)
@_scoped
def _runtime_lens_episodes_close_orphans(store, params: dict) -> dict:
    from datetime import UTC, datetime

    from agent_runtime.lens import close_orphans, workspace_param

    return {"closed": close_orphans(store, datetime.now(UTC), workspace_id=workspace_param(params))}


@method("runtime.lens.episode.close", tier=TIER_CONSOLE)
@_scoped
def _runtime_lens_episode_close(store, params: dict) -> dict:
    from datetime import UTC, datetime

    from agent_runtime.lens import checked_object, close_orphan, digest_value, workspace_param

    m = checked_object(params or {}, {"episode_id"}, {"workspace_id"})
    return {"closed": close_orphan(store, digest_value(m["episode_id"]), datetime.now(UTC),
                                   workspace_id=workspace_param(m))}


@method("runtime.lens.episode.decide", tier=TIER_CONSOLE)
@_scoped
def _runtime_lens_episode_decide(store, params: dict) -> dict:
    from datetime import UTC, datetime

    from agent_runtime.lens import checked_object, decide_episode, Decision, digest_value, enum_value

    m = checked_object(params or {}, {"episode_id", "decision"})
    return decide_episode(store, digest_value(m["episode_id"]), enum_value(m["decision"], Decision),
                          datetime.now(UTC))


@method("runtime.lens.fold", tier=TIER_CONSOLE)
@_scoped
def _runtime_lens_fold(store, params: dict) -> dict:
    from agent_runtime.lens import lens_fold, workspace_param

    return lens_fold(store, workspace_id=workspace_param(params))


@method("runtime.lens.subscribe", tier=TIER_CONSOLE)
def _runtime_lens_subscribe(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """A watch is bound to a verified principal, including on re-subscription."""
    from agent_runtime.lens import add_lens_change_listener, LensRefusal
    from agent_runtime.serve.rpc.serve_rpc.protocol import ERR_HANDLER_FAILED
    from agent_runtime.serve.socket.serve_workspace_subscriptions import (
        LENS_SUBSCRIPTIONS, LENS_WATCH_KEY, publish_lens_change,
    )

    params = params or {}
    watching = params.get("watch", True)
    if set(params) - {"watch", "client_scope"} or type(watching) is not bool:
        return err(rid, ERR_INVALID_PARAMS, "Expected watch and client_scope.", {"reason": "invalid_params"})
    key = getattr(context, "connection_key", None)
    if context is None or key is None or context.emit is None:
        return err(rid, ERR_HANDLER_FAILED, "Lens needs a push channel.", {"reason": "no_push_channel"})
    try:
        store = _caller_store(params, context)
    except LensRefusal as exc:
        LENS_SUBSCRIPTIONS.unwatch(key, LENS_WATCH_KEY)
        return err(rid, _REFUSAL_CODES[exc.kind.value], exc.summary, {"reason": exc.reason.value})

    def emit(frame):
        # Never reveal the home-wide write counter to an account.
        if store.principal.scope is not None:
            frame = dict(frame, params=dict(frame["params"], store_revision=store.visible_revision()))
        context.emit(frame)

    if watching:
        add_lens_change_listener(publish_lens_change)
        LENS_SUBSCRIPTIONS.register(key, emit, LENS_WATCH_KEY, store.principal.accepts_change)
    else:
        LENS_SUBSCRIPTIONS.unwatch(key, LENS_WATCH_KEY)
    return ok(rid, {"subscribed": watching, "store_revision": store.visible_revision()})


@method("runtime.lens.credential.set", tier=TIER_CONSOLE)
@_scoped
def _runtime_lens_credential_set(store, params: dict) -> dict:
    from agent_runtime.lens import checked_object, CredentialScheme, enum_value, opaque_id, sign_in, SignInRevision

    m = checked_object(params or {}, {"ref", "scheme", "secret"}, {"username", "monitor_id", "revision"})
    target = None
    if "monitor_id" in m or "revision" in m:
        target = (_monitor_id(m), enum_value(m.get("revision"), SignInRevision))
    return sign_in(store, opaque_id(m["ref"]), scheme=enum_value(m["scheme"], CredentialScheme), secret=m["secret"],
                   username=m.get("username"), target=target)


MAXIMUM_RECEIPTS_PAGE = 256


@method("runtime.lens.receipt", tier=TIER_CONSOLE)
@_scoped
def _runtime_lens_receipt(store, params: dict) -> dict:
    from agent_runtime.lens import digest_value

    return store.receipt(digest_value((params or {}).get("episode_id")))


@method("runtime.lens.receipts", tier=TIER_CONSOLE)
@_scoped
def _runtime_lens_receipts(store, params: dict) -> dict:
    from agent_runtime.lens import bounded_int, receipt_page, workspace_param

    params_ = params or {}
    monitor_id = None if params_.get("monitor_id") is None else _monitor_id(params_)
    limit = bounded_int(params_.get("limit", 32), minimum=1, maximum=MAXIMUM_RECEIPTS_PAGE)
    return receipt_page(store, monitor_id, limit, workspace_param(params_))


@method("runtime.lens.actions", tier=TIER_CONSOLE)
@_scoped
def _runtime_lens_actions(store, params: dict) -> dict:
    from agent_runtime.lens import action_page

    return action_page(store, params or {})


@method("runtime.lens.proposal.answer", tier=TIER_CONSOLE)
@_scoped
def _runtime_lens_proposal_answer(store, params: dict) -> dict:
    from agent_runtime.lens import answer_action, checked_object, opaque_id, require

    m = checked_object(params or {}, {"action_id", "decision"})
    require(m["decision"] in ("approve", "deny"), "decision")
    return answer_action(store, opaque_id(m["action_id"]), approve=m["decision"] == "approve")


@method("runtime.lens.undo", tier=TIER_CONSOLE)
@_scoped
def _runtime_lens_undo(store, params: dict) -> dict:
    from agent_runtime.lens import checked_object, opaque_id, store_actions, undo_action

    m = checked_object(params or {}, {"action_id"})
    return undo_action(store, opaque_id(m["action_id"]), now_ms=store_actions.wall_ms())


@method("runtime.lens.artifact", tier=TIER_CONSOLE)
@_scoped
def _runtime_lens_artifact(store, params: dict) -> dict:
    from agent_runtime.lens import checked_object, digest_value, read_artifact

    m = checked_object(params or {}, {"episode_id", "name"})
    return read_artifact(digest_value(m["episode_id"]), m["name"], store=store)


@method("runtime.lens.ingress.register", tier=TIER_CONSOLE)
@_scoped
def _runtime_lens_ingress_register(store, params: dict) -> dict:
    from agent_runtime.lens import checked_object, register_route, sync_ingress

    m = checked_object(params or {}, {"monitor_id", "kind"}, {"mapping", "auth"})
    return register_route(m["monitor_id"], m["kind"], m.get("mapping"), auth=m.get("auth"), store=store,
                          sync_listener=sync_ingress)


@method("runtime.lens.ingress.list", tier=TIER_CONSOLE)
@_scoped
def _runtime_lens_ingress_list(store, params: dict) -> dict:
    from agent_runtime.lens import ingress_route_list, ingress_state

    return ingress_route_list((params or {}).get("monitor_id"), store=store, listener=ingress_state())


@method("runtime.lens.ingress.revoke", tier=TIER_CONSOLE)
@_scoped
def _runtime_lens_ingress_revoke(store, params: dict) -> dict:
    from agent_runtime.lens import checked_object, revoke_route, sync_ingress

    return revoke_route(checked_object(params or {}, {"route_id"})["route_id"], store=store,
                        sync_listener=sync_ingress)


@method("runtime.lens.ingress.bind", tier=TIER_CONSOLE)
@_scoped
def _runtime_lens_ingress_bind(store, params: dict) -> dict:
    from agent_runtime.lens import bind_ingress, checked_object

    m = checked_object(params or {}, {"host", "port"})
    return bind_ingress(m["host"], m["port"], store=store)


@method("runtime.lens.budget.get", tier=TIER_CONSOLE)
@_scoped
def _runtime_lens_budget_get(store, params: dict) -> dict:
    from datetime import UTC, datetime

    from agent_runtime.lens import budget_view

    return budget_view(store, params or {}, datetime.now(UTC))


@method("runtime.lens.budget.set", tier=TIER_CONSOLE)
@_scoped
def _runtime_lens_budget_set(store, params: dict) -> dict:
    from agent_runtime.lens import set_limits

    return set_limits(store, params or {})
