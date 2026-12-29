"""Gateway process and delivery state and the bundled platform names used by pairing.

Hook-PR rows (each door goes when upstream publishes its name):
- ``FH-UP-THE-GATEWAY-PUBLISHES-ITS-PROCESS-AND-DELIVERY-STATE``
- ``FH-UP-THE-GATEWAY-PUBLISHES-BUNDLED-PLATFORM-NAMES``
- ``FH-UP-THE-GATEWAY-PASS-BEFORE-A-TURN-TAKES-ITS-ROUTE-FROM-A-HOOK``
- ``FH-UP-A-PROFILES-FALLBACK-MODELS-ARE-READ-THROUGH-A-HOOK`` (with ``fallback_baseline_model``)

``session_next_run`` reads what a chat's stored policy resolves to, by upstream's own rule, without its owner running.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

__layer__ = "models"
__all__ = [
    "fallback_baseline_model",
    "fallback_models_read",
    "hygiene_agent_build",
    "is_messaging_app",
    "name_running_gateway",
    "pid_exists",
    "running_authorities",
    "scan_bundled_platform_names",
    "session_next_run",
    "session_of_route",
    "stored_chat_policy",
]


def pid_exists(pid: int) -> bool:
    """``gateway.status._pid_exists`` — the serve registry (``liveness``) and ``running_work.ownership``'s
    PID identity read it here.

    A launch without the dependency environment (a worktree's launcher under a borrowed
    ``HERMES_HOME`` boots the bare store Python) cannot import ``gateway.status`` at all:
    ``utils`` pulls in ``ruamel``. Upstream's own fallback, the stdlib probe, answers then —
    an import failure is not "liveness unreadable", and reading it as that kept a dead
    serve's registry row counted busy (RT-NAMESPACE-BUSY-ON-AN-ENDED-SERVE-UNDER-A-WORKTREE-LAUNCHER)."""
    try:
        from gateway.status import _pid_exists
    except ImportError:
        from hermes_cli._subprocess_compat import pid_exists_stdlib as _pid_exists

    return _pid_exists(pid)


def hygiene_agent_build() -> Any:
    """The step of the gateway's pass before a turn that builds its compressing agent; the caller wraps it."""
    from gateway.run_turn_hygiene import GatewayTurnHygieneMixin

    return GatewayTurnHygieneMixin._hmwa_hygiene_build_agent


def fallback_models_read() -> Any:
    """The gateway's one reader of a profile's fallback models, for every turn; the caller wraps it."""
    from gateway.run_config_loaders import GatewayConfigLoadersMixin

    return GatewayConfigLoadersMixin._refresh_fallback_model


def fallback_baseline_model() -> Any:
    """What the gateway compares an agent's model with after a turn, to see a fallback; the caller wraps it."""
    from gateway.run_agent_cache import GatewayAgentCacheMixin

    return GatewayAgentCacheMixin._fallback_baseline_model


def name_running_gateway(runner: Any) -> None:
    """*runner* (None: none) is this process's gateway, as its real listener sets it: plugin events find their
    chat through it. For a phone's listener, which binds no port."""
    from gateway import run_api

    run_api._ACTIVE_RUNNER = runner


def running_authorities() -> list[Any]:
    """The session authorities of the gateway this process runs; none where it runs none."""
    from gateway import run_api
    from gateway.session_authorities import all_authorities

    return all_authorities(run_api._ACTIVE_RUNNER)


def is_messaging_app(source: object) -> bool:
    """Whether a chat's *source* is an app or line people write in from: a platform of the gateway, not this computer."""
    from gateway.config import Platform

    try:
        return Platform(source) not in {Platform.LOCAL, Platform.API_SERVER}
    except ValueError:
        return False


def session_of_route(route: str) -> str | None:
    """The session the running gateway serves on *route*, None for a name that is no route of one."""
    return next((session_id for authority in running_authorities() for session_id, live in list(authority.sessions.items())
                 if live.route == route), None)


def scan_bundled_platform_names() -> set[str]:
    """Scan the bundled platform directories, excluding manifest aliases."""
    from gateway.config import Platform

    return Platform._scan_bundled_plugin_platforms()[0]


def stored_chat_policy(db: Any, session_id: str) -> Any:
    """The launch policy chat *session_id* (its first part's id) is stored with, or None for a chat the authority has
    not opened yet."""
    from gateway.session_policy import restore_policy
    from persistence.core.errors import AuthorityRefusal

    try:
        return restore_policy(dict(db.bindings.receipt(session_id).policy))
    except AuthorityRefusal:
        return None


def session_next_run(db: Any, session_id: str) -> tuple[str | None, str | None, str | None] | None:
    """``(provider, model, effort)`` the session authority runs the next turn of chat *session_id* on: a pick
    made with ``session.mutate``, else what the chat follows. None for a chat the authority has not opened yet."""
    from hermes_constants import resolve_reasoning_config

    if (policy := stored_chat_policy(db, session_id)) is None:
        return None
    owner = SimpleNamespace(persistence=db, profile_id=str(db.scope.profile_dir))
    config, model = policy.effective(owner, secrets=False)
    block = config.get("model")
    reasoning = resolve_reasoning_config(config, model or "") or {}
    effort = "none" if reasoning.get("enabled") is False else reasoning.get("effort") or None
    return (block.get("provider") if isinstance(block, dict) else None), model, effort
