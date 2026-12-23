"""The fork plugins' published doors into the fork runtime — one module per fork plugin.

A fork plugin (``plugins/eternia-harness/``, ``plugins/eternia-lens/``) is a Hermes module: upstream's
boundary lint (``scripts/boundary_lint.py``) and ``hermes plugins validate`` count every import it makes
of a Hermes package that is not on the published plugin API. ``agent_runtime`` ships as a Hermes
package, so a plugin importing it directly read as a core-internal crossing. Each plugin imports the
fork runtime ONLY through its door here, and the doors are the only fork names on the published surface
(``hermes_cli/data/plugin_api_fork.json``, read beside upstream's ``plugin_api.json``). See
``docs/agent-runtime-harness/reference/fork-extraction-runbook.md`` ("The fork's plugins").

Layer: ``wiring`` — a door re-exports from any lower layer, and only the plugins import it. Each door binds
:func:`agent_runtime.vocabulary.lazy_doors.lazy_door`.

Its modules:

- ``harness``: The eternia-harness plugin's door: every runtime name the harness plugin uses, loaded lazily.
- ``harness_dashboard``: The harness dashboard's door: the three runtime names its routes use, at the dashboard's
  lower layer.
- ``lens``: The eternia-lens plugin's door: the Lens pull-door tools.
- ``gemini_api``: The gemini-api provider plugin's door: Google's OpenAI-style wire.
- ``fork_tools``: Imports the fork's own self-registering tool modules for the harness plugin, since upstream no
  longer scans ``tools/``.
"""

from __future__ import annotations

__layer__ = "wiring"
