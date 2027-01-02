"""Gateway process and delivery state and the bundled platform names used by pairing.

Hook-PR rows (each door goes when upstream publishes its name):
- ``FH-UP-THE-GATEWAY-PUBLISHES-ITS-PROCESS-AND-DELIVERY-STATE``
- ``FH-UP-THE-GATEWAY-PUBLISHES-BUNDLED-PLATFORM-NAMES``
- ``FH-UP-THE-GATEWAY-PASS-BEFORE-A-TURN-TAKES-ITS-ROUTE-FROM-A-HOOK`` (with ``hold_queued_messages``)
- ``FH-UPSTREAM-PRS-REBASE-V0231`` (``turn_before_its_message``: a turn that ends where its agent is ready;
  ``replace_the_banner``, ``ask_which_tools_answer``: a chat opened with no terminal banner)
- ``FH-UP-A-PROFILES-FALLBACK-MODELS-ARE-READ-THROUGH-A-HOOK`` (with ``fallback_baseline_model``)

``session_next_run`` reads what a chat's stored policy resolves to, by upstream's own rule, without its owner running.
"""

from __future__ import annotations

import asyncio
import functools
from collections.abc import Callable, Collection, Hashable
from contextlib import asynccontextmanager
from contextvars import ContextVar
from types import SimpleNamespace
from typing import Any

__layer__ = "models"
#: The turn on hand and what it asked already.
_ASKED_IN: ContextVar[tuple[Any, dict[Hashable, Any]] | None] = ContextVar("asked_in_this_turn", default=None)
__all__ = [
    "once_a_turn",
    "the_turns_profile_read",
    "ask_which_tools_answer",
    "chat_env_names",
    "chat_is_watched",
    "fallback_baseline_model",
    "fallback_models_read",
    "hold_queued_messages",
    "hygiene_agent_build",
    "is_messaging_app",
    "name_running_gateway",
    "pid_exists",
    "prompts_waiting_in",
    "replace_the_banner",
    "running_authorities",
    "scan_bundled_platform_names",
    "session_next_run",
    "session_of_route",
    "stored_chat_policy",
    "turn_before_its_message",
    "wrap_model_record",
    "wrap_reviews",
]


def chat_env_names() -> Collection[str]:
    """``gateway.session_context._VAR_MAP``: what names a chat in a program's environment. No prefix does:
    ``HERMES_SESSION_OWNER_CHATS`` is a setting."""
    from gateway.session_context import _VAR_MAP

    return _VAR_MAP


def hold_queued_messages(held: Callable[[], bool], every_s: float) -> None:
    """Wraps ``SessionAuthority._claim_with_retry``: while ``held`` (asked off the loop) says so, no chat takes its next
    queued message. One that waits when the gateway ends stays queued for the next, by upstream's own rule."""
    from gateway.session_authority import SessionAuthority

    claim = SessionAuthority._claim_with_retry
    if hasattr(claim, "__wrapped__"):
        return

    @functools.wraps(claim)
    async def once_it_may(self, ref, live):
        while await asyncio.to_thread(held):
            if self._drain_stopping(ref, live):
                return None
            await asyncio.sleep(every_s)
        return await claim(self, ref, live)

    SessionAuthority._claim_with_retry = once_it_may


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


def _wrap_once(owner: Any, name: str, wrap: Callable[[Callable[..., Any]], Callable[..., Any]]) -> None:
    upstream = getattr(owner, name)
    if not hasattr(upstream, "_upstream"):
        wrapped = functools.wraps(upstream)(wrap(upstream))
        wrapped._upstream = upstream
        setattr(owner, name, wrapped)


def wrap_model_record(wrap: Callable[[Callable[..., Any]], Callable[..., Any]]) -> None:
    """Put ``wrap(upstream's)`` in this process, once, where a turn's end writes the model that answered on its chat."""
    from gateway.run_turn_prepare import GatewayTurnPrepareMixin

    _wrap_once(GatewayTurnPrepareMixin, "_sync_session_model_from_agent", wrap)


def wrap_reviews(review: Callable[[Callable[..., Any]], Callable[..., Any]],
                 refine: Callable[[Callable[..., Any]], Callable[..., Any]]) -> None:
    """The same for the gateway's ``/review`` and ``/refine``."""
    from gateway.slash_commands_goals import GatewayGoalCommandsMixin

    _wrap_once(GatewayGoalCommandsMixin, "_handle_review_command", review)
    _wrap_once(GatewayGoalCommandsMixin, "_handle_refine_command", refine)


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


def chat_is_watched(session_id: str) -> bool:
    """Whether a window has the chat open now, under the profile that asks."""
    from gateway import run_api
    from gateway.session_authorities import active_authority
    from gateway.session_presence import viewers

    owner = active_authority(run_api._ACTIVE_RUNNER) if run_api._ACTIVE_RUNNER is not None else None
    return owner is not None and bool(viewers(owner, session_id))


def prompts_waiting_in(session_id: str) -> list[dict[str, Any]]:
    """The approvals and questions the chat's own viewers are shown now, their text masked; none for a chat that is not
    live in this process, under the profile that asks."""
    from gateway import run_api
    from gateway.session_authorities import active_authority

    owner = active_authority(run_api._ACTIVE_RUNNER) if run_api._ACTIVE_RUNNER is not None else None
    if owner is None or (live := owner.sessions.get(session_id)) is None:
        return []
    with live.controls.events.lock:
        return [dict(prompt) for _route, prompt in live.controls.pending.values()]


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


def replace_the_banner(wrap: Any) -> None:
    """``wrap(banner)`` stands in for what the gateway builds a chat's terminal banner with."""
    from gateway import session_local_inventory

    session_local_inventory._cached_session_inventory = wrap(session_local_inventory._cached_session_inventory)


def ask_which_tools_answer(authority: Any, policy: Any) -> None:
    """Asks each tool of a chat's *policy* whether it answers here, which the gateway then remembers a while."""
    from gateway.session_authorities import owner_scope
    from gateway.session_local_inventory import _policy_tools

    with owner_scope(authority):
        _policy_tools(policy, policy.config(authority, secrets=False))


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


@asynccontextmanager
async def turn_before_its_message(authority: Any, session_id: str) -> Any:
    """The gateway's ``TurnRunner`` for a turn of the local chat *session_id* that no message began, in the scopes and
    with the session names an admitted one has (``gateway.session_ingress`` to ``GatewayRunner._run_agent_inner``); the
    caller says where it ends. None for a chat that is not live here, runs, or is no local one."""
    import asyncio

    from gateway.config import Platform
    from gateway.session import build_session_context
    from gateway.session_ingress import _execution_scope
    from run_agent import AIAgent

    runner, live = authority.runner, authority.sessions.get(session_id)
    source = getattr(live, "source", None)
    if source is None or source.platform != Platform.LOCAL or live.event_stream.execution:
        yield None
        return
    entry = await asyncio.to_thread(runner.session_store.lookup_by_session_key, live.route)
    if entry is None:
        yield None
        return
    with await _execution_scope(authority, None), runner._profile_scope_for_source(source):
        names = runner._set_session_env(build_session_context(source, runner.config, entry))
        try:
            display = await asyncio.to_thread(runner._run_agent_display_settings, source)
            _context, turn_runner, _adapter = runner._run_agent_build_turn_context(
                display, AIAgent, message="", source=source, session_key=entry.session_key, run_generation=None,
                context_prompt="", history=[], session_id=entry.session_id)
            yield turn_runner
        finally:
            runner._clear_session_env(names)


def the_turns_profile_read() -> tuple[Any, dict | None] | None:
    """The turn on hand as ``(its policy, its one read of its profile)``; None outside a turn."""
    from gateway.session_policy import _TURN_PROFILE

    return _TURN_PROFILE.get()


def once_a_turn[T](key: Hashable, read: Callable[[], T]) -> T:
    """*read*'s answer, from this turn when *key* was asked in it before; outside a turn, and for the answer None, it is
    read each time. *key* names everything the answer depends on that can differ within a turn."""
    turn = the_turns_profile_read()
    if turn is None:
        return read()
    of_turn, answers = _ASKED_IN.get() or (None, {})
    # MUTATION: keep them past the turn and test_a_turn_resolves_its_config_once's second turn asks nothing.
    if of_turn is not turn:
        answers = {}
        _ASKED_IN.set((turn, answers))
    if (answer := answers.get(key)) is None and (answer := read()) is not None:
        answers[key] = answer
    return answer
