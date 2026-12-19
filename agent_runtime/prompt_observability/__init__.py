"""The prompt-observability package: what the model was sent, what it cost, and where a reader finds it.

Owner doc: ``docs/agent-runtime-harness/07-observability.md``. This file re-exports
the names production importers take (the serve's reads, the chat turn commit, the
harness CLI); import anything else from the module that owns it, and patch a
name in the module that LOOKS IT UP.

Entry points (lanes): ``mission_chat`` (the chat turn's row), ``turn_results``
(what the finished turn adds; the slim final-frame copy), ``agent_section`` (one
agent's section, built on demand).

Modules, by layer (lowest first; a module imports only its own layer or lower):

* models — ``locations`` (where its files live under the store root).
* policy — ``spans`` (the row's thread-local sub-span timings), ``hoist`` (the S3
  read model: hoisted skill refs, evicted debug stubs), ``context_budget`` (the
  context-window budget and its bases), ``context_files`` (the profile's context
  files and their prompt contribution), ``safe_views`` (bounded, redacted views
  of the model input and usage).
* stores — ``workspace_agents`` (the workspace ``AGENTS.md`` read),
  ``context_store`` (the persisted per-lane rows, their index and retention —
  one writer), ``catalog_store`` (the content-addressed skills catalogs and the
  two verbs over both stores: a row persisted with its catalogs, a hoisted ref
  resolved),
  ``skills_resolver`` (which skills a persona reaches; the installed-catalog
  memo and ``warm_skill_catalog``, a first-turn warm step the harness hands chat-turn), ``skills_context`` (the available and used skill rows), ``installed_skills``
  (the installed catalog on its own: the lean list and one skill's row, no agent asked).
* lanes — ``mission_chat``, ``turn_results``, ``turn_resolvers`` (chat-turn's resolvers filled with this
  package's readers and writers, bound into chat-turn from above), ``agent_section`` (one agent's section, built on demand), ``revision`` (one agent's prompt
  revision token, ``runtime.prompt_observability.revision``).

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
