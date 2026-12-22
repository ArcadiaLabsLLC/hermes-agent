"""The local roster and thread reads: ``agent_chat_threads``, ``agent_chat_open``, the chat-lane target resolver."""

from __future__ import annotations

import json
from functools import partial
from types import SimpleNamespace

from agent_runtime.install_roots import persona_instance_address_field

from agent_runtime.running_work.dispatch.agent_chat.lane import _canonical_persona_token, _instance_handle, refusal_json, scope_off
from agent_runtime.running_work.dispatch.agent_chat.remote import _remote_thread_read, machine_threads

__layer__ = "lanes"


def agent_chat_threads(*, persona_id=None, machine=None, requested_by_session=None, reader=None):
    """This machine's addressable agents; with ``machine``, one paired machine's cached ones instead.

    A far agent is listed only for a machine the call names (owner 2026-12-04: a bare name never reaches
    another machine), and the far read dials nothing (plan
    ``agent-request-runs-on-its-targets-own-serve-2026-12-04.md`` D3).
    """

    if scope_off():
        return refusal_json(
            "agent_chat is disabled on this runtime (HERMES_AGENT_CHAT_SCOPE=off). "
            "Tell the operator instead of retrying."
        )

    if str(machine or "").strip():
        return machine_threads(machine, persona_id=persona_id)

    # A filter goes through the one route: an address on a paired machine lists that machine's cached row, a
    # malformed or foreign one (``@x/y`` included) refuses, and only a here address or a bare name filters here.
    from agent_runtime.running_work.dispatch.agent_request_route import PeerTarget, RouteRefusal, route

    if str(persona_id or "").strip():
        routed = route(persona_id)
        # MUTATION: skip this refusal and test_a_call_naming_no_machine_lists_no_far_agent reddens.
        if isinstance(routed, RouteRefusal):
            return refusal_json(routed.message, error_kind=routed.reason)
        if isinstance(routed, PeerTarget):
            return machine_threads(routed.install_id, persona_id=routed.target)
        persona_id = routed.name

    from agent_runtime.agents import workspace_scope
    from agent_runtime.agents import PersonaInstanceStore, resolve_default_chat_session_id_for_instance, sender_scope_workspace_id
    from agent_runtime.vocabulary import canonical_persona_instance_id, safe_assignment_text
    from agent_runtime.chats import persona_chat_history_summary
    from agent_runtime.chat_turn import resolve_mission_chat_persona_id

    # Optional filter → the canonical persona the caller means (accepts a handle).
    # A bare persona id lists ALL of that persona's instances; a personainst_*
    # handle narrows to THAT specific instance.
    wanted_persona = None
    wanted_instance_id = None
    filter_token = str(persona_id or "").strip()
    if filter_token:
        try:
            wanted_persona = resolve_mission_chat_persona_id(filter_token, filter_token)
        except ValueError as exc:
            return refusal_json(safe_assignment_text(str(exc), limit=240), error_kind="unsupported_persona")
        filter_handle = _instance_handle(filter_token)
        if filter_handle is not None:
            wanted_instance_id = canonical_persona_instance_id(filter_handle, persona_id=wanted_persona)

    store = PersonaInstanceStore()
    instances = store.list_all()

    # The DEFAULT / bare-persona listing is the sender-scoped ADDRESSABLE roster:
    # each persona's canonical row is shadowed behind an in-scope placement, and
    # out-of-scope placements are hidden — so an agent is offered the deliberate
    # placements on its own level, not the plumbing canonical rows. Sender scope
    # comes from the caller's chat-root session (threaded from the registry
    # handler), falling back to the active workspace. An explicit personainst_*
    # filter (wanted_instance_id) is deliberate targeting and BYPASSES the shadow:
    # that exact instance stays listable cross-workspace (ruling — explicit handle
    # targeting is never shadowed).
    if wanted_instance_id is None:
        scope_workspace_id = sender_scope_workspace_id(
            requested_by_session, instance_store=store
        )
        instances = workspace_scope.addressable_roster(
            instances,
            scope_workspace_id=scope_workspace_id,
        )

    # Title / last-activity / message-count come from the SAME projection the
    # persona-chat-history frame uses; keyed by the session the row renders under.
    history_by_session: dict[str, dict] = {}
    try:
        for row in persona_chat_history_summary(persona_instances=instances, reader=reader):
            session_id = row.get("session_id")
            if session_id:
                history_by_session[session_id] = row
    except Exception:  # pragma: no cover - defensive; a projection glitch must not blank the list
        history_by_session = {}

    readable = None if reader is None else reader.readable(
        getattr(instance, "default_chat_session_id", None) for instance in instances)
    # ONE ROW PER INSTANCE: a persona can run more than one live instance
    # (canonical primary + placement-backed siblings). Each is addressed by its
    # OWN handle and threads its OWN default session — collapsing them to the
    # persona's canonical channel would make siblings unreachable/invisible.
    threads = []
    seen_handles: set[str] = set()
    for instance in instances:
        instance_persona = safe_assignment_text(getattr(instance, "persona_id", None), limit=160)
        instance_handle = safe_assignment_text(getattr(instance, "id", None), limit=160)
        if not instance_persona or not instance_handle:
            continue
        # Only real, reachable teammates: the address must resolve as an
        # agent_chat_send target (skips mothballed/unroutable rows honestly).
        try:
            reachable_persona = resolve_mission_chat_persona_id(instance_persona, instance_persona)
        except ValueError:
            continue
        if wanted_persona is not None and _canonical_persona_token(reachable_persona) != _canonical_persona_token(wanted_persona):
            continue
        if wanted_instance_id is not None and instance_handle != wanted_instance_id:
            continue
        if instance_handle in seen_handles:
            continue
        seen_handles.add(instance_handle)
        # Resolve THIS instance's default thread WITHOUT minting — honest "no
        # thread yet" when it has never chatted.
        session_id = resolve_default_chat_session_id_for_instance(
            store, persona_id=reachable_persona, persona_instance_id=instance_handle
        )
        # MUTATION: drop this and test_an_agent_reads_its_accounts_chats_alone's thread list names the other's chat.
        if readable is not None and session_id not in readable:
            session_id = None
        entry = {
            "persona_id": reachable_persona,
            "persona_instance_id": instance_handle,
            "display_name": safe_assignment_text(getattr(instance, "display_name", None), limit=120) or instance_handle,
            "handle": instance_handle,
            "session_id": session_id,
            "has_thread": bool(session_id),
            "here": True,
            # MUTATION: drop this and test_every_agent_list_and_detail_row_carries_its_address reddens.
            **persona_instance_address_field(instance_handle),
        }
        row = history_by_session.get(session_id) if session_id else None
        if row is not None:
            entry["title"] = row.get("title")
            entry["last_activity"] = row.get("updated_at")
            entry["message_count"] = row.get("message_count")
        threads.append(entry)

    threads.sort(key=lambda item: (0 if item["has_thread"] else 1, item["persona_id"], item["handle"]))
    return json.dumps({"ok": True, "count": len(threads), "threads": threads}, default=str)


def resolve_chat_lane_target(persona_id, *, requested_by_session=None, verb="agent_chat_open"):
    """Resolve a teammate address to THIS caller's chat lane with them.

    ONE authority for "which thread is *our* thread with this teammate", which
    ``agent_chat_open`` reads, pages and searches.

    Returns ``(target, refusal_json)``; exactly one of the two is ``None``.
    """

    from agent_runtime.agents import workspace_scope
    from agent_runtime.agents import PersonaInstanceStore, resolve_default_chat_session_id_for_instance, sender_scope_workspace_id
    from agent_runtime.vocabulary import canonical_chat_instance_id, safe_assignment_text
    from agent_runtime.chat_turn import resolve_mission_chat_persona_id

    target = str(persona_id or "").strip()
    if not target:
        return None, refusal_json(f"{verb} requires a persona_id.")
    try:
        resolved_persona = resolve_mission_chat_persona_id(target, target)
    except ValueError as exc:
        return None, refusal_json(
            safe_assignment_text(str(exc), limit=240), error_kind="unsupported_persona"
        )
    # A personainst_* handle targets THAT specific instance's thread (a persona may
    # run several) and is used as-is; a BARE persona id is resolved through the
    # sender-scoped addressable roster below (placements shadow canonical), not
    # collapsed straight onto the canonical channel. The handle is forwarded as
    # ``lane._instance_handle`` spells it: a model writes "@personainst_…", and the
    # raw spelling misses the instance (row
    # RT-FU-AN-AGENTS-THREAD-READ-OF-AN-AT-HANDLE-MISSES-THAT-AGENTS-THREAD).
    # MUTATION: forward ``target`` when this is not None and
    # test_an_at_handle_opens_that_agents_thread reddens.
    target_instance_id = _instance_handle(target)

    store = PersonaInstanceStore()

    # A BARE persona resolves through the sender-scoped ADDRESSABLE roster: a
    # single in-scope instance is the target, so "open your thread with qa"
    # reviews that instance's lane. With none (or two — which the send guard would
    # refuse) there is no thread: an agent's template has no hidden copy to fall
    # back on (RT-HERMES-STOPS-MAKING-A-HIDDEN-COPY-OF-EVERY-AGENT). An explicit
    # personainst_* handle is deliberate targeting and is used as-is.
    if target_instance_id is None:
        scope_workspace_id = sender_scope_workspace_id(
            requested_by_session, instance_store=store
        )
        addressable = workspace_scope.addressable_roster(
            (
                instance
                for instance in store.list_all()
                if getattr(instance, "persona_id", None) == resolved_persona
            ),
            scope_workspace_id=scope_workspace_id,
        )
        placements = list(addressable)
        if len(placements) == 1:
            target_instance_id = placements[0].id

    return (
        SimpleNamespace(
            persona=resolved_persona,
            instance_id=target_instance_id,
            handle=canonical_chat_instance_id(resolved_persona, target_instance_id),
            default_session=resolve_default_chat_session_id_for_instance(
                store, persona_id=resolved_persona, persona_instance_id=target_instance_id
            ),
            store=store,
        ),
        None,
    )


def agent_chat_open(*, persona_id, session_id=None, limit=20, query=None, before=None, requested_by_session=None):
    if scope_off():
        return refusal_json(
            "agent_chat is disabled on this runtime (HERMES_AGENT_CHAT_SCOPE=off). "
            "Tell the operator instead of retrying."
        )

    from agent_runtime.chats import persona_chat_session_search
    from agent_runtime.devices import read_chat_lane_tail

    # The one route, before anything looks at the target: an address on a paired machine reads there, a
    # malformed or foreign one refuses, and only a here address or a bare name reads this machine's lane.
    from agent_runtime.running_work.dispatch.agent_request_route import PeerTarget, RouteRefusal, route

    routed = route(persona_id)
    if isinstance(routed, RouteRefusal):
        extra = {"candidates": list(routed.candidates)} if routed.candidates else {}
        return refusal_json(routed.message, error_kind=routed.reason, target_persona=persona_id, **extra)
    if isinstance(routed, PeerTarget):
        return _remote_thread_read(routed, session_id=session_id, limit=limit)
    persona_id = routed.name

    # ONE implementation, two doors: this body and ``peer.thread.read`` both
    # call ``read_chat_lane_tail``. The lane guard is what stands between
    # "review our thread" and "read any transcript on this machine", and a
    # second copy of it for the far door would be a second place to widen it by
    # accident.
    data = read_chat_lane_tail(
        persona_id,
        session_id=session_id,
        limit=limit,
        requested_by_session=requested_by_session,
        before=before,
        read=partial(persona_chat_session_search, query=str(query)) if query else None,
        resolve_target=resolve_chat_lane_target,
    )
    return json.dumps(data, default=str)
