"""The ``hermes harness usage`` family: typed per-provider account-limit lanes.

This file is the MAP and binds nothing: import the module that owns a name, and
patch a name in the module that LOOKS IT UP (W0-G4's rule).

Entry point: the parser wires ``commands._cmd_usage``.

The read itself (which providers have a lane, detection, the concurrent fetch, the
snapshot and envelope shapes) lives in the providers feature,
``agent_runtime/providers/usage_lanes/``; ``commands`` (``build_account_usage``, the
human render, ``_cmd_usage``) reaches it through the providers door.

Stores written: none (reads credentials and the upstream usage fetchers). Never
imported from here: ``hermes_cli.harness`` (W0-G6).
"""

from __future__ import annotations

__layer__ = "models"
__all__: list[str] = []
