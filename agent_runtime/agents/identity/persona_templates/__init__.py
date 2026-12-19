"""The persona (agent template) rows — the package map (program rule 16).

What Eternia creates agents from: every runtime persona with its readiness,
missing skills and MCP servers, and every profile template it can place.

Modules, lowest layer first (no module imports one above it — W0-G6):

Stores:

- ``rows``: the persona wire rows: one ``agents[]`` row per persona, one ``available_personas[]`` row per profile
  template, and the label sanitizers they pass through.

Lanes:

- ``listing``: works out each persona's readiness (missing skills, MCP servers) and answers the template lists the
  frame and ``runtime.persona.list`` return.

Callers import the module they need (``agent_runtime.agents.identity.persona_templates.rows``).
"""

from __future__ import annotations

__layer__ = "models"
