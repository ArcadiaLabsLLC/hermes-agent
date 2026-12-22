"""Reads the harness's settings out of config.yaml: the ``agent_runtime.*`` sections and the harness plugin's own keys.

Entry points (what calls in):

* ``load_root_runtime_config`` — every harness-wide policy reader → ``loader``
  → ``sections`` (+ ``schema``).
* ``load_agent_runtime_config`` — the profile-aware load (personas, the model
  authority) → ``loader``.
* A per-turn knob such as ``mission_chat_default_max_seconds``
  (``chat_request``, ``profile_runner``) → ``knobs`` → ``loader`` →
  ``sections``.
* ``merge_persisted_personas`` (the persona roster read, ``agents/identity/roster``)
  → ``persona_records`` (the pure merge) → ``loader``.
* ``harness doctor``'s two config sections
  (``describe_runtime_default_authority``, ``scan_misplaced_root_only_keys``) →
  ``loader``.

Modules, lowest layer first (no module imports one above it — W0-G6):

- ``runtime_config``: the typed ``agent_runtime.*`` config sections, ``RuntimeConfig`` and its section dataclasses.
- ``harness_settings``: the one reader of the harness's own config keys, under the plugin manifest, and the
  setter a whole-config save uses.
- ``schema``: the runtime config's vocabulary: ``AgentRuntimeConfig``, the bounds constants and the root-only key
  table.
- ``sections``: parses each ``agent_runtime.*`` section of config.yaml, with the value coercers they share.
- ``loader``: loads the runtime config (profile-aware or root), resolves which config owns the default model, and
  reports where each value came from.
- ``knobs``: reads the per-turn root-config knobs (chat-lane tools, workdir, ``mission_chat_*`` limits, redaction)
  and resolves their precedence.
- ``persona_records``: reads persona records declared in config, expands ``${roots.…}`` and merges them with a
  roster the caller passes in.
- ``report``: the redaction-safe effective-config summary, the config validation report and the runtime schema
  version.

A ``policy`` module takes its config from the submodule (``loader``,
``knobs``, ``persona_records``), never from the package, and a
``policy`` module that needs the persona roster takes it as an ARGUMENT from
its ``stores`` caller (``persona_assignments.summary``'s ``roster=``; the two
identity lookups that read it live in ``persona_assignments.lookups``). Lane
Q-RUNTIME 2026-09-25 retired the ``persona_records`` → ``.store`` reach this
way.
"""

from __future__ import annotations

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

_LAZY_EXPORTS: dict[str, str] = {
    "ALLOWED": "agent_runtime.runtime_config.schema",
    "AgentRuntimeConfig": "agent_runtime.runtime_config.schema",
    "CoordinatorPermissionConfig": "agent_runtime.runtime_config.runtime_config",
    "DEFAULT_DISPATCH_SESSION_POLICY": "agent_runtime.runtime_config.runtime_config",
    "McpAdmissionConfig": "agent_runtime.runtime_config.runtime_config",
    "PLUGIN_ID": "agent_runtime.runtime_config.harness_settings",
    "PersonaChatConfig": "agent_runtime.runtime_config.runtime_config",
    "ROOT_ONLY_CONFIG_KEYS": "agent_runtime.runtime_config.schema",
    "RuntimeConfig": "agent_runtime.runtime_config.runtime_config",
    "SETTINGS_PATH": "agent_runtime.runtime_config.harness_settings",
    "STICKY": "agent_runtime.runtime_config.runtime_config",
    "STRICT": "agent_runtime.runtime_config.schema",
    "TerminalEnvelopeConfig": "agent_runtime.runtime_config.runtime_config",
    "_profile_config_paths": "agent_runtime.runtime_config.loader",
    "_top_level_model_authority": "agent_runtime.runtime_config.loader",
    "chat_lane_defer_tools": "agent_runtime.runtime_config.knobs",
    "chat_lane_restore_toolsets": "agent_runtime.runtime_config.knobs",
    "effective_config_summary": "agent_runtime.runtime_config.report",
    "harness_root_config_path": "agent_runtime.runtime_config.loader",
    "harness_setting": "agent_runtime.runtime_config.harness_settings",
    "harness_settings": "agent_runtime.runtime_config.harness_settings",
    "knobs": "agent_runtime.runtime_config.knobs",
    "configuration_at": "agent_runtime.runtime_config.loader",
    "filled_from_the_install": "agent_runtime.runtime_config.loader",
    "load_agent_runtime_config": "agent_runtime.runtime_config.loader",
    "load_root_runtime_config": "agent_runtime.runtime_config.loader",
    "loader": "agent_runtime.runtime_config.loader",
    "merge_persisted_personas": "agent_runtime.runtime_config.persona_records",
    "mission_chat_clarify_token_binding": "agent_runtime.runtime_config.knobs",
    "mission_chat_compaction_threshold_tokens": "agent_runtime.runtime_config.knobs",
    "mission_chat_default_max_seconds": "agent_runtime.runtime_config.knobs",
    "mission_chat_dispatch_session_policy": "agent_runtime.runtime_config.knobs",
    "mission_chat_lean_operative_rules": "agent_runtime.runtime_config.knobs",
    "normalize_dispatch_session_policy": "agent_runtime.runtime_config.schema",
    "persona_records_from_config": "agent_runtime.runtime_config.persona_records",
    "redaction_observe_enabled": "agent_runtime.runtime_config.knobs",
    "resolve_mission_chat_dispatch_max_seconds": "agent_runtime.runtime_config.knobs",
    "resolve_mission_chat_max_seconds": "agent_runtime.runtime_config.knobs",
    "resolve_mission_chat_turn_seconds": "agent_runtime.runtime_config.knobs",
    "scan_misplaced_root_only_keys": "agent_runtime.runtime_config.loader",
    "scheduler_max_parallel": "agent_runtime.runtime_config.knobs",
    "set_harness_setting": "agent_runtime.runtime_config.harness_settings",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
