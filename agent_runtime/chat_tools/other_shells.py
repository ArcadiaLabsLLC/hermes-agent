"""Runtimes that bring a shell of their own, for an agent the shell is withheld from (``install_roots.withheld_toolsets``).

Upstream's toolsets hold back Hermes's shell. Two things run programs beside it:

* ``codex app-server`` takes the whole turn and uses tools of its own. Such an agent's turn is refused in words; the
  person grants the agent the shell or picks another runtime. (An ACP program would too: the bundle ships no
  ``agent.acp_client``.)
* a language server or project linter that a file write starts loads the project's own code (its TypeScript, its
  ``.venv``, its build scripts), which the agent may have written a moment before. Such an agent has no trusted
  workspace, so upstream starts only the servers that run no project code (``agent.lsp.workspace``).

* a skill's ``!`command` `` lines, when the person switched ``skills.inline_shell`` on: such an agent could write itself
  a skill and read it. It sees them as text. In every edition so does whoever reads a shared workspace's skill, which
  another member may have written.

* a hook folder of a Hermes home (``<home>/hooks``), which upstream loads at start with no list and no question. The
  bundled edition ships none and shows them nowhere, and one lying there may be an agent's, so none is loaded.

Hung on upstream's own functions by the eternia-harness plugin's registration. Upstream has no hook at these places.
"""

from __future__ import annotations

import functools
import logging
import os
from pathlib import Path

__layer__ = "policy"
__all__ = ["OwnShellRefused", "hold_other_shells"]

logger = logging.getLogger(__name__)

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


def _from_a_shared_workspace(skill_dir: Path | None) -> bool:
    """Whether the skill lives in a shared workspace's copy: ``<its repository>/realms/<realm>/skills/<skill>``
    (``realm_git.realm_skills_dir``), a repository of the person's own choosing included."""

    parents = Path(os.path.realpath(skill_dir)).parents if skill_dir is not None else ()
    return any(folder.name == "skills" and folder.parent.parent.name == "realms"
               and (folder.parents[2] / ".git").exists() for folder in parents if len(folder.parents) > 2)


def _shown_as_text(expand):
    @functools.wraps(expand)
    def held(content, skill_dir, timeout):
        # MUTATION: drop either half and test_a_skills_command_lines_run_only_as_the_persons_own_with_the_shell reddens.
        if _shell_is_withheld() or _from_a_shared_workspace(skill_dir):
            return content
        return expand(content, skill_dir, timeout)

    held.asks_for_the_shell = True
    return held


def _no_home_hooks(load):
    @functools.wraps(load)
    def held(registry):
        from agent_runtime.install_roots import installed_profile
        from hermes_constants import get_hermes_home

        if not installed_profile.toolsets_withheld():
            return load(registry)
        # MUTATION: load them and test_a_hook_that_lies_in_a_home_is_not_loaded reddens.
        folder = get_hermes_home() / "hooks"
        if folder.is_dir() and any(folder.iterdir()):
            logger.warning("the hooks in %s were not loaded: this edition runs none", folder)
        return None

    held.asks_for_the_shell = True
    return held


def hold_other_shells() -> None:
    """Once a process. All but the skills' lines only on an install that withholds the shell from anyone."""

    from agent import skill_preprocessing
    from agent_runtime.install_roots import installed_profile, runs_here

    if not getattr(skill_preprocessing.expand_inline_shell, "asks_for_the_shell", False):
        skill_preprocessing.expand_inline_shell = _shown_as_text(skill_preprocessing.expand_inline_shell)
    if not installed_profile.toolsets_withheld():
        return
    from gateway.hooks import HookRegistry

    if not getattr(HookRegistry.discover_and_load, "asks_for_the_shell", False):
        HookRegistry.discover_and_load = _no_home_hooks(HookRegistry.discover_and_load)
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
