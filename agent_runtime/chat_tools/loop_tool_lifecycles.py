"""Stand-ins for the agent loop's desktop tool lifecycles when the installation does not ship them.

Upstream's loop imports four names from the terminal and browser tool lifecycles at
module import (``run_agent``: ``cleanup_vm``, ``get_active_env``, ``cleanup_browser``;
``agent.chat_completion_helpers``: ``is_persistent_env``; ``agent.tool_executor``:
``get_active_env``), and every tool round asks ``agent.subagents.spawn`` for the
delegation cap (``AIAgent._cap_delegate_task_calls``). Those modules drag in the
execution backends (Docker, SSH, Modal, Singularity), the browser supervisor and the
terminal tool, so a profile that does not ship the terminal and browser tools (the
phone wheel — and delegation, which imports the terminal tool) could not load the
loop, or could not finish a tool round. This is
the fork seam that lets the SAME loop load there — never a second loop, and no edit
to upstream.

:func:`ensure_lifecycle_placeholders` registers, for each lifecycle module that is NOT
installed, a placeholder module carrying exactly the names the loop imports, with the
answers that are true when the tool cannot exist: nothing to clean up, no active
environment, nothing persistent, no cap on a ``delegate_task`` call (with no delegation
tool registered, each such call is answered "tool does not exist" rather than dropped). Any other name raises :class:`LifecycleNotShipped`.

The loop's task cleanup (``agent.client_lifecycle._close_task_resources``) also reaches the
file tools and the computer-use tool, and the per-turn cleanup
(``agent.chat_completion_helpers.cleanup_task_resources``) asks the browser tool whether it
runs headed: absent, there is no read stamp to forget, no computer-use session to release
and no headed browser — the same answers. (Its process-registry step asks
:func:`shipped` instead: the registry's surface is too wide for a stand-in.)

Beyond the loop, four upstream modules import a switched-off module's names at module level or
ask it one question, and a stand-in answers them the same way, so those upstream files keep
upstream's bytes (lane h11-fp, 2026-09-29): ``agent.copilot_acp_client`` and
``agent.transports.codex_app_server`` bind ``terminal_backends.local.hermes_subprocess_env``
(``served_model_cli_env`` in the app-server since upstream v1.0.7)
(a loud stand-in: they start a child process only where it is shipped); ``tools.tts_tool`` and
``tools.tts_tool_lifecycle`` bind the local TTS engines (no engine, no model cache to warm or
release); ``agent.image_routing`` asks ``hermes_cli.local_runtime.capabilities`` whether the
provider is the managed local runtime (no local runtime: never). One more is a fork seam of the
phone gate (lane s2-g2): the fork's git chokepoint ``agent_runtime.vocabulary.git_cmd`` (``build_stamp``,
``build_identity``, ``repo_context`` and realm sync bind ``run_git`` at module level; no git on a
phone, so each call refuses loudly). And the secrets vault (lane s2-g5, owner decision D3): the turn
path wires and releases the password managers' prompt callbacks in ``agent.vault_backends.unlock``
(no manager on a phone: nothing to wire or release), and the ``vault.*`` RPCs reach the store and
the managers, which refuse loudly. Each is placed only when its
switched-off PACKAGE is absent, probed without importing it (``_PRESENCE``), so a desktop boot
never pays for importing a package to learn it is there.
With the real modules installed (desktop, full Hermes) it does nothing. It must run
before the loop is imported: the in-process conversation worker calls it, and so must
the phone runtime's entry point.
"""

from __future__ import annotations

import contextlib
import sys
import types
from typing import Any, Iterator

from agent_runtime.install_roots import is_lifecycle_placeholder, shipped

__layer__ = "lanes"
__all__ = ["BROWSER_CLOUD", "BROWSER_LIFECYCLE", "COMPUTER_USE_TOOL", "DELEGATE_TOOL", "EARLY", "FILE_TOOLS", "TERMINAL_LIFECYCLE", "LifecycleNotShipped",
           "ensure_lifecycle_placeholders", "is_lifecycle_placeholder", "not_shipped", "shipped"]

TERMINAL_LIFECYCLE = "terminal_backends.lifecycle"
BROWSER_LIFECYCLE = "browser.session_lifecycle"
DELEGATE_TOOL = "agent.subagents.spawn"
FILE_TOOLS = "tools.builtin.files.tool"
COMPUTER_USE_TOOL = "tools.computer_use.tool"
BROWSER_CLOUD = "browser.session_cloud"
BROWSER_SUPERVISOR = "browser.supervisor"
LOCAL_ENVIRONMENT = "terminal_backends.local"
HOSTED_SCOPE = "terminal_backends.hosted_scope"
VERCEL_SANDBOX = "terminal_backends.vercel_sandbox"
LOCAL_TTS = "speech.synthesis.local"
LOCAL_RUNTIME_CAPABILITIES = "hermes_cli.local_runtime.capabilities"
LOCAL_RUNTIME_GROWTH = "hermes_cli.local_runtime.growth"
CRON_PREFLIGHT = "cron.scheduler_preflight"
SERVICE_MANAGER = "hermes_cli.service_manager"
GIT_COMMAND = "agent_runtime.vocabulary.git_cmd"
VAULT_BACKENDS = "agent.vault_backends"
VAULT_BACKENDS_BASE = "agent.vault_backends.base"
VAULT_UNLOCK = "agent.vault_backends.unlock"
VAULT_STORE = "agent.vault_store"
LSP = "agent.lsp"
LSP_DEFERRED = "agent.lsp.deferred"
BASE_ENVIRONMENT = "terminal_backends.environment"
HERMES_TOOLS_MCP_SERVER = "agent.transports.hermes_tools_mcp_server"
WAKE = "gateway.wake"
TERMINAL_TOOL = "tools.terminal_tool"
MCP_SIGN_IN = "tools.mcp.auth.coordinator"
DASHBOARD_ROUTERS = "hermes_cli.web_routers._common"
PROCESS_REGISTRY = "terminal_backends.process_registry"
#: ``HERMES_TOOLS_MCP_SERVER_NAME`` as upstream spells it (``agent/transports/hermes_tools_mcp_server.py``);
#: ``tests/agent_runtime/chat_tools/test_loop_tool_lifecycles.py`` holds the two equal.
HERMES_TOOLS_MCP_SERVER_NAME = "hermes-tools"


class LifecycleNotShipped(RuntimeError):
    """Something beyond the loop's cleanup reached a tool lifecycle this installation lacks."""


class _LifecyclePlaceholder(types.ModuleType):
    __hermes_placeholder__ = True

    def __getattr__(self, name: str):
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        raise LifecycleNotShipped(f"{self.__name__}.{name} is not in this installation")


def _no_cleanup(task_id: Any = None, **_kwargs: Any) -> None:
    return None


def _no_env(task_id: Any) -> None:
    return None


def _not_persistent(task_id: Any) -> bool:
    return False


def _not_headed() -> bool:
    return False


def _no_delegation_cap() -> int:
    return sys.maxsize


def _no_hosted_scope() -> None:
    return None


@contextlib.contextmanager
def _no_shell_state(chain: Any = ()) -> Iterator[None]:
    yield


def _not_managed(provider: Any = None, base_url: Any = None, *_args: Any, **_kwargs: Any) -> bool:
    return False


def _no_callback(*_args: Any, **_kwargs: Any) -> None:
    return None


def _no_lsp_verdicts(agent: Any, *_args: Any, **_kwargs: Any) -> list:
    return []


def not_shipped(module: str, name: str):
    """A stand-in for ``module.name`` where *module* is not shipped: calling it raises.

    For an upstream module-level ``from module import name`` whose ImportError guard needs a
    binding: the importer loads (the phone wheel omits *module*), and the one path that would
    have used the name — spawning a child process, say — fails loudly instead of silently.
    """

    def unavailable(*_args: Any, **_kwargs: Any) -> Any:
        raise LifecycleNotShipped(f"{module}.{name} is not in this installation")

    unavailable.__name__ = unavailable.__qualname__ = name
    return unavailable


def _loud(module: str, *names: str) -> dict[str, Any]:
    return {name: not_shipped(module, name) for name in names}


def _absent_object(module: str, name: str) -> Any:
    """A stand-in for a module-level instance of *module* where *module* is not shipped: any attribute raises."""

    class Absent:
        def __getattr__(self, attr: str) -> Any:
            raise LifecycleNotShipped(f"{module}.{name}.{attr} is not in this installation")

        def __repr__(self) -> str:
            return f"<{module}.{name}: not in this installation>"

    return Absent()


def _absent_class(module: str, name: str, base: type = object) -> type:
    """A stand-in for a class of *module* where *module* is not shipped: constructing one raises. ``base``: an
    exception class where importers name it in an ``except`` clause."""

    def __init__(self, *_args: Any, **_kwargs: Any) -> None:
        raise LifecycleNotShipped(f"{module}.{name} is not in this installation")

    return type(name, (base,), {"__init__": __init__, "__module__": module})


#: module -> the names upstream imports from it, as the absent tool answers them.
_LOOP_NAMES: dict[str, dict[str, Any]] = {
    # The execution backends' base environment (upstream v0.23.6 moved the terminal scope and the file tools'
    # workspace paths into ``terminal_backends``, whose ``__init__`` binds ``BaseEnvironment``): a phone runs
    # no backend, so it ships the package's light modules and none of its environments. First: probing any
    # ``terminal_backends`` module below imports the package, which needs this answer.
    # Upstream v1.0.7's user-device binding (gateway.session_authority's import chain) binds the shell-state
    # scope at module level; with no backend there is no per-task shell snapshot to scope.
    BASE_ENVIRONMENT: {"BaseEnvironment": _absent_class(BASE_ENVIRONMENT, "BaseEnvironment"),
                       "shell_state_scope": _no_shell_state},
    TERMINAL_LIFECYCLE: {"cleanup_vm": _no_cleanup, "get_active_env": _no_env, "is_persistent_env": _not_persistent},
    BROWSER_LIFECYCLE: {"cleanup_browser": _no_cleanup},
    DELEGATE_TOOL: {"_get_max_concurrent_children": _no_delegation_cap},
    FILE_TOOLS: {"clear_file_ops_cache": _no_cleanup},
    COMPUTER_USE_TOOL: {"release_computer_use_session": _no_cleanup},
    BROWSER_CLOUD: {"is_headed_mode": _not_headed},
    BROWSER_SUPERVISOR: {"SUPERVISOR_REGISTRY": _absent_object(BROWSER_SUPERVISOR, "SUPERVISOR_REGISTRY")},
    # ``agent.transports.codex_app_server`` binds ``served_model_cli_env`` (upstream v1.0.7; ``hermes_subprocess_env``
    # before it, which ``agent.copilot_acp_client`` still asks for lazily).
    # ``tools.vision_tools_video_prep`` binds ``build_subprocess_env``: a phone starts no ffmpeg.
    LOCAL_ENVIRONMENT: _loud(LOCAL_ENVIRONMENT, "build_subprocess_env", "hermes_subprocess_env", "served_model_cli_env"),
    # ``hermes_cli.vercel_auth`` (``hermes_cli.status`` imports it) reads a sandbox's credentials: no sandbox here.
    VERCEL_SANDBOX: {"RoutedCredentialsMissing": _absent_class(VERCEL_SANDBOX, "RoutedCredentialsMissing", ValueError),
                     **_loud(VERCEL_SANDBOX, "multiplexed_gateway_credentials")},
    # Upstream v0.23.6 keys the tool-definitions memo and the hosted tool refusal on
    # ``terminal_backends.hosted_scope.hosted_scope()`` (tools.schemas, tools.context); a phone serves no
    # hosted tenant, so it answers as a local install does: no hosted scope.
    HOSTED_SCOPE: {"hosted_scope": _no_hosted_scope},
    LOCAL_TTS: {"_LOCAL_TTS_MODEL_CACHES": types.MappingProxyType({}),
                **_loud(LOCAL_TTS, "_generate_kittentts", "_generate_neutts", "_generate_piper_tts",
                        "_load_kittentts_model_for_config", "_load_piper_voice_for_config")},
    LOCAL_RUNTIME_CAPABILITIES: {"is_managed_provider": _not_managed,
                                 "managed_reasoning_efforts": _no_callback,
                                 "managed_reasoning_effort_overrides": _no_callback,
                                 **_loud(LOCAL_RUNTIME_CAPABILITIES, "managed_model_supports_vision")},
    LOCAL_RUNTIME_GROWTH: {"is_managed_endpoint": _not_managed},  # the prompt-cache clock asks after a call
    # A home's provider check at boot asks cron's default route (cron is off: none), and creating a profile asks which
    # supervisor would run its gateway (a phone app has none).
    CRON_PREFLIGHT: {"cron_default_provider": lambda _cfg: ""},
    SERVICE_MANAGER: {"detect_service_manager": lambda: "none", **_loud(SERVICE_MANAGER, "get_service_manager")},
    GIT_COMMAND: _loud(GIT_COMMAND, "ORIGIN_PUSH_URL", "UNTRACKED_PATHS_Z", "VERIFY_HEAD", "run_git"),
    # The secrets vault (owner decision D3, 2026-09-30: the phone drops the local store and the
    # password managers; the host's secure store is its vault). Every turn wires the managers'
    # per-thread prompt callbacks (tui_gateway.agent_callbacks, tools.context) and a session's
    # end releases its unlocks (tui_gateway.session_lifecycle): with no manager there is nothing to
    # prompt for and nothing to release. The vault.* RPCs (tui_gateway.methods_vault) reach the
    # store and the managers, which raise: each answers "not in this installation".
    VAULT_UNLOCK: {name: _no_callback for name in (
        "set_unlock_prompt_callback", "get_unlock_prompt_callback", "set_save_login_prompt_callback",
        "get_save_login_prompt_callback", "set_code_prompt_callback", "get_code_prompt_callback",
        "get_current_session_id", "set_current_session_id", "release_session")} | _loud(VAULT_UNLOCK, "lock"),
    VAULT_BACKENDS: _loud(VAULT_BACKENDS, "enabled_backends", "backend_for_handle"),
    VAULT_BACKENDS_BASE: {"LoginBackend": _absent_class(VAULT_BACKENDS_BASE, "LoginBackend"),
                          **_loud(VAULT_BACKENDS_BASE, "external_backend_classes", "is_installed")},
    VAULT_STORE: _loud(VAULT_STORE, "get_vault_store"),
    # Language servers (upstream v0.22.4): the tool executor and the turn context import
    # ``agent.lsp.deferred`` at module level to forward late verdicts on edits, and the turn end
    # settles them. With no language server shipped there is no check running and no verdict.
    LSP: {},
    LSP_DEFERRED: {"forward_to_agent": _no_callback, "settle_for_agent": _no_lsp_verdicts},
    # The Codex app-server's tool bridge (upstream v0.23.6): the Codex runtime binds its MCP server name at
    # module level, and the module builds its tool signatures with pydantic, which a phone leaves out. The
    # bridge runs in the app-server's child process, which a phone never starts; the name is a constant.
    HERMES_TOOLS_MCP_SERVER: {"HERMES_TOOLS_MCP_SERVER_NAME": HERMES_TOOLS_MCP_SERVER_NAME},
    # The gateway's wake post (upstream v0.23.6 posts it to the API server's loopback with aiohttp, which a phone
    # leaves out): the kanban watchers' notifier binds its profile-ownership check at module level, and the
    # kanban board is off on a phone, so the check is never asked there.
    WAKE: _loud(WAKE, "session_owned_by_profile"),
    # The terminal tool's task keys and session cwd (upstream v1.0.7): gateway.session_authority imports the
    # user-device bridge, whose binding imports these at module level. A phone runs no shell and serves no
    # device="user" route (the bridge binds one only when the session has a connected device), so each raises.
    # Every tool call's dispatch (``tools.calls``) imports the same bridge's ``device_dispatch``, which binds
    # three more of the terminal tool's names and the process registry at module level; a call with no
    # ``device`` (or ``device="agent"``) runs as before and never reaches them.
    TERMINAL_TOOL: _loud(TERMINAL_TOOL, "_qualify_task_key", "_resolve_container_alias", "_shell_state_chain",
                         "clear_session_cwd", "get_session_cwd", "record_session_cwd", "register_task_env_overrides",
                         "resolve_task_overrides", "tool_session_cwd") | {"_get_approval_callback": _no_callback},
    # The connection manager (``tools.connectors.mcp_ops``) binds an MCP sign-in and the dashboard routers' config
    # scope at module level; a phone runs no MCP client (``mcp.client: false``) and serves no dashboard, and the
    # routers' module needs fastapi, so without a stand-in the connections tool does not load there.
    MCP_SIGN_IN: _loud(MCP_SIGN_IN, "interactive_login"),
    DASHBOARD_ROUTERS: _loud(DASHBOARD_ROUTERS, "config_write_scope"),
    PROCESS_REGISTRY: {"process_registry": _absent_object(PROCESS_REGISTRY, "process_registry")},
}

#: module -> the module whose presence decides it, when that is its switched-off PACKAGE: probing the
#: package's spec does not run its ``__init__`` (``hermes_cli.local_runtime``'s imports the whole runtime).
_PRESENCE: dict[str, str] = {
    LOCAL_RUNTIME_CAPABILITIES: "hermes_cli.local_runtime",
    LOCAL_RUNTIME_GROWTH: "hermes_cli.local_runtime",
    CRON_PREFLIGHT: "cron",
    VAULT_BACKENDS_BASE: VAULT_BACKENDS,
    VAULT_UNLOCK: VAULT_BACKENDS,
    LSP_DEFERRED: LSP,
    # The bundle carries the module (kept code reaches it lazily) but not the library it imports first.
    DASHBOARD_ROUTERS: "fastapi",
}


#: The placeholders an importer outside ``tools`` / ``plugins`` needs before the embedded entry's
#: ``start()`` mounts the forced tree: upstream v0.22.4's ``hermes_state_common`` reaches
#: ``agent.turn_context`` (and its ``agent.lsp.deferred`` import) at module import.
# Course registration also binds the git door before the first request.
# The default workspace's first agent creates a profile before the serve starts.
EARLY = (LSP, LSP_DEFERRED, GIT_COMMAND, SERVICE_MANAGER)


def ensure_lifecycle_placeholders(modules: tuple[str, ...] | None = None) -> tuple[str, ...]:
    """Register a placeholder for each loop lifecycle module not installed (only *modules*, when
    given); returns those placed."""
    placed = []
    for module, names in _LOOP_NAMES.items():
        if modules is not None and module not in modules:
            continue
        if module in sys.modules or shipped(_PRESENCE.get(module, module)):
            continue
        stand_in = _LifecyclePlaceholder(module, f"Placeholder: {module} is not shipped in this installation.")
        for name, answer in names.items():
            setattr(stand_in, name, answer)
        sys.modules[module] = stand_in
        placed.append(module)
    for module in placed:  # ``from package import submodule`` reads the attribute, as after a real import
        parent, _, child = module.rpartition(".")
        if parent in placed:
            setattr(sys.modules[parent], child, sys.modules[module])
    return tuple(placed)
