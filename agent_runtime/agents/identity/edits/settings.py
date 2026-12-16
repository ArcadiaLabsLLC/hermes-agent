"""Exact-target persistence for agent settings after identity admission.

The model clock and persona skill clock are independent. An omitted list never
clears skills. The CLI and RPC hand this owner the same typed values.
"""
from __future__ import annotations

from datetime import UTC, datetime

from agent_runtime.agents.create.agent_create.roster import persona_by_id
from agent_runtime.agents.identity.agent_store import AgentStore
from agent_runtime.agents.identity.edits.contracts import AgentEditRefused, BODIES, Edit, fingerprint
from agent_runtime.agents.identity.edits.receipts import guard_preimage
from agent_runtime.agents.identity.persona_assignments.errors import StaleModelOverrideWrite
from agent_runtime.agents.identity.persona_assignments.profile import _as_utc, safe_skill_overrides
from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore
from agent_runtime.agents.identity.persona_assignments.summary import persona_instance_summary
from agent_runtime.agents.identity.roster import ensure_persisted_personas
from agent_runtime.agents.locations import agent_path, persona_instance_path
from agent_runtime.chats import log_model_selection, safe_chat_model_override_value
from agent_runtime.install_roots import attach_root_observability
from agent_runtime.providers import model_api_mode
from agent_runtime.skills import resolve_skill_pointer, skill_pointers
from agent_runtime.store import load_agent_runtime_config
from agent_runtime.vocabulary import NotFound, read_json, safe_assignment_text, safe_assignment_token, skill_pointer_row, to_jsonable

__layer__ = "lanes"
__all__ = ["exact_persona_settings_target", "validate_settings", "write_model_settings", "write_settings"]


CONTEXT_SWITCHES = {
    "core_context_files": "include_core_context_files",
    "profile_memory": "include_profile_memory",
}

#: what turning each switch ON costs, stated in every reply (plan R1 "Why the defaults are what they are")
SWITCH_COST = {
    "core_context_files": (
        "every turn carries the project context files (HERMES.md, the AGENTS.md chain, CLAUDE.md, "
        ".cursorrules) as a fixed prompt cost; a repo AGENTS.md alone can be ~16K tokens per turn"
    ),
    "profile_memory": (
        "every turn loads the bound profile's MEMORY.md and USER.md, so the persona inherits that "
        "profile's memory and its picture of who is who, not only its capabilities"
    ),
}


class _SettingError(ValueError):
    """Validation failure with the machine-readable error_code returned to callers."""

    def __init__(self, error_code: str, message: str, *, extra: dict | None = None):
        super().__init__(message)
        self.error_code = error_code
        self.extra = dict(extra or {})


def _set_model_error_payload(exc: _SettingError, **identity) -> dict:
    return {
        "ok": False,
        "error_code": exc.error_code,
        "error": safe_assignment_text(str(exc), limit=320),
        **exc.extra,
        **identity,
        "next_expected": "fix the arguments and retry; no model settings were changed",
    }


def _parse_issued_at_arg(raw_value) -> datetime | None:
    """Normalize the timestamp used by the independent model and skills clocks."""
    if raw_value is None:
        return None
    try:
        return datetime.fromisoformat(raw_value.strip())
    except ValueError as exc:
        raise _SettingError("invalid_value", "issued_at must be an ISO-8601 timestamp") from exc


def _validated_set_model_request(params: dict) -> dict:
    """Shared validation for `persona set-model` / `persona-instance set-model`.

    Provider must resolve in the plugin registry (canonical name is persisted;
    api_mode is derived from the provider profile so a lane switch can never
    strand a stale api_mode). Model ids are shape-checked only — the harness
    has no catalog authority, so catalog membership is deliberately NOT faked
    (`model_catalog_checked: false` in the envelope).
    """
    use_default = params.get("use_default", False)
    try:
        provider_raw = safe_chat_model_override_value(params.get("provider"), field="provider")
        model = safe_chat_model_override_value(params.get("model"), field="model")
    except ValueError as exc:
        raise _SettingError("invalid_value", str(exc)) from exc
    # Reasoning-effort override rides the same set-model lane (per-instance).
    # ``None`` = not provided; ``""`` = clear back to the runtime default; a
    # level ("none"/minimal/low/medium/high/xhigh) sets it. Shape-checked here
    # so a bad value is a typed rejection, not a downstream ValueError.
    reasoning_raw = params.get("reasoning_effort")
    reasoning_effort: str | None = None
    if reasoning_raw is not None:
        from hermes_constants import VALID_REASONING_EFFORTS

        reasoning_effort = str(reasoning_raw).strip().lower()
        if reasoning_effort and reasoning_effort != "none" and reasoning_effort not in VALID_REASONING_EFFORTS:
            raise _SettingError(
                "invalid_value",
                f"invalid reasoning effort: {reasoning_raw!r} (expected one of none, "
                f"{', '.join(VALID_REASONING_EFFORTS)})",
            )
    reasoning_provided = reasoning_effort is not None
    if use_default and (provider_raw or model or reasoning_provided):
        raise _SettingError("conflicting_args", "--use-default cannot be combined with --provider, --model, or --reasoning-effort")
    if not use_default and not provider_raw and not model and not reasoning_provided:
        raise _SettingError("missing_args", "pass --provider and/or --model, --reasoning-effort, or the use-default flag to clear the override")
    provider = None
    api_mode = None
    warnings: list[dict] = []
    if provider_raw:
        from providers import get_provider_profile, list_providers

        profile = get_provider_profile(provider_raw)
        from agent_runtime.providers import is_local_llama_provider
        if is_local_llama_provider(provider_raw):
            # Either id stores ``llamacpp`` (the profile's name); the old id is input only.
            from agent_runtime.providers import local_llama_provider_profile as provider_profile
            profile = provider_profile()
        if profile is None:
            known = sorted({str(item.name) for item in list_providers()})
            raise _SettingError(
                "unknown_provider",
                f"unknown provider: {provider_raw}",
                extra={"known_providers": known},
            )
        provider = str(profile.name)
        api_mode = model_api_mode(provider, model, str(getattr(profile, "api_mode", "") or "") or None)
        import os as _os

        env_vars = tuple(getattr(profile, "env_vars", ()) or ())
        if env_vars and not any(_os.environ.get(name) for name in env_vars):
            warnings.append(
                {
                    "code": "provider_credentials_not_detected",
                    "message": f"no API-key env var ({', '.join(env_vars)}) detected on this host; OAuth/auth-store credentials may still apply at runtime",
                }
            )
    issued_at = _parse_issued_at_arg(params.get("issued_at"))
    return {
        "use_default": use_default,
        "provider": provider,
        "model": model,
        "api_mode": api_mode,
        "reasoning_effort": reasoning_effort,
        "issued_at": issued_at,
        "warnings": warnings,
    }


def _instance_model(params: dict, cfg) -> dict:
    persona_instance_id = params["persona_instance_id"]
    if not persona_instance_id:
        data = {"ok": False, "error_code": "persona_not_found", "error": "persona_instance_id is required"}
        return data
    store = PersonaInstanceStore()
    try:
        target = store.get(persona_instance_id)
    except (FileNotFoundError, NotFound):
        data = {"ok": False, "error_code": "persona_not_found", "error": f"persona instance not found: {persona_instance_id}"}
        return data
    if target.id != persona_instance_id:
        return _refused("target_mismatch", "The requested instance is not canonical.")
    try:
        request = _validated_set_model_request(params)
    except _SettingError as exc:
        data = _set_model_error_payload(exc, persona_instance_id=persona_instance_id, scope="agent_instance")
        return data
    status = "applied"
    try:
        updated = store.update_profile(
            persona_instance_id,
            provider=request["provider"],
            model=request["model"],
            api_mode=request["api_mode"] or model_api_mode(target.provider, request["model"], None),
            reasoning_effort=request["reasoning_effort"],
            clear_model_override=request["use_default"],
            model_issued_at=request["issued_at"],
            requested_by="operator",
        )
    except StaleModelOverrideWrite as exc:
        updated = exc.instance
        status = "superseded"
    except ValueError as exc:
        data = {"ok": False, "error_code": "invalid_value", "error": safe_assignment_text(str(exc), limit=320), "persona_instance_id": persona_instance_id}
        return data
    persona = persona_by_id(cfg, updated.persona_id)
    default_provider = getattr(persona, "provider", None) or getattr(cfg, "default_provider", None)
    default_model = getattr(persona, "model", None) or getattr(cfg, "default_model", None)
    data = {
        "ok": True,
        "status": status,
        "applied": status == "applied",
        "scope": "agent_instance",
        "cleared": bool(request["use_default"]) and status == "applied",
        "persona_instance_id": updated.id,
        "persona_id": updated.persona_id,
        "backing_profile": updated.profile_id,
        "provider": updated.provider,
        "model": updated.model,
        "api_mode": updated.api_mode,
        "reasoning_effort": updated.reasoning_effort,
        "default_provider": default_provider,
        "default_model": default_model,
        "effective_provider": updated.provider or default_provider,
        "effective_model": updated.model or default_model,
        "model_is_instance_override": bool(updated.provider or updated.model or updated.reasoning_effort),
        "model_catalog_checked": False,
        "persistence": "persona_instance_store",
        "warnings": request["warnings"],
        "next_expected": (
            "a newer model write already applied for this agent; refresh the Harness snapshot for current truth"
            if status == "superseded"
            else "refresh Harness snapshot; this agent's future chat turns and mission runs use the instance override unless a chat-session override is active"
        ),
    }
    log_model_selection(verb="persona.instance.set_model", target=updated.id, scope="agent_instance",
                        chosen="default" if request["use_default"] else
                        f"provider={request['provider'] or '-'},model={request['model'] or '-'},effort={request['reasoning_effort'] or '-'}",
                        outcome=status, saved="persona_instance_store")
    return data


def _persona_model(params: dict, cfg) -> dict:
    raw_id = params["persona_id"]
    try:
        persona = persona_by_id(cfg, raw_id)
    except ValueError:
        persona = None
    if persona is None:
        data = {"ok": False, "error_code": "persona_not_found", "error": f"unknown persona: {safe_assignment_token(raw_id)}"}
        return data
    try:
        request = _validated_set_model_request(params)
    except _SettingError as exc:
        data = _set_model_error_payload(exc, persona_id=str(getattr(persona, "id", "") or raw_id), scope="agent_default")
        return data
    if request["reasoning_effort"] is not None:
        # Reasoning effort is a per-agent-instance override for now (AgentPersona
        # carries no reasoning field). Reject at the profile-default scope rather
        # than silently dropping it.
        data = _set_model_error_payload(
            _SettingError(
                "unsupported_scope",
                "reasoning effort can only be set per agent instance (persona.instance.set_model), not on the profile default",
            ),
            persona_id=str(getattr(persona, "id", "") or raw_id),
            scope="agent_default",
        )
        return data
    store = AgentStore()
    persona_id = raw_id
    target, refusal = exact_persona_settings_target(store, persona_id, what="agent defaults")
    if target is None:
        return refusal
    status = "applied"
    issued_at = request["issued_at"]
    if issued_at is not None and getattr(target, "model_override_issued_at", None) is not None:
        if _as_utc(issued_at) <= _as_utc(target.model_override_issued_at):
            status = "superseded"
    changed = False
    if status == "applied":
        if request["use_default"]:
            if target.model is not None or target.provider is not None or target.api_mode is not None:
                target.model = None
                target.provider = None
                target.api_mode = None
                changed = True
        else:
            derived = {"api_mode": request["api_mode"] or model_api_mode(target.provider, request["model"], None)}
            for field_name in ("provider", "model", "api_mode"):
                value = derived.get(field_name, request[field_name])
                if value is not None and getattr(target, field_name) != value:
                    setattr(target, field_name, value)
                    changed = True
        if changed:
            target.model_override_issued_at = issued_at or datetime.now(UTC)
            store.save(target)
    default_provider = getattr(cfg, "default_provider", None)
    default_model = getattr(cfg, "default_model", None)
    data = {
        "ok": True,
        "status": status,
        "applied": status == "applied",
        "changed": changed,
        "scope": "agent_default",
        "cleared": bool(request["use_default"]) and status == "applied",
        "persona_id": persona_id,
        "applied_to_persona_id": str(target.id),
        "provider": target.provider,
        "model": target.model,
        "api_mode": target.api_mode,
        "default_provider": default_provider,
        "default_model": default_model,
        "effective_provider": target.provider or default_provider,
        "effective_model": target.model or default_model,
        "model_catalog_checked": False,
        "persistence": "agent_store",
        "warnings": request["warnings"],
        "next_expected": (
            "a newer model write already applied for this persona; refresh the Harness snapshot for current truth"
            if status == "superseded"
            else "refresh Harness snapshot; instances without their own override inherit this default live"
        ),
    }
    log_model_selection(verb="persona.set_model", target=str(target.id), scope="agent_default",
                        chosen="default" if request["use_default"] else
                        f"provider={request['provider'] or '-'},model={request['model'] or '-'}",
                        outcome=status if changed or status != "applied" else "unchanged", saved="agent_store")
    return data


_TEXT = {"display_name": 120, "current_chat_goal": 500, "goal_id": 120, "issued_at": 80}
_FLAGS = {"clear_skills", "inherit_skills", *CONTEXT_SWITCHES}


def _refused(reason: str, message: str, **details) -> dict:
    return {"ok": False, "reason": reason, "error_code": reason, "error": message, **details}


def _require_exact_id(params: dict, key: str) -> str:
    value = params.get(key)
    if not isinstance(value, str) or not value or value != safe_assignment_token(value):
        raise ValueError(key)
    return value


def exact_persona_settings_target(store, persona_id: str, *, what: str):
    """Never promote configuration or substitute a similarly bound profile on write."""
    if not persona_id or safe_assignment_token(persona_id) != persona_id:
        return None, _refused("invalid_subject", "An exact persona identifier is required.")
    if persona_id.startswith("profile_"):
        roster = store.list_all()
        exact = next((item for item in roster if item.id == persona_id), None)
        if exact is not None:
            return exact, None
        # Other bindings explain a refusal, never select a target.
        profile = persona_id.removeprefix("profile_")
        others = sorted(persona.id for persona in roster if persona.hermes_profile == profile)
        if len(others) > 1:
            return None, _refused("ambiguous_profile_persona", "Choose an exact persona.",
                                  persona_id=persona_id, candidates=others)
        if others:
            return None, _refused("target_mismatch", "Select the backing persona by its own ID.",
                                  persona_id=persona_id)
    else:
        try:
            target = store.get(persona_id)
        except (FileNotFoundError, NotFound):
            target = None
        if target is not None:
            if target.id == persona_id:
                return target, None
            return None, _refused("target_mismatch", "The stored persona identity differs.")
    return None, _refused("persona_not_persisted", f"{what} requires a stored persona.", persona_id=persona_id)


def write_model_settings(params: dict, *, instance: bool, cfg=None) -> dict:
    """Model choices retain their own clock, provider policy and response shape."""
    key = "persona_instance_id" if instance else "persona_id"
    target = _require_exact_id(params, key)
    unknown = sorted(set(params) - {key, "use_default", "model", "provider", "reasoning_effort", "issued_at", "client_scope"})
    if unknown:
        raise ValueError(unknown[0])
    if "use_default" in params and type(params["use_default"]) is not bool:
        raise ValueError("use_default")
    for name in ("model", "provider", "reasoning_effort", "issued_at"):
        if params.get(name) is not None and not isinstance(params[name], str):
            raise ValueError(name)
    config = cfg if cfg is not None else load_agent_runtime_config()
    # Model edits have no reset risk, but they still persist a whole row. Never
    # let a racing model save undo an independently authorized identity edit.
    kind = "instance" if instance else "persona"
    path = persona_instance_path(target) if instance else agent_path(target)
    try:
        raw = read_json(path)
    except FileNotFoundError:
        raw = {}
    try:
        with guard_preimage({(kind, target): fingerprint(raw)}):
            return _instance_model(params, config) if instance else _persona_model(params, config)
    except AgentEditRefused as exc:
        return _refused(exc.reason, "The stored identity changed. Refresh before retrying.", **{key: target})


def validate_settings(method: str, params: dict) -> dict | None:
    """Pure checks shared by review and the final write. Structural errors name their field."""
    unknown = sorted(set(params) - set(BODIES[method]))
    if unknown:
        raise ValueError(unknown[0])
    key = "persona_instance_id" if method == Edit.INSTANCE else "persona_id"
    target = _require_exact_id(params, key)
    for name in _FLAGS.intersection(params):
        if type(params[name]) is not bool:
            raise ValueError(name)
    for name in _TEXT.keys() & params.keys():
        value = params[name]
        if not isinstance(value, str) or len(value) > _TEXT[name]:
            raise ValueError(name)
    if "display_name" in params and not params["display_name"].strip():
        raise ValueError("display_name")
    skills = params.get("skills")
    if skills is not None and (not isinstance(skills, list) or not all(isinstance(v, str) for v in skills)):
        raise ValueError("skills")
    identity = {key: target, "scope": "agent_instance" if method == Edit.INSTANCE else "persona_template"}
    flags = int(params.get("clear_skills", False)) + int(params.get("inherit_skills", False))
    if flags + int(skills is not None) > 1:
        return _refused("conflicting_args", "Choose only one of skills, clear_skills or inherit_skills.", **identity)
    if skills is None and not flags and not ({"display_name", "current_chat_goal", "goal_id", *CONTEXT_SWITCHES} & params.keys()):
        return _refused("nothing_to_write", "Supply a change or an explicit clear.", **identity)
    try:
        if skills is not None and not safe_skill_overrides(skills):
            return _refused("invalid_value", "Use clear_skills to empty the skill list.", **identity)
        _parse_issued_at_arg(params.get("issued_at"))
    except ValueError as exc:
        return _refused("invalid_value", safe_assignment_text(str(exc), limit=320), **identity)
    return None


def _instance_profile(params: dict) -> dict:
    store = PersonaInstanceStore()
    instance_id = params["persona_instance_id"]
    try:
        updated = store.update_profile(**params)
    except (NotFound, FileNotFoundError):
        return _refused("instance_not_found", f"persona instance not found: {instance_id}")
    except ValueError as exc:
        return _refused("invalid_value", str(exc))
    persona = persona_by_id(load_agent_runtime_config(), updated.persona_id)
    return {
        "ok": True,
        "persona_instance_id": updated.id,
        "persona_id": updated.persona_id,
        "backing_profile": updated.profile_id,
        "updated_instance": to_jsonable(persona_instance_summary(updated, persona, roster=ensure_persisted_personas)),
        "next_expected": "refresh the instance to see its overrides",
    }


def _switches(store, target, params: dict) -> dict:
    changed = [key for key, field in CONTEXT_SWITCHES.items() if key in params and getattr(target, field) != params[key]]
    for key in changed:
        setattr(target, CONTEXT_SWITCHES[key], params[key])
    if changed:
        store.save(target)
    switches = {key: bool(getattr(target, field)) for key, field in CONTEXT_SWITCHES.items()}
    return {
        "status": "applied", "changed": changed, "switches": switches,
        "cost": {key: SWITCH_COST[key] for key, on in switches.items() if on},
        "next_expected": "agents using this persona follow its switches on their next turn",
    }


def _save_template_pointers(store, target, params: dict) -> dict:
    issued_at = _parse_issued_at_arg(params.get("issued_at"))
    clock = target.skills_override_issued_at
    superseded = issued_at is not None and clock is not None and _as_utc(issued_at) <= _as_utc(clock)
    clear = params.get("clear_skills", False)
    requested = [] if clear else safe_skill_overrides(params["skills"])
    changed = not superseded and list(target.skills or []) != requested
    if changed:
        target.skills = requested
        target.skills_override_issued_at = issued_at or datetime.now(UTC)
        store.save(target)
    stored = skill_pointers(target.skills)
    unresolved = []
    for pointer in stored:
        try:
            resolved = resolve_skill_pointer(pointer).status == "resolved"
        except (OSError, ValueError):
            resolved = False
        if not resolved:
            unresolved.append(skill_pointer_row(pointer))
    return {
        "status": "superseded" if superseded else "applied",
        "applied": not superseded, "changed": changed, "cleared": clear and not superseded,
        "skills": [skill_pointer_row(pointer) for pointer in stored], "unresolved": unresolved,
        "next_expected": ("a newer skills write already applied for this persona" if superseded else
                          "instances without skill overrides follow this set on their next resolution"),
    }


_TEMPLATE_WRITERS = {Edit.SKILLS: _save_template_pointers, Edit.CONTEXT: _switches}


def write_settings(method: str, params: dict) -> dict:
    """Apply one validated section inside the edit admission and serialization boundary."""
    refusal = validate_settings(method, params)
    if refusal is not None:
        return refusal
    if method == Edit.INSTANCE:
        return _instance_profile(params)
    persona_id = params["persona_id"]
    if persona_by_id(load_agent_runtime_config(), persona_id) is None:
        return _refused("persona_not_found", f"unknown persona: {persona_id}")
    store = AgentStore()
    target, refusal = exact_persona_settings_target(store, persona_id, what="Persona settings")
    if refusal is not None:
        return refusal
    result = _TEMPLATE_WRITERS[method](store, target, params)
    return attach_root_observability({
        "ok": True, "scope": "persona_template", "persona_id": persona_id,
        "applied_to_persona_id": target.id, "persistence": "agent_store", **result,
    })
