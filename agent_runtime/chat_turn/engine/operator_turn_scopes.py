"""The operator turn's whole-run scope stack: the workspace turnstile and the chat root's lock first, then
the persona's profile, workdir, tool, approval, envelope and skill scopes, and the run's MCP ``ExitStack``
last so it unwinds first.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from contextlib import ExitStack, contextmanager

from agent_runtime.chat_turn.engine.operator_turn_runtime import _local_engine_prewarm_scope
from agent_runtime.chat_turn.engine.turn_lock_wait import log_root_lock_wait
from agent_runtime.agents import persona_profile_context
from agent_runtime.chat_turn.engine.profile_runner.workdir import _agent_workdir, _posix_process_home, _workspace_turnstile, last_root_lock_wait, root_run_lock

if TYPE_CHECKING:
    from agent_runtime.chat_turn.engine.operator_turn_policy import OperatorTurn

__layer__ = "lanes"

__all__ = ["scopes"]


@contextmanager
def scopes(turn: OperatorTurn, stage: str = "run"):
    """The whole-run scope stack; yields the run's MCP ``ExitStack``. ``stage`` names the step for
    the ``turn_root_lock_wait`` receipt."""

    request = turn.request
    from agent_runtime.chats import (
        chat_root_session_key_scope,
        tool_execution_scope,
    )
    from agent_runtime.tool_guards import terminal_envelope_scope
    from agent_runtime.skills import CORE_SKILL_POINTERS, skill_pointer_scope, skill_pointers, skill_runtime_scope
    from agent_runtime.chats import session_approval_scope
    from agent_runtime.chat_turn.engine.turn_attendance import person_must_answer

    pointers = skill_pointers(request.skills)
    if request.scoped_skill_index:
        pointers = skill_pointers((*CORE_SKILL_POINTERS, *pointers))
    with (
        # Run-serialization S5: a run starts only between workspace writers, then
        # holds ITS ROOT's lock — another chat root runs alongside it, including
        # while this one waits on an operator approval. Everything below binds
        # context-locally (the profile binding; the cwd in a terminal scope); the one
        # process write left is POSIX ``HOME``, serialized by its own lock.
        _workspace_turnstile(),
        root_run_lock(request.root_chat_session_id or request.tool_execution_scope_id,
                      holder="prewarm" if request.prewarm_only else "turn"),
        _posix_process_home(turn.binding),
        persona_profile_context(turn.binding, runtime_root=request.runtime_root),
        _local_engine_prewarm_scope(request),
        _agent_workdir(request.workdir),
        tool_execution_scope(request.tool_execution_scope_id),
        # Same identity, second consumer: the container scope above keys
        # sandbox reuse by the chat root; this one hands the SAME root to
        # approval.gate's session-key surface, so background spawns and
        # delegations from this run carry a session_key the completion
        # drain can resolve to a chat root (see chat_root_session_key_scope).
        chat_root_session_key_scope(request.tool_execution_scope_id),
        session_approval_scope(None if request.prewarm_only else request.root_chat_session_id,
                               requested_by_session=request.requested_by_session,
                               turn_key=request.client_message_id, person_answers=person_must_answer()),
        # Bound for the whole run so the terminal tool can resolve which
        # lane/role it is executing under. Deliberately INSIDE
        # persona_profile_context but independent of it: the envelope's
        # historical activation signal (HERMES_AGENT_RUNTIME_ROOT, exported
        # only when the persona binds a Hermes profile) is exactly what made
        # enforcement nondeterministic on this lane.
        terminal_envelope_scope(request.terminal_envelope_scope),
        skill_runtime_scope(
            surface=request.skill_surface,
            root_node_mode=request.skill_root_node_mode,
        ),
        # The agent's skill pointers (``request.skills``: its effective list and its workspace's): a name
        # one of them points at resolves in that pointer's folder for the whole run, ``skill_view`` included.
        # MUTATION: bind () here and test_a_realm_pointed_skill_loads_from_the_realm_folder_in_a_turn reddens.
        skill_pointer_scope(pointers),
        # The admitted MCP registry scope belongs to THIS run. Entered last
        # so it unwinds FIRST — teardown therefore runs while the run still
        # holds its root lock and is still inside persona_profile_context,
        # on the raised path as well as the returned one. Using a stack
        # rather than a try/finally keeps the (large) run body unindented.
        ExitStack() as mcp_scope,
    ):
        log_root_lock_wait(request, last_root_lock_wait(), stage=stage)
        yield mcp_scope

