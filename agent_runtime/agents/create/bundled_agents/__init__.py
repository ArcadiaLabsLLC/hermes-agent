"""Agents that ship with Eternia: read from the build, referenced by each install.

The agents Eternia ships are read from ``agent_runtime.agents.catalog``.

Module map:

- ``update``: an update resets a local edit made under an older build, as the record is next saved or swept.
- ``realm``: how a realm carries a shipped agent: publishes only a reference, and a pull never writes a definition
  over a shipped id.
- ``sort_existing``: stages a shipped agent's profile and places its reference, for a fresh install and for a realm
  pull that meets a seat of one this install never held.

How a record that references a shipped agent loads, shows and feeds a turn its SOUL is ``agents.shipped_records``',
below the stores.
"""

from __future__ import annotations

from agent_runtime.agents.shipped_records import directory_fields, shipped_soul_for_turn

__layer__ = "stores"

__all__ = ["directory_fields", "shipped_soul_for_turn"]
