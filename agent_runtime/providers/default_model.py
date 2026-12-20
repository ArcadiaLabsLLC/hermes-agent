"""``runtime.default_model.set`` / ``.get`` — the serve profile's ``model.default`` / ``model.provider``, written by upstream;
and an agent's model, the same block in its own profile's ``config.yaml`` (:func:`set_agent_profile_model`).

The runtime default the harness resolves (``load_agent_runtime_config``) follows
the top-level ``model:`` block of the SERVE profile's ``config.yaml``, unless an
``agent_runtime.default_*`` pin shadows it. Until this existed, no serve op could
move it: the launcher could set an agent's model and an instance override, and
the bottom tier of the cascade was reachable only from a terminal — which edits
whichever profile the CLI's sticky ``active_profile`` names, not necessarily the
one serve runs (the envelope now reports both; ``snapshot/envelope.py``).

Every decision here is upstream's, called and not re-derived:

* the pick is validated by ``hermes_cli.model_switch.switch_model`` with
  ``is_global=True`` — the same pipeline as ``/model <m> --provider <p> --global``
  and the dashboard's main-slot assignment (catalog, alias, credential checks);
* its config shape is ``apply_model_selection`` (base_url / api_mode re-synced
  for the target route, so the old provider's endpoint never lingers);
* the write is ``hermes_cli.config.save_config``, under its own lock, refusing a
  config that failed to read rather than overwriting it.

Refusals are :class:`DefaultModelRefused` with a closed ``reason``:
``provider_required`` / ``model_required`` (params), ``config_managed`` (the
install's config is managed), ``config_unreadable`` (``config.yaml`` failed to
read; nothing is written), ``shadowed_by_runtime_override`` (an
``agent_runtime.default_model``/``default_provider`` pin would keep the write
from taking effect — refused rather than reported as applied),
``model_rejected`` (``switch_model`` said no; ``message`` is upstream's operator
text) and ``config_write_failed`` (the save raised; class name only).

A write that moves the pair appends ``runtime.default_model.set``. An
identical pick answers ``changed: false`` and appends nothing.

The read, :func:`read_runtime_default_model`, answers the resolved default
(:func:`runtime_default_summary`) for the same serve profile the write targets.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from hermes_time import now

from agent_runtime.store import EventLog
from agent_runtime.providers.account import ProviderRefused
from agent_runtime.vocabulary import Event

__layer__ = "stores"

__all__ = [
    "AGENT_MODEL_ISSUED_AT_SETTING",
    "DEFAULT_MODEL_REFUSAL_REASONS",
    "DefaultModelRefused",
    "read_runtime_default_model",
    "reconcile_default_model_at_start",
    "runtime_default_summary",
    "seed_default_model_after_signin",
    "set_agent_profile_model",
    "set_runtime_default_model",
]

#: Every ``reason`` :class:`DefaultModelRefused` can carry — the closed set the
#: launcher binds against.
DEFAULT_MODEL_REFUSAL_REASONS: frozenset[str] = frozenset(
    {
        "provider_required",
        "model_required",
        "config_managed",
        "config_unreadable",
        "shadowed_by_runtime_override",
        "model_rejected",
        "config_write_failed",
    }
)

#: The longest model / provider id accepted (the instance override's own limit).
_MAX_ID_CHARS = 200


class DefaultModelRefused(ProviderRefused):
    """A refusal with a closed ``reason``; ``message`` is operator text, never a credential.

    The constructor is ``ProviderRefused``'s (one owner for the reason/message/data shape)."""


def _clean_id(value: Any, reason: str) -> str:
    text = str(value or "").strip() if isinstance(value, str) else ""
    if not text or len(text) > _MAX_ID_CHARS:
        raise DefaultModelRefused(reason)
    return text


def _current_pair(cfg: dict) -> tuple[str | None, str | None]:
    from agent_runtime.store import _top_level_model_authority

    model, provider = _top_level_model_authority(cfg)
    return provider, model


def _shadowing_pins(cfg: dict) -> list[str]:
    raw = cfg.get("agent_runtime")
    if not isinstance(raw, dict):
        return []
    return [
        f"agent_runtime.{key}"
        for key in ("default_model", "default_provider")
        if isinstance(raw.get(key), str) and raw.get(key).strip()
    ]


def _serve_profile() -> str:
    try:
        from agent_runtime.install_roots import active_profile_name

        return active_profile_name()
    except Exception:  # a label, never a reason to refuse the write
        return "default"


def runtime_default_summary(cfg) -> dict:
    """The runtime default an agent whose profile names no model and with no instance override follows, resolved and
    provenance-stamped: the body of ``runtime.default_model.get`` (:func:`read_runtime_default_model`).
    Pinned by ``tests/agent_runtime/test_runtime_default_model.py``."""

    from agent_runtime.vocabulary import safe_model_label

    return {
        "model": safe_model_label(cfg.default_model),
        "provider": safe_model_label(cfg.default_provider),
        "api_mode": cfg.default_api_mode,
        "model_source": getattr(cfg, "default_model_source", "unset"),
        "provider_source": getattr(cfg, "default_provider_source", "unset"),
    }


def read_runtime_default_model() -> dict:
    """The serve profile's resolved runtime default: ``{ok, profile, model, provider, api_mode,
    model_source, provider_source}`` (:func:`runtime_default_summary`; ``model`` / ``provider`` null when none is set or the stored id is not a safe label). Read-only:
    no write, no event, no catalog fetch."""

    from agent_runtime.store import load_agent_runtime_config

    return {"ok": True, "profile": _serve_profile(), **runtime_default_summary(load_agent_runtime_config())}


def _writable_config() -> dict:
    """The current home's ``config.yaml``, refused when this install's config is managed, failed to read, or
    carries an ``agent_runtime.default_*`` pin that would keep a ``model:`` write from taking effect."""

    from hermes_cli.config import is_managed, load_config
    from hermes_cli.config_read_errors import FailedConfigRead

    if is_managed():
        raise DefaultModelRefused("config_managed", "this install's configuration is managed")
    try:
        cfg = load_config()
    except Exception as exc:  # class name only
        raise DefaultModelRefused("config_unreadable", error_class=type(exc).__name__) from None
    if isinstance(cfg, FailedConfigRead) or not isinstance(cfg, dict):
        raise DefaultModelRefused("config_unreadable", "config.yaml failed to read; nothing was written")
    pins = _shadowing_pins(cfg)
    if pins:
        raise DefaultModelRefused(
            "shadowed_by_runtime_override",
            "an agent_runtime default pin overrides model.default; remove it first",
            pins=pins,
        )
    return cfg


def _switched(cfg: dict, provider_id: str, model_id: str):
    """Upstream's verdict on the pick (``switch_model``, ``is_global=True``); ``model_rejected`` when it says no.
    An empty ``provider_id`` lets upstream route the model from the current provider, as ``/model <m>`` does."""

    from hermes_cli.config import get_compatible_custom_providers
    from hermes_cli.model_switch import switch_model

    model_cfg = cfg.get("model") if isinstance(cfg.get("model"), dict) else {}
    result = switch_model(
        raw_input=model_id,
        explicit_provider=provider_id,
        is_global=True,
        current_provider=str(model_cfg.get("provider") or ""),
        current_model=str(model_cfg.get("default") or ""),
        current_base_url=str(model_cfg.get("base_url") or ""),
        user_providers=cfg.get("providers") if isinstance(cfg.get("providers"), dict) else {},
        custom_providers=get_compatible_custom_providers(cfg),
    )
    if not result.success:
        raise DefaultModelRefused("model_rejected", str(result.error_message or "model switch rejected")[:500])
    return result


def _save(cfg: dict) -> None:
    from hermes_cli.config import save_config

    try:
        save_config(cfg)
    except Exception as exc:  # class name only
        raise DefaultModelRefused("config_write_failed", error_class=type(exc).__name__) from None


def set_runtime_default_model(
    *,
    provider: Any,
    model: Any,
    requested_by: str | None = None,
    event_log: EventLog | None = None,
) -> dict:
    """Validate, write and announce the serve profile's runtime default pair."""

    provider_id = _clean_id(provider, "provider_required")
    model_id = _clean_id(model, "model_required")

    from hermes_cli.model_switch import apply_model_selection

    cfg = _writable_config()
    result = _switched(cfg, provider_id, model_id)
    before_provider, before_model = _current_pair(cfg)
    after_provider, after_model = result.target_provider, result.new_model
    profile = _serve_profile()
    changed = (before_provider, before_model) != (after_provider, after_model)
    if changed:
        cfg["model"] = apply_model_selection(cfg.get("model"), result)
        _save(cfg)
        try:
            # The serve process's boot record may still say "nothing configured";
            # every upstream main-model write path re-inventories it here.
            from hermes_cli.free_tier_bootstrap import reconcile_record

            reconcile_record()
        except Exception:  # the write landed; the gate re-checks on its own
            pass
        payload: dict[str, Any] = {
            "provider": after_provider,
            "model": after_model,
            "previous_provider": before_provider,
            "previous_model": before_model,
            "profile": profile,
        }
        if requested_by:
            payload["requested_by"] = str(requested_by)[:80]
        (event_log or EventLog()).append(
            Event(ts=now(), type="runtime.default_model.set", task_id=None, run_id=None, persona_id=None, payload=payload)
        )
    return {
        "ok": True,
        "changed": changed,
        "profile": profile,
        "provider": after_provider,
        "model": after_model,
        "api_mode": result.api_mode or None,
        "previous": {"provider": before_provider, "model": before_model},
        "warning": str(result.warning_message or "") or None,
    }


#: The harness setting beside an agent profile's ``model:`` block that orders that agent's model writes:
#: ``plugins.entries.eternia-harness.settings.agent_model_issued_at`` (ISO-8601), declared in the plugin manifest.
AGENT_MODEL_ISSUED_AT_SETTING = "agent_model_issued_at"

#: The ``model:`` keys "use the default" clears: the pick, and the endpoint and wire protocol that belong to it.
_CLEARED_MODEL_KEYS = ("default", "provider", "api_mode", "base_url")


def _stored_issued_at(cfg: dict) -> datetime | None:
    from agent_runtime.store import harness_setting

    raw = harness_setting(AGENT_MODEL_ISSUED_AT_SETTING, config=cfg)
    try:
        return _as_utc(datetime.fromisoformat(str(raw).strip())) if raw else None
    except ValueError:
        return None


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _profile_block(cfg: dict) -> dict:
    model_cfg = cfg.get("model") if isinstance(cfg.get("model"), dict) else {}
    provider, model = _current_pair(cfg)
    return {"provider": provider, "model": model, "api_mode": str(model_cfg.get("api_mode") or "") or None}


def set_agent_profile_model(
    *,
    provider: str | None,
    model: str | None,
    use_default: bool = False,
    issued_at: datetime | None = None,
) -> dict:
    """An agent's model: the ``model:`` block of the CURRENT home's ``config.yaml`` (the agent's profile home,
    which the caller enters), written as :func:`set_runtime_default_model` writes the serve profile's.

    Owner 2026-12-20: an agent's model is held once, by its Hermes profile. The same upstream pipeline decides
    (``switch_model``, ``apply_model_selection``, ``save_config``) and the same closed refusals apply. A pick
    names a model, a provider or both: an omitted model keeps the profile's current one (``model_required``
    when it has none). ``use_default`` clears the block's pick (:data:`_CLEARED_MODEL_KEYS`), so the agent
    follows the runtime default again.

    The write keeps its own clock, :data:`AGENT_MODEL_ISSUED_AT_SETTING`, beside the model: a write issued no
    later than the last applied one answers ``status: "superseded"`` and writes nothing; an applied write that
    moved the block stamps ``issued_at`` (now when none was given). No event: the serve's runtime default did
    not move. Answers ``{ok, status, changed, provider, model, api_mode, warning}`` read off the block after it;
    a refusal is answered, not raised: ``{ok: False, status: "refused", reason, message, data}`` with the closed
    reasons :class:`DefaultModelRefused` names, so the agent edit never reaches for a providers error class.
    """

    try:
        return _write_agent_profile_model(provider=provider, model=model, use_default=use_default,
                                          issued_at=issued_at)
    except DefaultModelRefused as exc:
        return {"ok": False, "status": "refused", "reason": exc.reason, "message": exc.message,
                "data": dict(exc.data)}


def _write_agent_profile_model(
    *, provider: str | None, model: str | None, use_default: bool, issued_at: datetime | None,
) -> dict:
    cfg = _writable_config()
    stamped = _stored_issued_at(cfg)
    if issued_at is not None and stamped is not None and _as_utc(issued_at) <= stamped:
        return {"ok": True, "status": "superseded", "changed": False, **_profile_block(cfg), "warning": None}
    before = _profile_block(cfg)
    warning = None
    if use_default:
        block = dict(cfg.get("model")) if isinstance(cfg.get("model"), dict) else {}
        for key in _CLEARED_MODEL_KEYS:
            block.pop(key, None)
        after_cfg_model: Any = block
    else:
        from hermes_cli.model_switch import apply_model_selection

        model_id = _clean_id(model or before["model"], "model_required")
        result = _switched(cfg, str(provider or "").strip(), model_id)
        after_cfg_model = apply_model_selection(cfg.get("model"), result)
        warning = str(result.warning_message or "") or None
    changed = (cfg.get("model") or {}) != after_cfg_model
    if changed:
        cfg["model"] = after_cfg_model
        from agent_runtime.store import set_harness_setting

        set_harness_setting(cfg, AGENT_MODEL_ISSUED_AT_SETTING, _as_utc(issued_at or now()).isoformat())
        _save(cfg)
    return {"ok": True, "status": "applied", "changed": changed, **_profile_block(cfg), "warning": warning}


def _recommended_default(provider_id: str) -> str:
    """Upstream's "default for a freshly-authenticated provider", the plain functions under
    ``GET /api/model/recommended-default`` (``hermes_cli/web_routers/models.py::get_recommended_default_model``,
    whose module needs the web stack a phone does not ship): the Nous tier read for ``nous``, else the
    picker's curated list for the provider through ``pick_silent_default_model``. ``""`` when none."""

    if provider_id == "nous":
        from hermes_cli.models import recommended_nous_default_model

        return str((recommended_nous_default_model() or {}).get("model") or "")
    from hermes_cli.inventory import build_models_payload, load_picker_context
    from hermes_cli.models import pick_silent_default_model

    for row in build_models_payload(load_picker_context()).get("providers", []):
        if str(row.get("slug", "")).lower() == provider_id:
            return pick_silent_default_model([str(m) for m in (row.get("models") or [])], provider=provider_id)
    return ""


def _install_names_no_default() -> bool:
    """True when the serve profile's ``config.yaml`` reads, is not managed, and names neither a
    ``model.default`` nor an ``agent_runtime.default_*`` pin — the one condition every seed below
    writes under (an install that names a default keeps it)."""

    from hermes_cli.config import is_managed, load_config

    if is_managed():
        return False
    cfg = load_config()
    return isinstance(cfg, dict) and not _shadowing_pins(cfg) and not _current_pair(cfg)[1]


def seed_default_model_after_signin(provider: Any, *, requested_by: str, event_log: EventLog | None = None) -> dict | None:
    """After a successful provider sign-in or saved key: give an install that names no default model
    upstream's recommended default for that provider (RT-FU-A-PHONE-SIGNED-IN-TO-ONE-PROVIDER-GIVES-ITS-AGENTS-NO-MODEL).

    Written only through :func:`set_runtime_default_model` (the one writer, refused under a managed
    config), and only when the serve profile's ``config.yaml`` names no ``model.default`` and no
    ``agent_runtime.default_*`` pin: an install that already names a default keeps it. An empty
    recommendation writes nothing. Never raises: the sign-in already succeeded. Returns the write's
    answer, or None when nothing was written.
    Edges, documented and not worked: a second provider signed in later leaves the first default in
    place; a sign-out leaves the default naming a provider with no credential. An install signed in
    BEFORE this seed existed (or whose config lost its default) is reconciled at serve start by
    :func:`reconcile_default_model_at_start`.
    """

    provider_id = str(provider or "").strip().lower() if isinstance(provider, str) else ""
    if not provider_id:
        return None
    try:
        if not _install_names_no_default():
            return None
        model = _recommended_default(provider_id)
        if not model:
            return None
        return set_runtime_default_model(provider=provider_id, model=model, requested_by=requested_by,
                                         event_log=event_log)
    except Exception as exc:  # health: allow BLE001 -- a sign-in never fails over its default model
        import logging

        logging.getLogger(__name__).warning("default model not seeded after %s sign-in: %s", provider_id,
                                            type(exc).__name__)
        return None


def _signed_in_providers() -> list[str]:
    """The in-serve sign-in's providers (``provider_browser_login.sign_in_providers``) this profile is
    signed in to, read as ``runtime.provider.signout`` reads it (``provider_account._signed_in``: a
    borrowed CLI login never counts). Local reads only: the status builders never refresh a token."""

    from agent_runtime.providers.browser_login import sign_in_providers

    from agent_runtime.providers.account import _signed_in

    return [provider for provider in sign_in_providers() if _signed_in(provider)]


def reconcile_default_model_at_start(*, requested_by: str = "serve.start",
                                     event_log: EventLog | None = None) -> dict | None:
    """At serve start: an install that names no default model but is already signed in gets the
    default a sign-in would have seeded (RT-FU-A-PHONE-SIGNED-IN-BEFORE-AN-UPGRADE-GETS-A-DEFAULT-MODEL-TOO).

    The upgrade edge :func:`seed_default_model_after_signin` cannot see: a phone signed in before that
    seed existed never signs in again, so its agents showed "Choose model" forever. Same condition
    (``_install_names_no_default``), same pick, same one writer — this only supplies the provider.

    Which provider, conservatively: seeded only when EXACTLY ONE of the sign-in providers reads signed
    in. Two or more is an operator choice this does not guess (the picker still offers them); none is
    nothing to do. Saved API keys and ambient env keys are not candidates (an env key on a desktop is
    not a choice the operator made in Eternia; a key saved in-serve was already seeded by
    ``runtime.provider.key.set``). Never raises; returns the write's answer or None. Run off the boot
    critical path (``BackgroundWorkers._start_default_model_reconcile``): the recommendation may read a
    provider catalog over the network.
    """

    try:
        if not _install_names_no_default():
            return None
        signed_in = _signed_in_providers()
        if len(signed_in) != 1:
            return None
        return seed_default_model_after_signin(signed_in[0], requested_by=requested_by, event_log=event_log)
    except Exception as exc:  # health: allow BLE001 -- a serve start never fails over its default model
        import logging

        logging.getLogger(__name__).warning("default model not reconciled at serve start: %s", type(exc).__name__)
        return None
