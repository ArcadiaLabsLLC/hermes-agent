"""The ``hermes harness usage`` family: typed per-provider account-limit lanes.

This file is the MAP and binds nothing: import the module that owns a name, and
patch a name in the module that LOOKS IT UP (W0-G4's rule).

Entry point: the parser wires ``commands._cmd_usage``.

The read itself (the one usage answer and its envelope over every signed-in lane, which
``runtime.provider.usage`` also answers) lives in the providers feature,
``agent_runtime/providers/usage_lanes/``; ``commands`` reaches it through the providers door's
``usage_envelope``.

- ``commands``: ``harness usage``: prints the account-usage envelope as JSON or renders each provider's limits
  for a human.

Stores written: none (reads credentials and the upstream usage fetchers). Never
imported from here: ``hermes_cli.harness_parts.entry`` (W0-G6).
"""

from __future__ import annotations

__layer__ = "models"
__all__: list[str] = []
