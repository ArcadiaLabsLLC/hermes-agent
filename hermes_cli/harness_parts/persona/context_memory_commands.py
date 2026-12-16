"""CLI flags for the agent’s context-file and memory settings."""
from __future__ import annotations

from .model_and_skills_commands import _emit_settings, command_edit_result

__layer__ = "lanes"
__all__ = ["_cmd_persona_set_context"]


def _switch_value(raw, key: str):
    """``on``/``off`` (argv) or a bool (wire) -> bool; ``None`` when not given. Anything else refuses."""

    if raw is None or isinstance(raw, bool):
        return raw
    text = str(raw).strip().lower()
    if text in ("on", "true"):
        return True
    if text in ("off", "false"):
        return False
    raise ValueError(key)


def _cmd_persona_set_context(args) -> int:
    try:
        data = command_edit_result("runtime.persona.set_context", {
            "persona_id": args.persona_id,
            "core_context_files": _switch_value(getattr(args, "core_context_files", None), "core_context_files"),
            "profile_memory": _switch_value(getattr(args, "profile_memory", None), "profile_memory"),
        })
    except ValueError as exc:
        data = {"ok": False, "error_code": "invalid_value", "error": f"--{str(exc).replace('_', '-')} takes on or off"}
    if not data.get("ok"):
        _emit_settings(args, data)
        return 2
    switches = " ".join(f"{key}={'on' if on else 'off'}" for key, on in data["switches"].items())
    _emit_settings(args, data, f"applied: {data['persona_id']} {switches}")
    return 0
