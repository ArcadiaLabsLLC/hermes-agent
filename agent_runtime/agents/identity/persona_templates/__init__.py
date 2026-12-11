"""The persona (agent template) rows — the package map (program rule 16).

What Eternia creates agents from: every runtime persona with its readiness,
missing skills and MCP servers, and every profile template it can place.

Modules, lowest layer first (no module imports one above it — W0-G6):

==========  ======  ============================================================
module      layer   owns
==========  ======  ============================================================
rows        stores  the ``agents[]`` / ``available_personas[]`` wire rows, the
                    profile-template memo, the profile-persona discovery tick,
                    the label sanitizers
listing     lanes   the readiness walk (the demand rule) and the lists the frame
                    and ``runtime.persona.list`` both answer with
==========  ======  ============================================================

Callers import the module they need (``agent_runtime.agents.identity.persona_templates.rows``).
"""

from __future__ import annotations

__layer__ = "models"
