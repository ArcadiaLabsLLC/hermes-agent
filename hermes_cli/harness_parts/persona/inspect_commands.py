"""Read-only persona verbs: list, show, tool-diff, and the permission/assignment views.

Separate because nothing here writes a chat or starts a turn; the one write
(``permission set`` and the assignment task-id migration) is a store call.
"""

from __future__ import annotations

from hermes_cli.harness_parts.operation_result import emit_operation_result

from agent_runtime.vocabulary import emit_json
from agent_runtime.runtime_config import load_agent_runtime_config
from agent_runtime.agents import ensure_persisted_personas
from agent_runtime.chat_history import chat_level_refusal, resolve_instance
from agent_runtime.agent_views import persona_instance_summary
from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.chat_tools import (
    is_profile_subject, persona_tool_diff, profile_permission_preview, profile_subject_name, set_chat_permission)
from agent_runtime.agent_readiness import profile_readiness_for_visibility
from hermes_cli.harness_parts.errors import emit_harness_error
from agent_runtime.agents import persona_by_id

__layer__ = "lanes"
__all__ = [
    "_cmd_persona_instance_detail",
    "_cmd_persona_list",
    "_cmd_persona_permission_set",
    "_cmd_persona_show",
    "_cmd_persona_tool_diff",
]


def _cmd_persona_list(args) -> int:
    cfg = load_agent_runtime_config()
    store = PersonaInstanceStore()
    personas = ensure_persisted_personas(cfg)
    personas_by_id = {str(getattr(persona, "id", "") or ""): persona for persona in personas}
    # S56 made the roster unconditional; the two `enterprise_worker_sessions`
    # gates went with the block, and S56 kept `feature_enabled` /
    # `assignment_store_enabled` on the reply "so operator tooling that reads
    # them keeps parsing". A 2026-08-31 trace found no such reader: not in this
    # repo (the only other `feature_enabled` is skills-sync's, a different key
    # on a different reply) and not in the launcher, whose `lib/` never names
    # either and whose CLI contract dump covers argv only. Both were therefore
    # constants that no one read and that could only ever say `true` — the same
    # always-true shape AX2 took off the snapshot wire in `s76` — so they are
    # gone from this reply too. The keys a caller actually branches on (`ok`,
    # the rows) are untouched.
    instances = store.list_all()
    data = {
        "persona_instances": [
            persona_instance_summary(
                instance,
                personas_by_id.get(str(getattr(instance, "persona_id", "") or "")),
                roster=ensure_persisted_personas,
            )
            for instance in instances
        ],
    }
    if args.json:
        print(emit_json(data))
    else:
        for instance in data["persona_instances"]:
            print(f"{instance['persona_instance_id']}: {instance['display_name']} state={instance['state']}")
    return 0


def _cmd_persona_show(args) -> int:
    cfg = load_agent_runtime_config()
    personas = ensure_persisted_personas(cfg)
    personas_by_id = {str(getattr(persona, "id", "") or ""): persona for persona in personas}
    value = str(args.persona_id_or_instance_id or "").strip()
    # ONE resolver for "which instance does this token name": the harness
    # query core's, which the `harness query` verb and the in-turn tool use too.
    instance = resolve_instance(value)
    if instance is None:
        data = {"ok": False, "error": f"persona instance not found: {value}"}
        print(emit_json(data) if args.json else data["error"])
        return 2
    data = {
        "ok": True,
        "persona_instance": persona_instance_summary(
            instance,
            personas_by_id.get(str(getattr(instance, "persona_id", "") or "")),
            roster=ensure_persisted_personas,
        ),
    }
    if args.json:
        print(emit_json(data))
    else:
        summary = data["persona_instance"]
        print(f"{summary['persona_instance_id']}: {summary['display_name']} state={summary['state']}")
    return 0


def _profile_subject_refusal(args) -> bool:
    """A ``profile:<name>`` subject naming no live profile: refuse it, like an unknown persona."""
    from hermes_cli.profiles import profile_exists

    if profile_exists(profile_subject_name(str(args.persona_id))):
        return False
    data = {"ok": False, "error": f"profile not found: {profile_subject_name(str(args.persona_id))}"}
    emit_operation_result(args, data, data["error"])
    return True


def _cmd_profile_permission_preview(args) -> int:
    """A PROFILE conversation's preview (D2.07 decision 7): the mode and its blocked names."""
    if _profile_subject_refusal(args):
        return 2
    emit_operation_result(args, profile_permission_preview(
        str(args.persona_id), session_id=str(args.session_id or ""), permission_mode=str(args.permission_mode or "")))
    return 0



def _cmd_persona_tool_diff(args) -> int:
    if is_profile_subject(str(args.persona_id or "")):
        return _cmd_profile_permission_preview(args)
    cfg = load_agent_runtime_config()
    persona = persona_by_id(cfg, str(args.persona_id or ""))
    if persona is None:
        data = {"ok": False, "error": f"persona not found: {args.persona_id}"}
        emit_operation_result(args, data, data["error"])
        return 2
    # No flag ⇒ the RUNTIME DEFAULT, so the preview describes what a real turn
    # gets. Hardcoding ``profile_default`` here would have made every preview
    # report the bounded shape while every turn ran under the configured default.
    data = persona_tool_diff(
        persona,
        session_id=args.session_id,
        permission_mode=str(args.permission_mode or ""),
        repo_scope=args.repo_scope,
        workdir=args.workdir,
        explain_mcp=bool(getattr(args, "explain_mcp", False)),
        explain_envelope=bool(getattr(args, "explain_envelope", False)),
        profile_readiness=profile_readiness_for_visibility(persona),
    )
    visibility, surface = data["tool_visibility"], data["tool_surface"]
    if args.json:
        emit_operation_result(args, data)
    else:
        print(_surface_headline(visibility, surface))
        for line in _surface_lines(surface):
            print(line)
        # S0a A2: say WHERE the capability came from. Before this, an operator
        # reading a preview had no way to tell a profile declaration from the
        # lane default. (The persona-level ``toolsets`` list it also flagged was
        # deleted 2026-10-08; config refuses the key.)
        declaration = visibility.get("toolset_declaration") or {}
        if declaration:
            declared = ", ".join(declaration.get("declared") or []) or "-"
            where = declaration.get("config_path") or "no profile config"
            print(f"toolsets: {declared} ({declaration.get('source')}, {where})")
        if data["undeclared_registered_toolsets"]:
            print(
                "registered but declared by no profile: "
                + ", ".join(data["undeclared_registered_toolsets"])
            )
        envelope = data.get("terminal_envelope")
        if envelope is not None:
            from agent_runtime.chat_tools import (
                render_terminal_envelope_explanation,
            )

            for line in render_terminal_envelope_explanation(envelope):
                print(line)
        admission = data.get("mcp_admission")
        if admission is not None:
            print(
                f"mcp admission ({admission['lane']}, role={admission['role']}, "
                f"mode={admission['permission_mode']}): "
                f"{'enabled' if admission['enabled'] else 'DISABLED'}"
            )
            print(f"  requested: {', '.join(admission['requested']) or '-'}")
            print(f"  admitted:  {', '.join(admission['admitted']) or '-'}")
            # What would actually REGISTER. An empty include is the launcher's
            # full-capability glob ("everything this server advertises"), not an
            # empty admission — say which, or the operator has to infer it.
            for server, include in sorted((admission.get("tool_include") or {}).items()):
                shape = (
                    f"{len(include)} tool(s): {', '.join(include)}"
                    if include
                    else "every tool the server advertises (no include filter)"
                )
                print(f"  include {server}: {shape}")
            for row in admission["denied"]:
                print(f"  denied {row['server']} ({row['code']}): {row['summary']}")
        if visibility["blocked_tools"]:
            print("blocked:")
            for item in visibility["blocked_tools"]:
                print(f"  {item['name']} ({item['reason']})")
        # A declared-but-unregistered capability is a real gap in what this
        # persona can do here. Printing it beside the tool count is what stops
        # the count from being read as the whole story.
        for failure in visibility.get("requirement_failures") or []:
            print(f"requirement failure: {failure.get('code')}")
            print(f"  {failure.get('summary')}")
            if failure.get("fix_hint"):
                print(f"  fix: {failure['fix_hint']}")
    return 0


def _surface_headline(visibility: dict, surface: dict) -> str:
    counts = surface.get("counts") or {}
    head = f"{visibility['persona_id']}: "
    if not counts:
        return head + (
            f"{visibility['final_tool_count']} tools callable by name "
            f"(tool surface unavailable: {surface.get('unavailable') or 'unknown'})"
        )
    return head + (
        f"{counts.get('eager', 0)} eager · {counts.get('deferred', 0)} deferred · "
        f"{counts.get('unavailable', 0)} unavailable · {counts.get('blocked', 0)} blocked "
        f"({visibility['final_tool_count']} callable by name)"
    )


def _surface_lines(surface: dict) -> list[str]:
    """Each non-eager group, one line per reason: what moved the names and where to change it."""

    lines: list[str] = []
    for state in ("deferred", "unavailable", "blocked"):
        by_reason: dict[str, list[str]] = {}
        via: dict[str, str] = {}
        for name, row in sorted((surface.get(state) or {}).items()):
            reason = str((row or {}).get("reason") or "unexplained")
            by_reason.setdefault(reason, []).append(name)
            if (row or {}).get("restorable_via"):
                via[reason] = row["restorable_via"]
        for reason, names in sorted(by_reason.items()):
            where = f" [{via[reason]}]" if reason in via else ""
            lines.append(f"{state} ({reason}){where}: {', '.join(names)}")
    for item in surface.get("degraded") or []:
        lines.append(f"tool surface degraded: {item}")
    return lines


def _cmd_persona_permission_set(args) -> int:
    profile = is_profile_subject(str(args.persona_id or ""))
    if profile:
        if _profile_subject_refusal(args):
            return 2
        persona = None
        subject = str(args.persona_id)
    else:
        cfg = load_agent_runtime_config()
        persona = persona_by_id(cfg, str(args.persona_id or ""))
        if persona is None:
            data = {"ok": False, "error": f"persona not found: {args.persona_id}"}
            emit_operation_result(args, data, data["error"])
            return 2
        subject = persona.id
    # MUTATION: skip this and test_how_much_a_realms_agent_may_do's terminal sets the mode.
    if (reason := chat_level_refusal(str(args.session_id or ""))) is not None:
        data = {"ok": False, "error": reason}
        emit_operation_result(args, data, f"{reason}: only someone who may publish the agent's realm sets this")
        return 2
    data = set_chat_permission(
        subject, persona, session_id=str(args.session_id or ""), mode=str(args.mode or ""),
        reason=str(args.reason or ""), expires_at=args.expires_at,
        ttl_seconds=getattr(args, "ttl_seconds", None), turns=getattr(args, "turns", None))
    record = data["permission"]
    if args.json:
        emit_operation_result(args, data)
    else:
        print(f"{record['persona_id']}: {record['session_id']} mode={record['mode']}")
    return 0


def _cmd_persona_instance_detail(args) -> int:
    """Serve the persona-instance tool detail evicted from the frame (residue-slim
    R2), rebuilt read-only from the stores so the launcher's visibility dialog
    fetches identical bytes on open. A miss is an honest ``not_found``, never a
    fabricated empty payload."""

    from agent_runtime.agent_views import persona_instance_detail_for_id

    entity_id = str(getattr(args, "instance_id", "") or "")
    detail = persona_instance_detail_for_id(entity_id)
    if detail is None:
        return emit_harness_error(
            ValueError(f"persona-instance '{entity_id}' did not resolve"),
            args=args,
            code="not_found",
        )
    print(emit_json(detail))
    return 0
