# Runtime/task/lane/worker/stream command bodies live here to keep harness.py focused on CLI wiring.
# `harness work` lives in work_commands.py and `harness verify` in verify_commands.py
# (the H2 sheet split, lane h10b-refac 2026-09-29).

# A real module (lane H1, 2026-09-24): it imports everything it reads, and a
# test patches a name HERE, where this module looks it up — never on
# ``hermes_cli.harness`` (W0-G4, tests/tooling/test_harness_namespace_is_thin.py).

from __future__ import annotations

import json
import sys

from agent_runtime.install_roots import paths
from agent_runtime.cli_format import emit_json
from agent_runtime.config import load_agent_runtime_config
from agent_runtime.decision_contract_registry import (
    contract_manifest,
)
from agent_runtime.events import EventLog
from agent_runtime.migrations import effective_config_summary, migration_status
from agent_runtime.observability import build_observability
from agent_runtime.provider_health import runtime_health
from agent_runtime.status import build_status

__layer__ = "lanes"
__all__ = [
    "_cmd_config",
    "_cmd_contracts_dump",
    "_cmd_health",
    "_cmd_migrate",
    "_cmd_observe",
    "_cmd_persona_chat_history",
    "_cmd_persona_instance_chat_bindings",
    "_cmd_persona_instance_reconcile",
    "_cmd_snapshot",
    "_cmd_status",
    "_cmd_stream",
    "_cmd_worktree_reap",
    "parse_snapshot_sections",
]



def _cmd_worktree_reap(args) -> int:
    from agent_runtime.delivery_directive import reap_orphan_worktrees

    data = reap_orphan_worktrees(
        min_age_seconds=int(getattr(args, "min_age_seconds", 3600) or 3600),
        dry_run=bool(getattr(args, "dry_run", False)),
        include_legacy_temp=bool(getattr(args, "include_legacy_temp", False)),
    )
    if getattr(args, "json", False):
        print(emit_json(data))
    else:
        dry_run = bool(data.get("dry_run"))
        action = "preview: would reap" if dry_run else "reaped"
        print(f"{action} {len(data.get('reaped') or [])} worktree(s); kept {len(data.get('kept') or [])}")
        for item in data.get("reaped") or []:
            captured = f" (diff -> {item['captured_patch']})" if item.get("captured_patch") else ""
            prefix = "would reap: " if dry_run else ""
            print(f"  - {prefix}{item['worktree']}{captured}")
    return 0


def _cmd_persona_instance_chat_bindings(args) -> int:
    """READ-ONLY: which persona instances point at a chat session SessionDB lost.

    H4 of ``docs/agent-runtime-harness/archive/realm-pull-live-projection.md``.
    This is the ONE question behind Mission Control's amber
    ``projection drops N`` chip when the reason code is ``session_not_in_db``:
    ``persona_chat_history`` is a READ-ONLY projection, so it can only hide the
    row and account a permanent parity drop, and until H3 the drop shipped with
    no sample at all. Answering it used to mean a Python join over a saved
    snapshot, or ``persona-instance reconcile --dry-run`` — a verb that DEFAULTS
    TO APPLY and runs five phases that archive rows, prune flow graphs and append
    events the moment the flag is forgotten.

    So this verb has no write mode to forget. It is phase 4's probe and nothing
    else, called with ``apply=False``, which the store method's own tests pin as
    writing no row and emitting no event.

    THE SKIP IS THE POINT, not an error path. ``repair_missing_chat_session_
    bindings`` fails closed unless THIS process explicitly named the head home
    (``HERMES_HEAD_HOME``, or a relay context): a maintenance verb run under a
    profile home probes that profile's POPULATED database and reads every
    operator chat as absent — the live 2026-07-25 incident cleared 10 healthy
    bindings exactly that way. A read-only view built on a misrouted database
    would not clear them, it would just NAME ten innocent instances, which is
    the same lie one step earlier. So the guard stays, the skip reason is
    printed with the way through, and the exit code says the question was not
    answered rather than answering "nothing is stale".

    Exit 0 = answered (whether or not anything is stale). Exit 1 = not answered.
    A zero for "I could not tell" is the silent drop this runtime keeps refusing.
    """

    from agent_runtime.persona_assignments import PersonaInstanceStore
    from agent_runtime.install_roots import attach_root_observability

    report = PersonaInstanceStore().repair_missing_chat_session_bindings(apply=False)
    skipped = report.get("skipped")
    # ``repaired`` is the report-only arm's list of CANDIDATES — nothing was
    # repaired here and the word at this surface says so.
    stale = list(report.get("repaired") or [])
    held = list(report.get("held") or [])
    # ``chat_scope`` is this verb's whole subject, stated on the wire. The
    # answer is a judgement about a SessionDB, so both of its shapes are read
    # off the head this process resolved: ``stale_count: 0`` is "clean" only if
    # the probed state.db is the operator's, and a named stale row is an
    # accusation against a live instance that is false the same way. ``source:
    # "ambient_home"`` beside either says nobody named the head (the 2026-08-12
    # ambient chat-history incident), the same tell ``persona-chat history``
    # stamps.
    data = attach_root_observability(
        {
            "read_only": True,
            "answered": skipped is None,
            "skipped": skipped,
            "stale": stale,
            "stale_count": len(stale),
            "held": held,
            "held_count": len(held),
        },
        chat_scope=True,
    )
    if getattr(args, "json", False):
        print(emit_json(data))
    elif skipped:
        print(
            f"chat bindings: NOT ANSWERED ({skipped}) — nothing was judged stale, "
            "and nothing was written."
        )
        if skipped == "head_home_not_authoritative":
            print(
                "  this process did not name the head home, so the session "
                "database it would probe is not provably the operator's. Re-run "
                "with HERMES_HEAD_HOME=<the head home> set."
            )
    else:
        print(
            f"chat bindings (read-only): stale={len(stale)} held={len(held)}; "
            "nothing was written"
        )
        for item in stale:
            print(
                f"  - stale: {item['persona_instance_id']} -> missing session "
                f"{item['session_id']} ({', '.join(item.get('cleared_fields') or [])})"
            )
        for item in held:
            print(
                f"  - held ({item['reason']}): {item['persona_instance_id']} "
                f"-> {item['session_id']}"
            )
        if stale:
            print(
                "  repair with: hermes harness persona-instance reconcile "
                "(this verb never writes)"
            )
    return 1 if skipped else 0


def _cmd_persona_instance_reconcile(args) -> int:
    from agent_runtime.persona_instance_identity import reconcile_persona_instances

    data = reconcile_persona_instances(apply=not bool(getattr(args, "dry_run", False)))
    if getattr(args, "json", False):
        print(emit_json(data))
    else:
        mode = "applied" if data["applied"] else "dry-run"
        print(
            f"persona-instance reconcile ({mode}): merged={data['merged_count']} "
            f"renamed={data['renamed_count']} skipped={data['skipped_count']} "
            f"pruned={data.get('pruned_count', 0)} held={data.get('held_count', 0)} "
            f"unplaced_pruned={data.get('unplaced_pruned_count', 0)} "
            f"unplaced_held={data.get('unplaced_held_count', 0)} "
            f"steering_repaired={data.get('steering_repaired_count', 0)} "
            f"chat_bindings_cleared={data.get('session_binding_repaired_count', 0)} "
            f"graphs_pruned={data.get('graphs_pruned_count', 0)} "
            f"graphs_held={data.get('graphs_held_count', 0)} "
            f"graph_steering_settled={data.get('graph_departed_steering_count', 0)} "
            f"task_bound_normalised={data.get('task_bound_normalised_count', 0)} "
            f"task_bound_archived={data.get('task_bound_archived_count', 0)} "
            f"adopted={data.get('adopted_count', 0)} "
            f"hidden_copies_archived={data.get('hidden_copies_archived_count', 0)} "
            f"hidden_copies_held={data.get('hidden_copies_held_count', 0)} "
            f"chat_only_copies_retired={data.get('chat_only_copies_retired_count', 0)} "
            f"unstamped_hidden_copies={len(data.get('unstamped_hidden_copies') or [])} "
            f"aliases={data['alias_count']}"
        )
        # Phase 7, the hidden-copy census: every ``personainst_<persona>`` row and its fate (adopted,
        # archived with its saved chats, held machine-local with its reason).
        for item in data.get("adoption") or []:
            reason = f" ({item['reason']})" if item.get("reason") else ""
            chats = f" saved_chats={item['saved_chats']}" if "saved_chats" in item else ""
            head = " per_profile_head" if item.get("per_profile_head") else ""
            print(f"  - {item['fate']}{reason}: {item['persona_instance_id']} "
                  f"holds={','.join(item['holds']) or '-'}{chats}{head}")
        # Phase 8, the chat-only cleanup: every adopted copy and its fate (retired, or kept with why).
        for item in data.get("cleanup") or []:
            reason = f" ({item['reason']})" if item.get("reason") else ""
            print(f"  - {item['fate']}{reason}: {item['persona_instance_id']} holds={','.join(item['holds']) or '-'}")
        for item in data["actions"]:
            print(f"  - {item['action']}: {item['from_id']} -> {item['to_id']}")
        for item in [*(data.get("task_bound_normalised") or []), *(data.get("task_bound_archived") or [])]:
            print(f"  - {item['action']}: {item['persona_instance_id']} (task={item['current_task_id']})")
        for item in data.get("pruned") or []:
            print(f"  - pruned ({item['reason']}): {item['persona_instance_id']}")
        for item in data.get("held") or []:
            print(f"  - held ({item['reason']}): {item['persona_instance_id']}")
        # Phase 2b, rendered as its own lane. The instance id alone is not the
        # operator's question here — "which floor did this character leave" is —
        # so the workspace rides the line.
        for item in data.get("unplaced_pruned") or []:
            print(
                f"  - pruned ({item['reason']}): {item['persona_instance_id']} "
                f"(no placement left in {item.get('workspace_id')})"
            )
        for item in data.get("unplaced_held") or []:
            print(
                f"  - unplaced held ({item['reason']}): {item['persona_instance_id']} "
                f"(in {item.get('workspace_id')})"
            )
        for item in data.get("unplaced_skipped") or []:
            # A skipped phase and a clean phase both print no prunes above. This
            # is the line that tells them apart, and it must never be silent:
            # the classifier refuses the whole phase on a short office read
            # because its central question is a NEGATIVE one.
            print(
                f"  - unplaced prune SKIPPED ({item['reason']}): the office store "
                "could not be enumerated completely, so no row was classified"
            )
        for item in data.get("steering_repairs") or []:
            print(
                f"  - steering repaired: {item['persona_instance_id']} "
                f"removed {item['missing_parent_ids']}"
            )
        for item in data.get("session_binding_repairs") or []:
            print(
                f"  - chat binding cleared: {item['persona_instance_id']} "
                f"-> missing session {item['session_id']} ({', '.join(item.get('cleared_fields') or [])})"
            )
        for item in data.get("session_binding_held") or []:
            print(
                f"  - chat binding held ({item['reason']}): {item['persona_instance_id']} "
                f"-> {item['session_id']}"
            )
        if data.get("session_binding_skipped"):
            print(f"  - chat binding repair skipped: {data['session_binding_skipped']}")
        # The graph-prune phase (6c5040ed2) archives owner-less runtime graphs
        # and emits `flow_graph.pruned`. It reported only through `--json` until
        # S28; a phase that moves files and appends events must be legible to the
        # operator reading the human render too.
        for item in data.get("graphs_pruned") or []:
            print(
                f"  - graph pruned ({item['reason']}): {item['graph_id']} "
                f"(drew {item.get('drawn_agent_count', 0)} agent(s))"
            )
        for item in data.get("graphs_held") or []:
            print(f"  - graph held ({item['reason']}): {item['graph_id']}")
        for item in data.get("graph_departed_steering") or []:
            if not item.get("changed"):
                continue
            print(
                f"  - graph steering settled: {item['persona_instance_id']} "
                f"-> removed {item['owner']} ({item['graph_id']})"
            )
    return 0


# S54 removed ``_archived_task_summary``: an archived-task formatter left over
# from the retired task surface.

# S42: ``_event_value`` (an Event field reader), ``_task_events`` (the
# ``EventLog().for_task`` page), ``_clear_task_recovery_markers`` (it mutated
# ``Task.harness_self_heal``, a record deleted in S8 — its own annotation named a
# type this scope cannot resolve), and ``_safe_operator_text`` were removed here:
# each had exactly one hit in the whole harness scope, its own ``def``.

# S13: ``_cancel_task_active_runs`` / ``_close_task_active_workers`` (mission-lane
# task teardown) and the ``_swarm_state_path`` / ``_read_swarm_state`` /
# ``_write_swarm_state`` trio (swarm_state.json, a lane-scheduler artifact) were
# removed here: after the mission-lane removal no harness verb, part, or test
# referenced any of them. swarm_state.json now has no reader and no writer.


def _cmd_status(args) -> int:
    # S28: the line used to open with `open_tasks=` / `running_runs=`. Both were
    # constants by construction on the producer side (see agent_runtime/status.py),
    # so the human render stopped reporting them rather than keep printing a
    # literal an operator would read as a measurement. The verb is unchanged.
    from agent_runtime.install_roots import attach_root_observability

    # ``chat_scope`` here is not chat data — it is this machine's ORIENTATION.
    # ``status`` is the verb an operator (and an agent) runs to ask "which
    # runtime am I talking to", and until the head home was a durable runtime
    # declaration (``config_declared``, 2026-08-13) the honest answer needed
    # the Launcher's spawn environment to be visible. Now the winning rung
    # says it: ``source: "config_declared"`` means the runtime declared its own
    # head, ``ambient_home`` means nobody did and the answer is a guess.
    data = attach_root_observability(build_status(), chat_scope=True)
    _attach_runtime_service_blocks(
        data, prune_stale=bool(getattr(args, "prune_stale", False))
    )
    if args.json:
        print(emit_json(data))
    else:
        build = data.get("runtime_build") or {}
        commit = build.get("commit_short") or "unknown"
        dirty = "+dirty" if build.get("dirty") else ""
        print(
            f"open_incidents={data['open_incidents']} dirty={data['dirty_summary']} "
            f"runtime_health={data['runtime_health']['ok']} "
            f"build={commit}{dirty} serves={_serves_render(data)}"
        )
    return 0


def _serves_render(data: dict) -> str:
    """``<live>/<entries>`` when the registry was READ; else why it was not.

    S28's rule, applied to the field that arrived after it: no constant dressed
    as a count. When ``_attach_runtime_service_blocks`` cannot read the serve
    registry it sets ``serve_instances`` to ``[]`` plus a typed
    ``serve_instances_error`` — the ``--json`` consumer sees both, but the
    human line rendered ``serves=0/0``, which is not a degraded measurement, it
    is a measurement that never happened claiming the most reassuring possible
    value ("no serves, all accounted for"). An operator debugging a serve that
    will not appear would read the registry failure as an empty registry.
    """

    error = data.get("serve_instances_error")
    if error:
        kind = "unknown"
        if isinstance(error, dict):
            kind = str(error.get("error_kind") or "unknown")
        return f"unavailable({kind})"
    instances = data.get("serve_instances") or []
    live = sum(1 for row in instances if row.get("classification") == "live")
    return f"{live}/{len(instances)}"


def _attach_runtime_service_blocks(data: dict, *, prune_stale: bool) -> None:
    """Stamp ``runtime_build`` + ``serve_instances`` onto a status envelope.

    The two questions a durable runtime-root service makes newly askable, and
    which nothing on this machine could answer before: *what code is answering
    me*, and *how many serves are running against this root*.

    ``runtime_build`` is the build of the PROCESS THAT ANSWERED — which is the
    point, not a caveat. Run as a plain CLI it reports the install; answered
    through ``harness serve`` it reports the SERVICE, because the handler runs
    inside the serve process. ``answered_by`` says which, so an operator
    comparing the two readings sees a service pinned to older code. That
    provenance comes from ``current_serve_request_id()`` — the one honest
    "did this arrive via serve" fact (two proxies for it have already been
    retired for impersonating it; see its docstring).

    ``serve_instances`` is reported, never silently repaired: stale entries
    stay visible until ``--prune-stale`` deletes the provably-dead ones and
    says exactly which. A plain ``harness status --json`` is cacheable inside
    serve for up to 20s, so its instance list can be that stale (the exit
    frame's ``served_from_cache`` discloses it); the ``--prune-stale`` argv
    does not match the cacheable shape at all, so a prune is always freshly
    computed and never itself cached.

    Additive and fail-open: each block degrades to a typed error marker rather
    than raising, because a diagnostic that can fail the verb it instruments is
    worse than no diagnostic. Function-local imports, like the rest of this file.
    """

    try:
        from agent_runtime.install_roots import build_stamp
        from hermes_cli.harness_parts.serve import current_serve_request_id

        data["runtime_build"] = {
            **build_stamp().payload(),
            "answered_by": "serve" if current_serve_request_id() else "cli",
        }
    except Exception as exc:
        data["runtime_build"] = {"error_kind": type(exc).__name__}

    try:
        from agent_runtime.serve_registry import (
            list_serve_instances,
            prune_stale_serve_instances,
        )

        root = paths.store_root()
        if prune_stale:
            data["serve_instances_pruned"] = prune_stale_serve_instances(root)
        data["serve_instances"] = list_serve_instances(root)
    except Exception as exc:
        data["serve_instances"] = []
        data["serve_instances_error"] = {"error_kind": type(exc).__name__}


def _cmd_health(args) -> int:
    data = runtime_health()
    if args.json:
        print(emit_json(data))
    else:
        issue_count = len(data.get("issues") or [])
        print(f"runtime_health={data['ok']} interpreter={data['interpreter']} issues={issue_count}")
    return 0


def _cmd_config(args) -> int:
    data = effective_config_summary(load_agent_runtime_config())
    print(emit_json(data) if args.json else f"config valid={data['validation']['ok']} schema={data['schema_version']}")
    return 0 if data["validation"]["ok"] else 2


def _cmd_migrate(args) -> int:
    data = migration_status()
    data["check_only"] = bool(getattr(args, "check", False))
    print(emit_json(data) if args.json else f"migrations pending={data['pending']} schema={data['current_schema_version']}")
    return 0 if not data.get("pending") else 2


def _cmd_observe(args) -> int:
    # S28: the `tasks=[]` / `proofs=[]` / `daemon_status=None` keywords were the
    # literals holding three dead parameters open on `build_observability`; they
    # and everything they alone fed are gone. The unread `load_agent_runtime_config`
    # call went with them — it was assigned and never used.
    runs = []
    incidents = []
    execution_mode = "manual"
    data = build_observability(
        runs=runs,
        incidents=incidents,
        events=EventLog().tail(20),
        execution_mode=execution_mode,
    )
    print(emit_json(data) if args.json else f"observability={data['health']['status']} interventions={len(data['interventions'])}")
    return 0


def _cmd_contracts_dump(args) -> int:
    manifest = contract_manifest()
    if args.json:
        print(emit_json(manifest))
    else:
        print(f"contracts schema={manifest['schema_version']} hash={manifest['contract_hash'][:16]}")
    return 0


# S13: ``_cmd_agents`` was defined but wired to no parser; ``harness agent list``
# (_cmd_agent_list) is the live, richer implementation of the same listing.


# S42: ``_safe_issue_summary`` (an issue-discovery row projection) and the
# ``_incident_history_row`` / ``_incident_cursor_ts`` pair (incident paging)
# were removed here. Their readers were the mission-record verbs S8/S9 deleted;
# the cursor helper's only caller was the row helper, so the pair went as one.


def _cmd_persona_chat_history(args) -> int:
    """Paged on-demand read of one persona chat session's message tail — the
    fetch that replaces the tail S2 evicts from the frame. The frame carries the
    recency pointer (session id + anchors); this returns the messages."""

    from agent_runtime.chat_verbs.history import persona_chat_history_page

    # ``chat_scope`` is the incident tell: a ``count: 0`` envelope says WHICH
    # state.db it read (see ``agent_runtime.chat_verbs.history``).
    data = persona_chat_history_page(
        args.session_id, limit=getattr(args, "limit", 40), before=getattr(args, "before", None)
    )
    if getattr(args, "json", False):
        print(emit_json(data))
    elif data.get("ok") is False:
        # A read that FAILED must never render as "no messages" — that is the
        # exact sentence that makes an operator conclude the transcript is gone.
        detail = str(data.get("error") or "").strip()
        print(
            f"could not read {args.session_id}: {data.get('error_kind') or 'error'}"
            + (f" — {detail}" if detail else "")
        )
    else:
        lines = []
        for message in data.get("messages") or []:
            text = str(message.get("text") or "").splitlines()
            head = text[0][:120] if text else ""
            lines.append(f"{message.get('timestamp') or '-'} {message.get('role')}: {head}")
        print("\n".join(lines) if lines else f"no messages for {args.session_id}")
    return 0 if data.get("ok") is not False else 2


def _cmd_persona_chat_tool_io(args) -> int:
    """One tool call's full input and result, joined by ``tool_call_id`` — see
    :func:`agent_runtime.chat_verbs.history.persona_chat_tool_io`."""

    from agent_runtime.chat_verbs.history import persona_chat_tool_io

    data = persona_chat_tool_io(args.session_id, args.tool_call_id, offset=getattr(args, "offset", 0))
    if getattr(args, "json", False):
        print(emit_json(data))
    else:
        for kind in ("tool_input", "tool_result"):
            half = data.get(kind) or {}
            if half.get("ok"):
                more = f" (more from --offset {half['next_offset']})" if half.get("next_offset") is not None else ""
                print(f"{kind} [{half.get('total_chars')} chars]{more}:\n{half.get('text') or ''}")
            else:
                print(f"{kind}: unavailable ({half.get('error_kind') or 'error'})")
    return 0 if data.get("ok") else 2


#: The ONE value ``parity.frame_source`` can now carry, and the reason it still
#: rides the envelope at all.
#:
#: STAGE 6 (2026-08-22) retired the ``read_model.db`` cache lane, so the three
#: sources this field used to distinguish — ``built`` / ``cache`` /
#: ``cache_miss_rebuilt`` — collapse to one: every frame is BUILT. The key is
#: kept because removing a key from the envelope is a contract change, and the
#: additive wire rule cuts only one way; a consumer that branches on
#: ``frame_source`` keeps reading the value it always read on this path.
#:
#: It is NOT a constant masquerading as a measurement: the serve lane stamps its
#: own provenance onto the same envelope through ``core_cache.label_core``
#: (``core_source`` / ``core_stale``), which is where "where did this core come
#: from" is answered for the path that actually has more than one answer.
_SNAPSHOT_FRAME_SOURCE = "built"


def _cmd_snapshot(args) -> int:
    # Function-local import, like the rest of this file.
    from agent_runtime.snapshot.build import build_snapshot

    # STAGE 6: this used to go through ``read_model.resolve_snapshot_frame``,
    # which built the full core FIRST and only then decided whether to serve a
    # cached frame instead — so ``FrameSource.CACHE`` cost one full build plus a
    # database read, and the database it read was never populated on any machine
    # that had not run this verb by hand. Straight to the builder now.
    frame = build_snapshot()
    parity = frame.get("parity")
    if not isinstance(parity, dict):
        parity = {}
        frame["parity"] = parity
    parity["frame_source"] = _SNAPSHOT_FRAME_SOURCE
    sections = getattr(args, "only", None)
    if sections is not None:
        # Checked against the BUILT frame's own keys, not a list typed here: the
        # builder adds keys in several passes, and a copy of that set would be
        # free to disagree with it. The price is one build per refused request.
        unknown = [name for name in sections if name not in frame]
        if unknown:
            from hermes_cli.harness_support import emit_harness_error

            # ``message=`` passes the text whole: the default path cuts at 300
            # characters, which drops most of the section list — the one part
            # the caller needs to correct the request. Frame keys are code
            # identifiers, never user data or paths.
            refusal = (
                f"unknown snapshot section(s): {', '.join(unknown)}; "
                f"the frame's sections are: {', '.join(sorted(frame))}"
            )
            return emit_harness_error(
                ValueError(refusal), args=args, message=refusal, reason="unknown_snapshot_section"
            )
        frame = {name: frame[name] for name in frame if name in sections}
    print(
        emit_json(frame)
        if args.json
        else f"snapshot built (frame_source={_SNAPSHOT_FRAME_SOURCE})"
    )
    return 0


def parse_snapshot_sections(raw: str) -> tuple[str, ...]:
    """``--only`` value → the requested top-level frame keys, deduplicated, in the order given.

    An empty selection (``--only ""`` / ``--only ,``) is refused at parse time: an
    empty frame is never what a caller meant. Whether each name EXISTS is decided
    against the built frame in :func:`_cmd_snapshot`.
    """

    import argparse

    names = tuple(dict.fromkeys(part.strip() for part in str(raw).split(",") if part.strip()))
    if not names:
        raise argparse.ArgumentTypeError("--only needs at least one section name")
    return names


def _cmd_stream(args) -> int:
    from agent_runtime.patch_coverage import parse_fold_entities_option
    from agent_runtime.stream import log_stream_attach, log_stream_detach, stream_frames
    from agent_runtime.serde import to_jsonable

    from hermes_cli.harness_parts.serve.frames import current_serve_request_id

    # A standalone process rides the live serve's build instead of paying a
    # second cold core (h-boot-pileup; see ``stream_relay``). Inside the serve
    # the request id is bound and the serve IS the builder.
    if current_serve_request_id() is None:
        from hermes_cli.harness_parts.stream_relay import relay_stream_via_serve

        relayed = relay_stream_via_serve(args)
        if relayed is not None:
            return relayed

    # The third attachment path, named like the other two (EG-2.1). A terminal
    # tailing the stream is a full subscriber of the same producer, and it paid
    # for builds nobody could attribute to it: the serve child's log showed the
    # builds and never the attachments.
    # Which serve request and connection the reader belongs to, on the attach AND
    # the detach line: a reader that outlived its client (runtime row 2026-10-15,
    # four attaches beside the hub, two still framing turns minutes later) is
    # otherwise unattributable from the log.
    from hermes_cli.harness_parts.serve.queued_turn_origin import send_origin

    reader = {
        "request": current_serve_request_id(),
        "connection": send_origin().get("owner"),
        "max_frames": getattr(args, "max_frames", None),
    }
    log_stream_attach(
        op="harness_stream",
        purpose="cli_stream",
        resync=bool(getattr(args, "resync", False)),
        **reader,
    )
    frames_written = 0
    end = "returned"
    try:
        for frame in stream_frames(
            poll_interval_seconds=float(getattr(args, "poll_interval", 0.25) or 0.25),
            heartbeat_interval_seconds=float(getattr(args, "heartbeat_interval", 5.0) or 5.0),
            # 0 disables the settle window; None/absent (old Namespace shapes)
            # keeps the coalescing default.
            delta_debounce_seconds=max(
                0.0, float(getattr(args, "delta_debounce_ms", 200) or 0) / 1000.0
            ),
            max_frames=getattr(args, "max_frames", None),
            # S6: a reconnecting client that lost its fold base asks for a fresh
            # full-core baseline before it folds any patch (else it would fold
            # onto stale/absent state). Off by default → normal patch/delta lane.
            resync=bool(getattr(args, "resync", False)),
            # The client's fold-capability declaration. ``getattr`` defaults to
            # None — an old Namespace shape without the flag says NOTHING, which
            # resolves to the historical {persona_instance, incident} and is
            # exactly today's wire. An empty STRING is a different statement
            # ("I fold nothing") and `parse_fold_entities_option` keeps the two
            # apart all the way down.
            fold_entities=parse_fold_entities_option(getattr(args, "fold_entities", None)),
            # Explicit rather than defaulted: this IS the caller the default was
            # named for, and stating it here is what keeps the default from
            # becoming a place a second caller can hide.
            caller="cli",
            # The argv lane exists to feed a consumer that PAINTS — the
            # launcher's read model, or an operator's terminal. Unconditionally
            # True: whether this particular request has ROOM for a stale frame
            # ahead of the authoritative one is a budget question, and
            # ``stream_frames`` owns it (``_is_one_shot``) so the rule holds for
            # every caller rather than only for the one that happens to parse
            # ``--max-frames``.
            wants_stale_first=True,
        ):
            sys.stdout.write(json.dumps(to_jsonable(frame), ensure_ascii=False, separators=(",", ":")) + "\n")
            sys.stdout.flush()
            frames_written += 1
    except KeyboardInterrupt:
        end = "interrupted"
        return 0
    except BaseException as exc:
        end = f"raised:{type(exc).__name__}"
        raise
    finally:
        from agent_runtime.request_control import request_cancelled

        if end == "returned" and request_cancelled():
            end = "cancelled"
        log_stream_detach(op="harness_stream", purpose="cli_stream", end=end,
                          frames=frames_written, **reader)
    return 0


# STAGE 6 (2026-08-22): ``_cmd_rebuild_read_model`` and ``_cmd_read_projection``
# stood here, the handlers behind ``harness rebuild-read-model`` and
# ``harness read``. They were the whole production caller set of
# ``agent_runtime/read_model.py`` and ``agent_runtime/projector.py``; both
# modules are deleted and both verbs are unregistered in ``harness.py``. See
# that registration site for the ruling.
