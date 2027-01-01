"""The run's context-local process facts: what a turn used to publish through ``os.environ``.

Plan: ``docs/agent-runtime-harness/archive/run-serialization-retirement-2026-10-15.md``.
``persona_profile_context`` writes ``HERMES_AGENT_RUNTIME_ROOT`` and ``HERMES_AUTH_HOME``
into the process env for the width of a turn, and that write is sound only while one turn
runs at a time (``profile_runner.workdir.WORKDIR_LOCK``). This module is the per-context
channel that replaces it:

* the turn's runtime root is bound and read in ``install_roots.run_root``;
* :func:`apply_run_context_child_env` is the ONE spawn seam: upstream
  ``tools/environments/local.py::_apply_profile_home`` calls it for every factory-built
  child env, so a child carries this run's root and auth home even when nobody wrote them
  into ``os.environ``.

With nothing bound every function is a no-op and the process env answers as before.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, MutableMapping
from contextlib import contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING

from agent_runtime.install_roots import RUNTIME_ROOT_ENV, bound_runtime_root

if TYPE_CHECKING:
    from agent_runtime.vocabulary import RpcCaller

__layer__ = "models"

__all__ = [
    "TURN_AUTHORITY_ENV",
    "apply_run_context_child_env",
    "environ_of_no_chat",
    "turn_authority_scope",
    "turn_requester",
    "turn_submission",
]

AUTH_HOME_ENV = "HERMES_AUTH_HOME"
#: The serve's random per-turn token for the requester of the turn this shell runs in (row
#: ``RT-PKG-A-HARNESS-COMMAND-AN-AGENT-RUNS-FROM-ITS-SHELL-IS-NOT-THE-MACHINE-OWNER``). Under the ``HERMES_SESSION_``
#: prefix so a shared shell snapshot never keeps it (``environment_session_env``'s exclusion).
TURN_AUTHORITY_ENV = "HERMES_SESSION_TURN_AUTHORITY"

_TURN_AUTHORITY: ContextVar[str] = ContextVar("hermes_turn_authority", default="")
_TURN_SUBMISSION: ContextVar[str] = ContextVar("hermes_turn_submission", default="")
_TURN_REQUESTER: ContextVar[RpcCaller | None] = ContextVar("hermes_turn_requester", default=None)


@contextmanager
def turn_authority_scope(requester: RpcCaller, token: str, submission_id: str = "") -> Iterator[None]:
    """Bind who started the turn, the submission it answers on the session owner, and the opaque token a serve holds for
    them (``""``: none), for its tool threads (``contextvars`` copy onto them). Never written to ``os.environ`` or a file."""

    bound, reset = _TURN_REQUESTER.set(requester), _TURN_AUTHORITY.set(token or "")
    sent = _TURN_SUBMISSION.set(submission_id)
    try:
        yield
    finally:
        _TURN_SUBMISSION.reset(sent)
        _TURN_AUTHORITY.reset(reset)
        _TURN_REQUESTER.reset(bound)


def turn_requester() -> RpcCaller | None:
    """Who started the turn on this thread; ``None`` outside one."""

    return _TURN_REQUESTER.get()


def turn_submission() -> str:
    """The submission id of the turn the session owner runs on this thread; ``""`` outside one."""

    return _TURN_SUBMISSION.get()


def apply_run_context_child_env(env: MutableMapping[str, str]) -> None:
    """Write this context's runtime root and auth home into a child env, in place.

    Only values a run BOUND are written; with none bound the child keeps whatever its base
    env carried, exactly as before this seam existed.
    """

    root = bound_runtime_root()
    if root:
        env[RUNTIME_ROOT_ENV] = root
    from agent_runtime.install_roots import get_hermes_auth_home_override

    auth_home = get_hermes_auth_home_override()
    if auth_home:
        env[AUTH_HOME_ENV] = auth_home
    # A command run in a turn carries that turn's token and nothing else's; outside a turn none at all, so a
    # token from the serve's own environment can never reach a child.
    # MUTATION: skip this and test_a_turns_shell_carries_its_own_token_only sees no token in the turn's command.
    token = _TURN_AUTHORITY.get()
    if token:
        env[TURN_AUTHORITY_ENV] = token
    else:
        env.pop(TURN_AUTHORITY_ENV, None)


def environ_of_no_chat(environ: Mapping[str, str]) -> dict[str, str]:
    """*environ* for a program that is no chat's: a service, or a command that a feed names."""

    from agent.delegation_context import DELEGATED_CHILD_ENV_MARKER
    from agent.turn_lineage import TURN_LINEAGE_ENV
    from agent_runtime.upstream_doors import chat_env_names

    of_a_chat = {TURN_AUTHORITY_ENV, TURN_LINEAGE_ENV, DELEGATED_CHILD_ENV_MARKER, *chat_env_names()}
    return {name: value for name, value in environ.items() if name not in of_a_chat}
