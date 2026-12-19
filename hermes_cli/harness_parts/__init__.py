"""The door of the fork feature ``harness-cli``: the ``hermes harness`` commands and the serve process's boot.

This file is the MAP and binds nothing: import the module that owns a name, and patch a name in the module that
LOOKS IT UP (W0-G4's rule). Each command module reads its words and calls one runtime feature's door; the logic
lives behind that door, never here.

Parts: ``parser/`` (the argparse tree, one family per module, handlers bound lazily), ``persona/`` (the persona
and mission-chat verbs), ``serve/`` (the serve process: boot, the socket loop and its lanes), ``gateway_commands/``
(pairing, introduce, join and the peer and device lists), ``status/`` (harness status's read), ``update/`` and
``usage/``; flat modules are one verb family each (``*_commands``, ``board``, ``office``, ``level``, ``map``), plus
``operation_result`` (the one printer), ``errors`` (the refusals: codes, exit codes, hints, the error envelope),
``request_json``, ``verb_runner``, ``start_time_setup`` and ``mission_chat_door_binding``.

Entry: ``hermes_cli.harness`` builds the tree and wraps every handler. Never imported from here:
``hermes_cli.harness`` (W0-G6).
"""

from __future__ import annotations

__layer__ = "models"
__all__: list[str] = []
