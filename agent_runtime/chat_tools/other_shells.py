"""Runtimes that bring a shell of their own, for an agent the shell is withheld from (``install_roots.withheld_toolsets``).

Upstream's toolsets hold back Hermes's shell. Two things run programs beside it:

* ``codex app-server`` takes the whole turn and uses tools of its own. Such an agent's turn is refused in words; the
  person grants the agent the shell or picks another runtime. (An ACP program would too: the bundle ships no
  ``agent.acp_client``.)
* a language server or project linter that a file write starts loads the project's own code (its TypeScript, its
  ``.venv``, its build scripts), which the agent may have written a moment before. Such an agent has no trusted
  workspace, so upstream starts only the servers that run no project code (``agent.lsp.workspace``).

Hung on upstream's own functions by the eternia-harness plugin's registration. Upstream has no hook at these places.
"""

from __future__ import annotations

import functools

__layer__ = "policy"
__all__ = ["OwnShellRefused", "hold_other_shells"]

REFUSED = ("This agent has no shell on this computer, and the Codex app brings one of its own. Allow the terminal for "
           "this agent, or choose another runtime for its model")


class OwnShellRefused(RuntimeError):
    """The running agent may not start a program that brings its own shell; the message is for the person."""


def _shell_is_withheld() -> bool:
    from agent_runtime.install_roots import toolsets_withheld_from
    from hermes_constants import get_hermes_home

    return bool({"terminal", "code_execution"} & set(toolsets_withheld_from(get_hermes_home())))


def _refused_without_a_shell(start):
    @functools.wraps(start)
    def held(*args, **kwargs):
        if _shell_is_withheld():
            raise OwnShellRefused(REFUSED)
        return start(*args, **kwargs)

    held.asks_for_the_shell = True
    return held


def _untrusted_without_a_shell(trusted):
    @functools.wraps(trusted)
    def held(*args, **kwargs):
        return trusted(*args, **kwargs) and not _shell_is_withheld()

    held.asks_for_the_shell = True
    return held


def hold_other_shells() -> None:
    """Once a process, and only on an install that withholds the shell from anyone."""

    from agent_runtime.install_roots import installed_profile, runs_here

    if not installed_profile.toolsets_withheld():
        return
    if runs_here("agent.transports.codex_app_server"):  # a phone starts no program and ships none of these
        from agent.lsp import manager
        from agent.transports.codex_app_server import CodexAppServerClient
        from tools.builtin.files import lint

        # MUTATION: drop a row and its case in test_shell_ways_round starts the program.
        for owner, name, hold in (
                (CodexAppServerClient, "__init__", _refused_without_a_shell),
                (manager, "is_trusted_workspace", _untrusted_without_a_shell),
                (lint, "is_trusted_workspace", _untrusted_without_a_shell)):
            upstreams = getattr(owner, name)
            if not getattr(upstreams, "asks_for_the_shell", False):
                setattr(owner, name, hold(upstreams))
