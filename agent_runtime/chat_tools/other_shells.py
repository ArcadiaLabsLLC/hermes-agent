"""Runtimes that bring a shell of their own, for an agent that goes without the shell (``install_roots.withheld_toolsets``)
and for a run that may only use the tools it names (``tool_blocks.AllToolsBut``: a chat on read only, a guest's).

Upstream's toolsets hold back Hermes's shell. Three things run programs beside it:

* ``codex app-server`` takes the whole turn and uses tools of its own. Such an agent's turn is refused in words; the
  person grants the agent the shell or picks another runtime. (An ACP program would too: the bundle ships no
  ``agent.acp_client``.) A run that may only use the tools it names is refused for Codex and for every program that
  answers for a model (ACP, any ``external_process`` provider): none has a mode Hermes can prove changes nothing.
* a language server or project linter that a file write starts loads the project's own code (its TypeScript, its
  ``.venv``, its build scripts), which the agent may have written a moment before. A read starts neither. Such an agent has no trusted
  workspace, so upstream starts only the servers that run no project code (``agent.lsp.workspace``).
* a skill's ``!`command` `` lines, when the person switched ``skills.inline_shell`` on. Such an agent sees them as text, and so
  does a chat on read only.
  So does whoever reads a shared workspace's skill, in every edition: another member may have written it.

Hung on upstream's own functions by the eternia-harness plugin's registration. Upstream has no hook at these places.
"""

from __future__ import annotations

import functools
import os
import sys
from pathlib import Path

__layer__ = "stores"  # it reads the chat a skill is loaded for
__all__ = ["OWN_TOOLS_REFUSED", "OwnShellRefused", "brings_tools_of_its_own", "chat_names_its_tools", "hold_other_shells",
           "hold_programs_with_own_tools"]

REFUSED = ("This agent has no shell on this computer, and the Codex app brings one of its own. Allow the terminal for "
           "this agent, or choose another runtime for its model")

OWN_TOOLS_REFUSED = ("This chat may use some tools only, and the program behind its model works with tools of its own that can change "
                     "files and run commands. Choose another model for this chat, or let the chat use all tools")


class OwnShellRefused(RuntimeError):
    """The running agent may not start a program that brings its own shell; the message is for the person."""


def _shell_is_withheld() -> bool:
    from agent_runtime.install_roots import toolsets_withheld_from
    from hermes_constants import get_hermes_home

    return bool({"terminal", "code_execution"} & set(toolsets_withheld_from(get_hermes_home())))


def _names_its_tools() -> bool:
    """Whether the running turn may use only the tools its block names, as the turn bound it."""
    from agent_runtime.chat_tools.tool_blocks import AllToolsBut, blocked_tools_for

    return isinstance(blocked_tools_for(), AllToolsBut)


def brings_tools_of_its_own(agent) -> bool:
    """Whether *agent*'s model is a program that works with tools Hermes does not hand it."""
    from providers import get_provider_profile

    return (getattr(agent, "api_mode", "") == "codex_app_server"
            or str(getattr(agent, "base_url", "") or "").lower().startswith(("acp://", "acp+tcp://"))
            or getattr(get_provider_profile(str(getattr(agent, "provider", "") or "")), "auth_type", "") == "external_process")


def _refused_where_tools_are_named(ask):
    """A turn is refused before it starts (``turn_run``); this holds a fallback model and a side task to the same."""

    @functools.wraps(ask)
    def held(*args, **kwargs):
        if _names_its_tools():
            raise OwnShellRefused(OWN_TOOLS_REFUSED)
        return ask(*args, **kwargs)

    held.asks_for_the_shell = True
    return held


def _asks_for_programs_again(fall_back):
    @functools.wraps(fall_back)
    def held(*args, **kwargs):
        if _names_its_tools():
            hold_programs_with_own_tools()
        return fall_back(*args, **kwargs)

    held.asks_for_the_shell = True
    return held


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
        # MUTATION: drop either half and test_a_skills_command_lines_need_the_shell or the one after it reddens.
        if _shell_is_withheld() or _names_its_tools() or _from_a_shared_workspace(skill_dir):
            return content
        return expand(content, skill_dir, timeout)

    held.asks_for_the_shell = True
    return held


def chat_names_its_tools(name: str) -> bool:
    """Whether the saved chat a skill is loaded for, or a review asked for, is on a mode that names its tools. *name*: its session id, or its gateway route."""
    from agent_runtime.agents import profile_personas
    from agent_runtime.chat_tools.tool_permissions import permission_options_for_subject
    from agent_runtime.chats import ChatNotFound, open_chat
    from agent_runtime.upstream_doors import session_of_route
    from agent_runtime.vocabulary import tools_allowed
    from hermes_constants import get_hermes_home

    agents = profile_personas(home := get_hermes_home())  # the agent whose rules its turn runs under
    if not agents:
        return False
    try:
        with open_chat(session_of_route(name) or name, likely_home=home) as (chat, _reader):
            root = str(chat.root["id"])
    except ChatNotFound as exc:
        return exc.reason != "session_not_found"  # a store that does not read may hold a read-only chat
    return any(tools_allowed(permission_options_for_subject(agent.id, session_id=root).permission_mode).names_its_tools
               for agent in agents)


def _as_its_chat_may(preprocess):
    """A skill in front of a message, one a person opens by its command and one a schedule lends are read before the
    chat's turn binds its block, so the chat is asked here."""

    @functools.wraps(preprocess)
    def held(content, skill_dir, session_id=None, *rest, **more):
        from agent_runtime.chat_tools.tool_blocks import AllToolsBut, bound_tool_block

        if "!`" not in str(content or "") or not session_id or _names_its_tools() or not chat_names_its_tools(session_id):
            return preprocess(content, skill_dir, session_id, *rest, **more)
        with bound_tool_block(AllToolsBut(())):
            return preprocess(content, skill_dir, session_id, *rest, **more)

    held.asks_for_the_shell = True
    return held


def _hold(owner, name: str, hold) -> None:
    upstreams = getattr(owner, name)
    if not getattr(upstreams, "asks_for_the_shell", False):
        setattr(owner, name, hold(upstreams))


def hold_programs_with_own_tools() -> None:
    """For a turn that may use only the tools it names; what is held stays held. ACP's client takes a second to load, so
    not at the start of Hermes, and only where a provider that is a program is listed: which one is made of it is not
    known before its plugin makes a client."""

    from agent import chat_completion_helpers
    from agent_runtime.install_roots import runs_here
    from providers import list_providers

    # A provider's plugin may be added while the turn runs.
    _hold(chat_completion_helpers, "try_activate_fallback", _asks_for_programs_again)

    if runs_here("agent.transports.codex_app_server"):
        from agent.transports.codex_app_server_session import CodexAppServerSession

        _hold(CodexAppServerSession, "ensure_started", _refused_where_tools_are_named)
    # MUTATION: ask ``sys.modules`` for the client and test_a_fallback_that_is_a_program_answers_no_read_only_chat's does.
    if runs_here("agent.acp_client") and any(provider.auth_type == "external_process" for provider in list_providers()):
        from agent.acp_client import ACPClient

        _hold(ACPClient, "_run_prompt", _refused_where_tools_are_named)


def hold_other_shells() -> None:
    """Once a process. The language servers, and Codex for every turn of an agent, at once on an install that withholds
    the shell from anyone; on another when the first agent is built that a person switched it off for."""

    from agent import skill_preprocessing
    from agent_runtime.install_roots import installed_profile, when_an_agent_has_no_shell

    _hold(skill_preprocessing, "expand_inline_shell", _shown_as_text)
    # MUTATION: leave it out and test_a_skills_command_lines_are_text_in_a_read_only_chat runs all but the opened one.
    _hold(skill_preprocessing, "preprocess_skill_content", _as_its_chat_may)
    if (commands := sys.modules.get("agent.skill_commands")) is not None:  # it took the name when it was loaded
        commands.preprocess_skill_content = skill_preprocessing.preprocess_skill_content
    if installed_profile.toolsets_withheld():
        _hold_what_brings_a_shell()
    else:
        # MUTATION: leave it out and test_a_switched_off_shell_has_no_way_round starts the program.
        when_an_agent_has_no_shell(_hold_what_brings_a_shell)


def _hold_what_brings_a_shell() -> None:
    from agent_runtime.install_roots import runs_here

    if runs_here("agent.transports.codex_app_server"):  # a phone starts no program and ships none of these
        from agent.lsp import manager
        from agent.transports.codex_app_server import CodexAppServerClient
        from tools.builtin.files import lint

        # MUTATION: drop a row and its case in test_shell_ways_round starts the program.
        for owner, name, hold in (
                (CodexAppServerClient, "__init__", _refused_without_a_shell),
                (manager, "is_trusted_workspace", _untrusted_without_a_shell),
                (lint, "is_trusted_workspace", _untrusted_without_a_shell)):
            _hold(owner, name, hold)
