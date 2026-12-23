"""The prompt-observability package: what the model was sent, what it cost, and where a reader finds it.

Owner doc: ``docs/agent-runtime-harness/07-observability.md``. This file re-exports
the names production importers take (the serve's reads, the harness CLI); import anything else from the module that owns it, and patch a
name in the module that LOOKS IT UP.

Entry points (lanes): ``mission_chat`` (one chat's row), ``agent_section`` (one
agent's section, built on demand).

Modules, by layer (lowest first; a module imports only its own layer or lower):

Models:

- ``locations``: Names where prompt observability keeps its files under the store root: live rows, skills catalogs,
  the archive and the latest-pointer index.

Policy:

- ``spans``: Times the observability build's own sub-steps, per thread, for the row's timings.
- ``hoist``: Shapes stored rows for reading: hoists skill lists to content-addressed refs and evicts large debug
  payloads to stubs.
- ``context_budget``: Works out the context-window budget a row reports.
- ``context_files``: Reads the profile's context files (``SOUL.md`` to ``config.yaml``) and records what each
  contributes to the prompt.
- ``safe_views``: Builds bounded, redacted views of what the model was sent and what it cost.

Stores:

- ``workspace_agents``: Reads the workspace ``AGENTS.md`` for a turn, bounded, with the reason when no read happened.
- ``agent_files``: Finds the files an agent's turns load, for a prompt's file list and for opening and saving one.
- ``context_store``: Reads the per-lane observability rows the old chat engine stored; nothing writes one any more.
- ``catalog_store``: Stores content-addressed skills catalogs and resolves a hoisted catalog ref.
- ``skills_resolver``: Works out which skills a persona can reach, walking the skill folders behind a timed memo.
- ``skills_context``: Builds the available and used skill rows a turn reports, with publishability and receipts.
- ``installed_skills``: Reads the skills installed on this runtime with no agent asked: the lean list Eternia's
  picker shows and one skill's row.

Lanes:

- ``mission_chat``: Builds a mission-chat turn's observability row, one section at a time.
- ``turn_resolvers``: Fills chat-turn's resolver seam with this package's context-file loader, bound from above.
- ``agent_section``: Builds one agent's prompt-observability section on demand when an inspection panel opens.

Stores written: ``prompt_observability_dir`` / ``_index_path`` /
``_archive_dir`` (``context_store``), ``prompt_observability_catalogs_dir``
(``catalog_store``), all named in ``locations``. Never imported from here: ``hermes_cli.harness_parts.entry``, and no
module here imports a layer above its own (W0-G6).
"""

from __future__ import annotations

from .agent_files import live_context_frames
from .agent_section import (
    materialize_prompt_skills_catalogs, own_chats_skills_catalog, prompt_observability_for_instance)
from .catalog_store import skills_catalog_by_hash
from .context_budget import capture_answer
from .context_store import (
    load_chat_latest_context_row,
    load_persisted_context_row,
)
from .installed_skills import read_installed_skill, read_installed_skill_list
from .locations import (
    prompt_observability_archive_dir,
    prompt_observability_catalogs_dir,
    prompt_observability_dir,
    prompt_observability_index_path,
)
from .mission_chat import mission_chat_prompt_observability
from .skills_resolver import _SkillObservabilityResolver
from .spans import PROMPT_OBSERVABILITY_TIMINGS_KEY
from .turn_resolvers import chat_turn_resolvers
from .workspace_agents import load_workspace_agents_context

__layer__ = "lanes"
__all__ = [
    "PROMPT_OBSERVABILITY_TIMINGS_KEY",
    "_SkillObservabilityResolver",
    "capture_answer",
    "chat_turn_resolvers",
    "live_context_frames",
    "load_chat_latest_context_row",
    "load_persisted_context_row",
    "load_workspace_agents_context",
    "materialize_prompt_skills_catalogs",
    "mission_chat_prompt_observability",
    "own_chats_skills_catalog",
    "prompt_observability_archive_dir",
    "prompt_observability_catalogs_dir",
    "prompt_observability_dir",
    "prompt_observability_for_instance",
    "prompt_observability_index_path",
    "read_installed_skill",
    "read_installed_skill_list",
    "skills_catalog_by_hash",
]
