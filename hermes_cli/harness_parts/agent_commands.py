"""``hermes harness agent list`` / ``set-profile``: the agent-definition rows.

Separate because an agent definition row joins persona and profile bindings,
which no other verb family reads together.
"""

from __future__ import annotations

from agent_runtime.install_roots import attach_root_observability
from agent_runtime.vocabulary import list_envelope, object_envelope, sort_rows
from hermes_cli.harness_parts.operation_result import emit_envelope

__layer__ = "lanes"
__all__ = [
    "_cmd_agent_list",
    "_cmd_agent_set_profile",
]


def _cmd_agent_list(args) -> int:
    """The rows ``runtime.persona.list`` answers (one feature-door read), as the roster the active runtime holds."""

    from agent_runtime.agent_lifecycle import put_away_agents_of_deleted_profiles
    from agent_runtime.agent_views import read_persona_list
    from agent_runtime.prompt_observability import _SkillObservabilityResolver

    put_away_agents_of_deleted_profiles()
    rows = read_persona_list(skill_resolver=_SkillObservabilityResolver(root_registries=None))["agents"]
    envelope = attach_root_observability(list_envelope("agent", sort_rows(rows, getattr(args, "sort", None))))
    emit_envelope(envelope, args=args)
    return 0


def _cmd_agent_set_profile(args) -> int:
    """`harness agent set-profile` — the ONE persona⇄profile rebind door.

    The parser opts this verb into the ``dry_run`` control explicitly; it is
    READ here and threaded into the store chokepoint, which validates
    fully, writes nothing and emits nothing on a preview. A mutation verb that
    ignores the flag silently mutates on a preview — this repo has shipped that
    bug twice (the 2026-07-17 office verb family).
    """

    from agent_runtime.agent_edits import PersonaProfileRebindError, rebind_persona_profile
    from agent_runtime.realm_sync import resolve_realm_sync_artifacts

    dry_run = bool(getattr(args, "dry_run", False))
    try:
        result = rebind_persona_profile(
            str(getattr(args, "persona_id", "") or ""),
            profile=str(getattr(args, "profile", "") or ""),
            realm_artifacts=resolve_realm_sync_artifacts,
            dry_run=dry_run,
            actor=str(getattr(args, "requested_by", None) or "operator"),
        )
    except PersonaProfileRebindError as exc:
        data = {
            "ok": False,
            "error_code": exc.code,
            "error": str(exc),
            **exc.details,
            "dry_run": dry_run,
            "next_expected": "fix the arguments and retry; no agent binding was changed",
        }
        emit_envelope(object_envelope("agent_profile_rebind", data), args=args, default_output="json")
        return 2
    emit_envelope(object_envelope("agent_profile_rebind", result), args=args, default_output="json")
    return 0
