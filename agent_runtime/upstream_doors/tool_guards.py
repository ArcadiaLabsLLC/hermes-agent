"""The tools' private helpers: the terminal's guards, foreground timeouts, env bridge and host-pid kill, the file tools' path resolution, the address judge of the web tools and the smart-approval verdict setting.

Hook-PR rows (each door goes when upstream publishes its name):
- ``FH-UP-THE-TOOL-REGISTRY-PUBLISHES-ITS-REGISTRATION-GENERATION``
- ``FH-UP-THE-TERMINAL-FILE-AND-APPROVAL-TOOLS-PUBLISH-THEIR-GUARDS-PATHS-AND-TIMEOUTS``
"""

from __future__ import annotations

import functools
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

__layer__ = "models"
__all__ = [
    "key_folders",
    "key_names",
    "address_is_private",
    "approval_verdict_reasoning",
    "effective_approval_mode",
    "ensure_terminal_env_bridged",
    "file_tool_path_for_task",
    "guarded_lookup",
    "hear_of_commands_with_no_known_end",
    "looks_like_help_or_version_command",
    "note_who_waits_for_a_command",
    "private_addresses_allowed",
    "strip_quotes",
    "terminal_foreground_timeouts",
    "tool_registry_generation",
    "valid_approval_modes",
    "wrap_approval_answers",
    "wrap_call_refusals",
]


def looks_like_help_or_version_command(command: str) -> bool:
    """``tools.terminal_tool_guards._looks_like_help_or_version_command`` — read by ``terminal_policy``."""
    from tools.terminal_tool_guards import _looks_like_help_or_version_command

    return _looks_like_help_or_version_command(command)


def note_who_waits_for_a_command() -> None:
    """Wraps ``tools.terminal_tool_background._register_completion_watcher``. Upstream writes a background command down as
    it starts, before it knows that its agent waits for the end, and not again: the Hermes after a crash took the command
    over and told nobody that it was done."""
    from tools import terminal_tool_background as background

    register = background._register_completion_watcher
    if hasattr(register, "__wrapped__"):
        return

    @functools.wraps(register)
    def and_write_it_down(process_registry, *args):
        register(process_registry, *args)
        process_registry._write_checkpoint()

    background._register_completion_watcher = and_write_it_down


def hear_of_commands_with_no_known_end(noted_in: Callable[[], Path], heard: Callable[[dict[str, Any]], None]) -> None:
    """Wraps ``ProcessRegistry.recover_from_checkpoint`` and ``._prune_uncollected_detached``: ``heard`` gets each command
    somebody waits for that a crash left running and that is gone by the next start, or goes after it. ``noted_in``: the
    file the commands of the home at hand are written down in."""
    from terminal_backends.process_registry import ProcessRegistry

    recover, prune = ProcessRegistry.recover_from_checkpoint, ProcessRegistry._prune_uncollected_detached
    if hasattr(recover, "__wrapped__"):
        return
    names = ("session_id", "command", "session_key", "task_id", "owner_task_id", "parent_session_id")

    @functools.wraps(recover)
    def recover_and_say(self) -> int:
        try:
            noted = json.loads(noted_in().read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            noted = []
        recovered = recover(self)
        for row in noted if isinstance(noted, list) else ():
            if isinstance(row, dict) and row.get("notify_on_complete") and self.get(row.get("session_id")) is None:
                heard({name: str(row.get(name) or "") for name in names})
        return recovered

    @functools.wraps(prune)
    def prune_and_say(self, session):
        left = prune(self, session)
        if session.notify_on_complete:
            heard({"session_id": session.id, **{name: str(getattr(session, name, "") or "") for name in names[1:]}})
        return left

    ProcessRegistry.recover_from_checkpoint, ProcessRegistry._prune_uncollected_detached = recover_and_say, prune_and_say


def strip_quotes(text: str) -> str:
    """``tools.terminal_tool_guards._strip_quotes`` — read by ``terminal_policy``."""
    from tools.terminal_tool_guards import _strip_quotes

    return _strip_quotes(text)


def terminal_foreground_timeouts(terminal: object) -> tuple[int, int]:
    """``(default, cap)`` seconds of a FOREGROUND ``terminal`` call: the
    resolved ``tools.terminal_tool._get_env_config()["timeout"]`` and the public
    ``FOREGROUND_MAX_TIMEOUT`` — the two numbers ``_plan_execution`` decides a
    call's deadline from. Read by ``getattr`` on the module the caller already
    holds (never imported here). Raises when either is missing; the caller
    degrades to "no timeout known".
    Widening candidate: publish ``terminal_tool.effective_foreground_timeout()``."""
    config = terminal._get_env_config()
    return int(config["timeout"]), int(terminal.FOREGROUND_MAX_TIMEOUT)


def ensure_terminal_env_bridged() -> None:
    """``tools.terminal_tool._ensure_terminal_env_bridged``: copy the terminal config into ``TERMINAL_*`` env once,
    called by ``profile_runner.workdir`` (only where the terminal tool runs) before it snapshots that scope."""
    from tools.terminal_tool import _ensure_terminal_env_bridged

    _ensure_terminal_env_bridged()


def file_tool_path_for_task(filepath: str, task_id: str = "default"):
    """``terminal_backends.workspace_paths._resolve_path_for_task`` — the path a file tool's ``path`` argument
    names for *task_id*, resolved as the file tools resolve it (a ``Path`` on the host, a
    ``PurePosixPath`` for a container or remote task). Lens's undo (``agent_runtime/lens/undo.py``)
    snapshots exactly the file the tool is about to write."""

    from terminal_backends.workspace_paths import _resolve_path_for_task

    return _resolve_path_for_task(filepath, task_id)


def approval_verdict_reasoning() -> dict | None:
    """The smart-approval guardian's reasoning setting for its one-word verdict (thinking off unless the
    operator set ``auxiliary.approval`` reasoning) — read so Lens's fork-owned guardian call
    (``agent_runtime/lens/guardian.py``) sends exactly what the shell guardian sends."""

    from approval.smart import _verdict_reasoning

    return _verdict_reasoning()


def effective_approval_mode() -> str:
    """Read the active policy after the native hosted-room and task checks."""
    from approval.context import _get_approval_mode

    return _get_approval_mode()


def address_is_private(address) -> bool:
    """The web tools' judge of one resolved address, this installation's exceptions aside."""
    from utils.url_safety import _is_blocked_ip

    return _is_blocked_ip(address)


def private_addresses_allowed() -> bool:
    """This installation's switch for private addresses (``security.allow_private_urls`` and its older names)."""
    from utils.url_safety import _global_allow_private_urls

    return _global_allow_private_urls()


def guarded_lookup(host: str, port: int):
    """The name lookup the web tools' judge makes, so a caller judges the same answer."""
    from utils.url_safety import _getaddrinfo

    return _getaddrinfo(host, port)


def valid_approval_modes() -> tuple[str, ...]:
    """The native policy vocabulary in precedence order."""
    from approval.context import _VALID_MODES

    return _VALID_MODES


def tool_registry_generation() -> int:
    """Read the registration counter under the registry's own lock."""
    from tools.registry import registry

    return registry.generation


def wrap_call_refusals(when_loaded, *, names, scope, check) -> None:
    """Hang three wraps on where upstream turns a call back before any hook: *names* on the words for a name the agent was
    not sent (``agent.conversation_loop._invalid_tool_name_error_content``), *scope* on those for one out of its search
    (``tools.deferral.scope_block_reason``), *check* on the check itself (``agent.turn_tool_round.validate_tool_calls``).
    Once each, by *when_loaded* (``vocabulary.when_whole``): a start loads none of the modules. By name: one upstream drops raises there."""
    from functools import partial

    def hang(name, wrap, module):
        step = getattr(module, name)
        if not hasattr(step, "eternias"):
            wrapped = wrap(step)
            wrapped.eternias = True
            setattr(module, name, wrapped)

    for module, name, wrap in (("agent.conversation_loop", "_invalid_tool_name_error_content", names),
                               ("tools.deferral", "scope_block_reason", scope),
                               ("agent.turn_tool_round", "validate_tool_calls", check)):
        when_loaded(module, "wrap_call_refusals", partial(hang, name, wrap))


def wrap_approval_answers(when_loaded, **wraps) -> None:
    """Hang *wraps* (the gate's own name for a step -> what wraps it) on how upstream asks for, keeps and reads an
    approval's answer; ``approval.gateway_wait`` is asked under its own name too. Once each, by *when_loaded*
    (``vocabulary.when_whole``): a process that asks nobody loads neither. By name: upstream publishes none of these
    steps, and one it drops raises there."""
    from functools import partial

    def hang(names, module):
        for name in names:
            step = getattr(module, name)
            if not hasattr(step, "eternias"):
                wrapped = wraps[name](step)
                wrapped.eternias = True
                setattr(module, name, wrapped)

    # The wait first: the gate takes its name as it loads, and one wrapped already is left as it is.
    when_loaded("approval.gateway_wait", "wrap_approval_answers", partial(hang, ["_await_gateway_decision"]))
    when_loaded("approval.gate", "wrap_approval_answers", partial(hang, list(wraps)))


def key_folders() -> tuple[Path, Path, set[str]]:
    """Where keys may lie: the bound home, the root its profiles are in, and the user's own home folders, resolved."""
    from agent.file_safety import _guard_homes, _hermes_home_path, _hermes_root_path

    return _hermes_home_path(), _hermes_root_path(), _guard_homes()


def key_names() -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The files and the folders with keys or sign-ins in each of Hermes' homes."""
    from agent.file_safety import _CREDENTIAL_FILE_NAMES, _READ_DENIED_DIRS

    return tuple(_CREDENTIAL_FILE_NAMES), tuple(entry[0] for entry in _READ_DENIED_DIRS)
