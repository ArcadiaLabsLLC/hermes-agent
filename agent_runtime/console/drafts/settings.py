"""Head-scoped suggestion policy; config.yaml remains the only preference store."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
from uuid import uuid4
from hermes_yaml import YAMLError

from agent_runtime.runtime_config import SETTINGS_PATH, harness_setting
from agent_runtime.vocabulary import ERR_INVALID_PARAMS, Refusal

__layer__ = "stores"
FIELDS = {"mode": "off", "cooldown_seconds": 3}
MODES = frozenset({"off", "manual", "auto"})
NUMERIC_LIMITS = {"cooldown_seconds": (0, None)}
INVALID_FIELD = {
    "mode": "invalid_mode",
    "cooldown_seconds": "invalid_cooldown",
}


class SuggestionRefused(Refusal, ValueError):
    wire_codes = {"changes_required": ERR_INVALID_PARAMS, "conversation_identity_required": ERR_INVALID_PARAMS}

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


def suggestion_failure_reason(exc):
    """Classify public exception facts, never parse or return provider text."""
    from httpx import TimeoutException

    classifiers = {
        SuggestionRefused: lambda error: error.reason,
    }
    for kind, classify in classifiers.items():
        if isinstance(exc, kind):
            return classify(exc)
    reason = {401: "auth", 403: "auth", 429: "rate_limit"}.get(getattr(exc, "status_code", None))
    if reason:
        return reason
    cause = exc
    for _ in range(4):
        if isinstance(cause, (TimeoutError, TimeoutException)):
            return "timeout"
        cause = getattr(cause, "__cause__", None)
    return "provider"


@contextmanager
def suggestion_home(home: Path):
    """Settings and chat reads in the suggestion home's scope, never a persona's projected config. The draft
    itself runs in its turn's captured context (``turn_captures.predict_draft``)."""
    from agent_runtime.install_roots import process_home_scope, readonly_config_scope

    with process_home_scope(home, head_home=home), readonly_config_scope(None):
        yield


def policy_revision(config: dict) -> str:
    policy = {key: harness_setting("console_suggestions_" + key, default, config=config)
              for key, default in FIELDS.items()}
    policy["generation"] = harness_setting("console_suggestions_generation", "", config=config)
    return hashlib.sha256(json.dumps(policy, sort_keys=True, default=str).encode()).hexdigest()


def _valid_field(key: str, value: object) -> bool:
    if key == "mode":
        return isinstance(value, str) and value in MODES
    minimum, maximum = NUMERIC_LIMITS[key]
    return type(value) is int and minimum <= value and (maximum is None or value <= maximum)


def policy_snapshot(config: dict, *, writable: bool = True) -> dict:
    values = {key: harness_setting("console_suggestions_" + key, default, config=config)
              for key, default in FIELDS.items()}
    # Invalid optional tuning fails closed, but must remain decodable so the
    # operator can disable or repair it without overwriting unrelated fields.
    invalid = [key for key, value in values.items() if not _valid_field(key, value)]
    for key in invalid:
        values[key] = FIELDS[key]
    if invalid:
        values["mode"] = "off"
    return {"contract": 2, **values, "enabled": values["mode"] != "off",
            "limits": {key: {"min": low, "max": high} for key, (low, high) in NUMERIC_LIMITS.items()},
            "defaults": dict(FIELDS),
            "settings_revision": policy_revision(config), "writable": writable,
            "reason": "config_invalid" if invalid else None}


class SuggestionSettings:
    def __init__(self, home: Path):
        self.home = home

    def read(self) -> dict:
        from hermes_cli import config, managed_scope
        with suggestion_home(self.home):
            try:
                raw = config.read_user_config_raw()
                writable = not config.is_managed() and not managed_scope.is_key_managed(
                    ".".join((*SETTINGS_PATH, "console_suggestions_mode")))
                return policy_snapshot(raw, writable=writable)
            except (OSError, ValueError, TypeError, AttributeError, YAMLError):
                return {**policy_snapshot({}, writable=False), "enabled": False, "reason": "config_unreadable"}

    def write(self, params: dict) -> dict:
        changes = {key: value for key, value in params.items() if key in FIELDS}
        if not changes:
            raise SuggestionRefused("changes_required")
        self._validate(changes)
        paths = {(*SETTINGS_PATH, "console_suggestions_" + key) for key in changes}
        paths.add((*SETTINGS_PATH, "console_suggestions_generation"))

        def update(raw):
            if params.get("expected_revision") != policy_revision(raw):
                raise SuggestionRefused("stale_revision")
            target = raw
            for key in SETTINGS_PATH:
                target = target.setdefault(key, {})
            for key, value in changes.items():
                target["console_suggestions_" + key] = value
            target["console_suggestions_generation"] = uuid4().hex

        with suggestion_home(self.home):
            try:
                _write_plugin_configuration(update, paths=paths)
            except PermissionError as exc:
                raise SuggestionRefused("config_managed") from exc
        return self.read()

    @staticmethod
    def _validate(changes: dict) -> None:
        for key, reason in INVALID_FIELD.items():
            if key in changes and not _valid_field(key, changes[key]):
                raise SuggestionRefused(reason)


def _write_plugin_configuration(update, *, paths: set[tuple[str, ...]]) -> None:
    """One atomic config transaction for the plugin settings.

    The callback runs under upstream's cross-process plugin-state writer lock, so revision
    checks and multi-field changes cannot lose another setting writer's update.
    """
    from agent_runtime.upstream_doors import plugin_config_write_lock
    from hermes_cli import config as config_mod, managed_scope

    if config_mod.is_managed() or any(managed_scope.is_key_managed(".".join(path)) for path in paths):
        raise PermissionError("Plugin configuration is managed")
    with plugin_config_write_lock(config_mod.get_config_path()):
        raw = config_mod.read_user_config_raw()
        update(raw)
        config_mod.save_config(raw, preserve_keys=paths)
