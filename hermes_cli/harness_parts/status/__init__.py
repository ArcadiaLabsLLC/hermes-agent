"""``harness status``'s read, for the status and verify commands.

This file is the MAP and binds nothing: import the module that owns a name, and patch a name in the module
that LOOKS IT UP (W0-G4's rule).

Modules:

- ``read``: builds the status frame: the runtime's runs, incidents, agents, chats, providers and dirtiness,
  composed from each feature's door.
- ``dirty``: reports what is unfinished: open runs and incidents, and each repo's ``git status`` through the
  vocabulary's git door.

Stores written: none. Never imported from here: ``hermes_cli.harness_parts.entry`` (W0-G6).
"""

from __future__ import annotations

__layer__ = "models"
__all__: list[str] = []
