"""CLI adapters for model selection and persona skill defaults."""

from __future__ import annotations

from agent_runtime.agent_edits import write_model_settings
from agent_runtime.install_roots import attach_root_observability
from agent_runtime.runtime_config import load_agent_runtime_config
from agent_runtime.vocabulary import list_flag_or_absent
from hermes_cli.harness_parts.operation_result import emit_operation_result

__layer__ = "lanes"
__all__ = [
    "_cmd_persona_instance_set_model", "_cmd_persona_set_model", "_cmd_persona_set_skills",
    "command_edit_result", "_emit_settings",
]


def command_edit_result(method: str, params: dict) -> dict:
    """CLI flags use the same admission and exact subject checks as RPC."""
    from agent_runtime.agent_edits import apply_agent_edit
    from agent_runtime.agents import AgentEditRefused
    from hermes_cli.harness_parts.cli_authority import cli_authority

    from agent_runtime.install_roots import ensure_install_identity
    from agent_runtime.install_roots import roots

    # A local CLI process has no serve boot phase. Bootstrap the same durable
    # installation identity before admission. The authority re-reads it.
    ensure_install_identity(roots.store_root())
    try:
        return apply_agent_edit(method, {key: value for key, value in params.items() if value is not None},
                                authority=cli_authority(method).authority)
    except AgentEditRefused as exc:
        return {"ok": False, "error_code": exc.reason, "error": str(exc), **exc.data}
    except ValueError as exc:
        return {"ok": False, "error_code": "invalid_value", "error": str(exc)}


def _emit_settings(args, payload: dict, human: str | None = None) -> None:
    emit_operation_result(args, attach_root_observability(payload), human)


def _emit_model_command(args, *, instance: bool) -> int:
    params = {
        "model": getattr(args, "model", None), "provider": getattr(args, "provider", None),
        "reasoning_effort": getattr(args, "reasoning_effort", None), "issued_at": getattr(args, "issued_at", None),
        "use_default": bool(getattr(args, "use_default", False) or getattr(args, "use_profile_default", False)),
    }
    field = "persona_instance_id" if instance else "persona_id"
    params[field] = args.persona_instance_id if instance else args.persona_id
    try:
        data = write_model_settings(params, instance=instance, cfg=load_agent_runtime_config())
    except ValueError as exc:
        data = {"ok": False, "error": str(exc), "error_code": "invalid_value"}
    if not data["ok"]:
        _emit_settings(args, data, data["error"])
        return 2
    human = f"{data['status']}: {data[field]} model={data['effective_model']} provider={data['effective_provider']}"
    _emit_settings(args, data, human)
    return 0


def _cmd_persona_instance_set_model(args) -> int:
    from .chat_coordinator import instance_budget_refusal

    refusal = instance_budget_refusal(args, "persona.instance.set_model")
    if refusal is not None:
        _emit_settings(args, refusal, refusal.get("message") or refusal.get("status"))
        return 2
    return _emit_model_command(args, instance=True)


def _cmd_persona_set_model(args) -> int:
    return _emit_model_command(args, instance=False)


def _cmd_persona_set_skills(args) -> int:
    data = command_edit_result("runtime.persona.set_skills", {
        "persona_id": args.persona_id, "skills": list_flag_or_absent(args, "skills"),
        "clear_skills": bool(getattr(args, "clear_skills", False)), "issued_at": getattr(args, "issued_at", None),
    })
    if not data.get("ok"):
        _emit_settings(args, data)
        return 2
    skills = ",".join(row["pointer"] for row in data["skills"])
    _emit_settings(args, data, f"{data['status']}: {data['persona_id']} skills={skills or '(none)'}")
    return 0
