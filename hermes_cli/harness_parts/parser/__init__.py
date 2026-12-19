"""The ``hermes harness`` argparse tree: ``PARSER_FAMILIES``, and the door onto it.

This file is the MAP of the tree. Entry points: ``hermes_cli.harness_parts.entry.setup_harness_parser``
(the plugin door) calls :func:`populate_parser`; :func:`build_parser` starts from a
subparsers action (the contract dump, the fixture generator, the serve argv lane,
the tests).

Modules (all wiring; each holds one ``add_<family>(subs)`` per family and binds
its ``func=`` handlers BY NAME through ``lazy`` — the tree imports no handler):

- ``machine``: adds the machine-level verbs: init, roots, gateway, status, providers, usage, doctor,
  health, verify, config, observe, contracts, worktree, install-harness-skills, serve (with its lazy
  trampolines), work and builds.
- ``scope``: adds the workspace and realm verbs, with realm sync and the realm skill and agent selections.
- ``auth``: adds ``harness auth``: connect a provider by key or sign-in without a terminal prompt.
- ``surfaces``: adds the Mission Control surface verbs: flow, skills, prompt-context, board, office, level
  and map.
- ``persona``: adds the persona, mission-chat, persona-instance, query and agent verbs.
- ``characters``: adds the pets and characters artifact verbs.
- ``common_args``: the argument groups several families share: the stage42 output globals and the
  coordinator permission flags.
- ``execution_identity``: adds and answers ``harness execution-identity``: identifies this Hermes install
  without starting a service.
- ``update``: adds ``harness update check`` and ``apply`` for the source checkout's origin update.
- ``lazy``: binds a verb's handler by module and name, importing it only when that verb is parsed.

Routing is data (program rule 12): the ORDER of ``PARSER_FAMILIES`` is the order
``hermes harness --help`` lists the families and the order
``tests/fixtures/hermes_cli_contract.json`` records them. Never imported from
here: ``hermes_cli.harness_parts.entry`` (W0-G6).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final

from .auth import add_auth
from .characters import add_characters, add_pets
from .common_args import _add_stage42_global_args
from .machine import (
    add_builds,
    add_config,
    add_contracts,
    add_doctor,
    add_gateway,
    add_health,
    add_init,
    add_install_harness_skills,
    add_observe,
    add_providers,
    add_roots,
    add_serve,
    add_status,
    add_usage,
    add_verify,
    add_work,
    add_worktree,
)
from .persona import add_agent, add_mission_chat, add_persona, add_persona_instance, add_query
from .scope import add_realm, add_workspace
from .execution_identity import add_execution_identity
from .lazy import LazyHandlerParser
from .update import add_update
from .surfaces import (
    add_board,
    add_flow,
    add_level,
    add_map,
    add_office,
    add_prompt_context,
    add_skills,
)

__layer__ = "wiring"
__all__ = ["PARSER_FAMILIES", "build_parser", "harness_command", "populate_parser"]

#: Every ``hermes harness`` family, in the order the tree lists them.
PARSER_FAMILIES: Final[tuple[Callable[[object], None], ...]] = (
    add_execution_identity,
    add_auth,
    add_init,
    add_update,
    add_roots,
    add_gateway,
    add_workspace,
    add_realm,
    add_flow,
    add_skills,
    add_prompt_context,
    add_board,
    add_office,
    add_level,
    add_map,
    add_persona,
    add_mission_chat,
    add_status,
    add_providers,
    add_usage,
    add_doctor,
    add_health,
    add_verify,
    add_config,
    add_observe,
    add_contracts,
    add_worktree,
    add_persona_instance,
    add_query,
    add_agent,
    add_install_harness_skills,
    add_serve,
    add_work,
    add_builds,
    add_pets,
    add_characters,
)


def build_parser(parent_subparsers) -> None:
    populate_parser(parent_subparsers.add_parser("harness", help="Experimental Agent Runtime Harness"))


def populate_parser(parser) -> None:
    """Build the whole ``hermes harness`` tree onto an existing ``harness`` parser."""
    _add_stage42_global_args(parser)
    # Every parser below ``harness`` resolves its own handler when argparse enters it
    # (``lazy``): building the tree imports no handler module.
    subs = parser.add_subparsers(dest="harness_command", parser_class=LazyHandlerParser)
    parser.set_defaults(func=harness_command)
    for add_family in PARSER_FAMILIES:
        add_family(subs)


def harness_command(args) -> int:
    print("Use `hermes harness --help`.")
    return 0
