"""The prompt-observability package: what the model was sent, what it cost, and where a reader finds it.

Owner doc: ``docs/agent-runtime-harness/07-observability.md``. This file re-exports
the names production importers take (the serve's reads, the chat turn commit, the
harness CLI); import anything else from the module that owns it, and patch a
name in the module that LOOKS IT UP.

Entry points (lanes): ``mission_chat`` (the chat turn's row), ``turn_results``
(what the finished turn adds; the slim final-frame copy), ``agent_section`` (one
agent's section, built on demand).

Modules, by layer (lowest first; a module imports only its own layer or lower):

Models:

- ``locations``: Names where prompt observability keeps its files under the store root: live rows, skills catalogs,
  the archive and the latest-pointer index.

Policy:

- ``spans``: Times the observability build's own sub-steps, per thread, for the row's timings.
- ``hoist``: Shapes stored rows for reading: hoists skill lists to content-addressed refs and evicts large debug
  payloads to stubs.
- ``context_budget``: Works out the context-window budget a row reports, and backfills an old row's derived fields.
- ``context_files``: Reads the profile's context files (``SOUL.md`` to ``config.yaml``) and records what each
  contributes to the prompt.
- ``safe_views``: Builds bounded, redacted views of what the model was sent and what it cost.

Stores:

- ``workspace_agents``: Reads the workspace ``AGENTS.md`` for a turn, bounded, with the reason when no read happened.
- ``context_store``: Stores the per-lane observability rows: the one writer of the rows, their index and retention,
  and their reads.
- ``catalog_store``: Stores content-addressed skills catalogs, persists a row with its catalogs and resolves a
  hoisted catalog ref.
- ``skills_resolver``: Works out which skills a persona can reach, walking the skill folders behind a timed memo, and
  warms that catalog for a first turn.
- ``skills_context``: Builds the available and used skill rows a turn reports, with publishability and receipts.
- ``installed_skills``: Reads the skills installed on this runtime with no agent asked: the lean list Eternia's
  picker shows and one skill's row.

Lanes:

- ``mission_chat``: Builds a mission-chat turn's observability row, one section at a time.
- ``turn_results``: Adds a finished turn's results to its row and builds the slim copy the final chat frame carries.
- ``turn_resolvers``: Fills chat-turn's resolver seams with this package's readers and writers, bound into chat-turn
  from above.
- ``agent_section``: Builds one agent's prompt-observability section on demand when an inspection panel opens.
- ``revision``: Answers one agent's prompt revision token, which moves when what its chat sends the model changes.

Stores written: ``prompt_observability_dir`` / ``_index_path`` /
``_archive_dir`` (``context_store``), ``prompt_observability_catalogs_dir``
(``catalog_store``), all named in ``locations``. Never imported from here: ``hermes_cli.harness_parts.entry``, and no
module here imports a layer above its own (W0-G6).
"""

from __future__ import annotations

from .agent_section import materialize_prompt_skills_catalogs, prompt_observability_for_instance
from .catalog_store import persist_prompt_observability_context, skills_catalog_by_hash
from .context_budget import capture_answer
from .context_store import (
    chat_context_fill,
    load_chat_latest_context_row,
    load_latest_prompt_observability_contexts,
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
from .revision import read_prompt_revision
from .safe_views import turn_usage_from_result
from .skills_resolver import _SkillObservabilityResolver, warm_skill_catalog
from .spans import PROMPT_OBSERVABILITY_TIMINGS_KEY
from .turn_results import attach_prompt_observability_turn_results, slim_chat_final_observability
from .turn_resolvers import chat_turn_resolvers
from .workspace_agents import load_workspace_agents_context

__layer__ = "lanes"
__all__ = [
    "PROMPT_OBSERVABILITY_TIMINGS_KEY",
    "_SkillObservabilityResolver",
    "attach_prompt_observability_turn_results",
    "capture_answer",
    "chat_context_fill",
    "chat_turn_resolvers",
    "load_chat_latest_context_row",
    "load_latest_prompt_observability_contexts",
    "load_persisted_context_row",
    "load_workspace_agents_context",
    "materialize_prompt_skills_catalogs",
    "mission_chat_prompt_observability",
    "persist_prompt_observability_context",
    "prompt_observability_archive_dir",
    "prompt_observability_catalogs_dir",
    "prompt_observability_dir",
    "prompt_observability_for_instance",
    "prompt_observability_index_path",
    "read_installed_skill",
    "read_installed_skill_list",
    "read_prompt_revision",
    "skills_catalog_by_hash",
    "slim_chat_final_observability",
    "turn_usage_from_result",
    "warm_skill_catalog",
]
