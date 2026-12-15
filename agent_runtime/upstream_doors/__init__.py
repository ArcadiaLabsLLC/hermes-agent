"""The one place fork code reaches a private name inside upstream Hermes, so a release merge shows what may break.

The door of the fork feature ``upstream-doors``: upstream code, the serve's RPC methods and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door.

W0-G6 keeps existing private reaches on a shrink-only list in tests/fixtures/import_layers_grandfathered.json.
The source updater and new operations have exact dependency contracts in scripts/god_file_update_door.py
and scripts/god_file_door_operations.py. The release-merge test resolves all three sets of names.
Each module names the ``FH-UP-*`` hook-PR rows its doors wait on; a door goes when upstream ships the public name.
Each door imports its upstream name at CALL time, so a stub on the upstream module still reaches the call.

Its modules, by upstream area:
- ``sessions``: the session store's handle and holder, and the SQL pieces of upstream's conversation store.
- ``checkpoints``: the checkpoint store's git runner and timeout, store paths, a project's ref and index, the path
  check, the file hash and the agent-write ledger.
- ``mcp_client``: the MCP client's server cache, keys, session wait and tool re-registration.
- ``tool_guards``: tool search's BM25 scorer, the terminal's guards and timeouts, file-tool paths, approval policy, the verdict and registry generation.
- ``skill_lookups``: the skills tools' lookups and sync hash.
- ``agent_loop``: the main model, compression threshold, surrogate sanitizing, streaming and the OpenAI class.
- ``subagents``: the live subagent registry and the delegation settings.
- ``gateway_state``: pid liveness, async delivery, the pending-agent sentinel, cron pools and bundled platforms.
- ``install_and_update``: startup, kept commands, checkout recovery, Git, backup, desktop and update completion.
- ``plugins``: plugin admission filters and module eviction.
- ``cli_home``: platform home, profile roots, doctor sections, the config lock and ``${VAR}`` grammar, secret-source aliases, the gateway command's
  profile argument.
- ``model_transports``: Codex cache keys and efforts, the reasoning caps cache, GGUF headers.
- ``credentials``: the Anthropic token ladder, account usage, the auth store, and credential health labels.
- ``sign_in``: the providers' OAuth sign-in flows and the auth store they write.
- ``transcription``: local Whisper's confident-segment join.
- ``tui_sessions``: the TUI gateway's session store handle, turn interrupt, history projection, event replay ring and
  notification park.
- ``hosted_rooms``: Group Chat's room file transaction, row and authority checks, room argument checks and the
  Discussion policy's private planner pieces.
- ``pet_art``: blank frames, the pet atlas's cell fit, residue rule and strip frame geometry, and the pet prompt's spacing math and chroma key.

Fork modules upstream lines call into (the other direction: upstream reaches them only through this door):
- ``steering``: typed payloads in upstream's steer buffer, so a timeline notification keeps its identity in a drain.
- ``module_publish``: the memory plugin CLI loader's module publish and rollback (``plugins/memory/__init__.py``).
- ``docs/upstream_sync_workflow.md``: how a release merge is checked against these doors.

Layer ``models``, the lowest, so every layer may use a door without an upward import (W0-G6). The surface is exported
lazily (PEP 562): fork modules in every layer import this door at their top, and most need one area.
"""

import importlib

__layer__ = "models"

# name -> module owning it: the single source of truth for __all__ and __getattr__.
_LAZY_EXPORTS: dict[str, str] = {
    "PendingSteer": "agent_runtime.upstream_doors.steering",
    "RUNTIME_NOTE_ENVELOPE": "agent_runtime.upstream_doors.steering",
    "TuiReplayRing": "agent_runtime.upstream_doors.tui_sessions",
    "account_identity_id": "agent_runtime.upstream_doors.credentials",
    "session_record_row": "agent_runtime.upstream_doors.sessions",
    "transcript_rows": "agent_runtime.upstream_doors.sessions",
    "conversation_messages": "agent_runtime.upstream_doors.sessions",
    "agent_session_store": "agent_runtime.upstream_doors.sessions",
    "anthropic_account_usage": "agent_runtime.upstream_doors.credentials",
    "anthropic_env": "agent_runtime.upstream_doors.credentials",
    "anthropic_oauth_file": "agent_runtime.upstream_doors.credentials",
    "anthropic_pool_account_token": "agent_runtime.upstream_doors.credentials",
    "anthropic_prefer_refreshable_token": "agent_runtime.upstream_doors.credentials",
    "anthropic_resolve_claude_code_token": "agent_runtime.upstream_doors.credentials",
    "anthropic_token_unless_benched": "agent_runtime.upstream_doors.credentials",
    "approval_verdict_reasoning": "agent_runtime.upstream_doors.tool_guards",
    "atlas_erase_long_axis_lines": "agent_runtime.upstream_doors.pet_art",
    "atlas_frame_x_ranges": "agent_runtime.upstream_doors.pet_art",
    "atlas_sever_expected_gutters": "agent_runtime.upstream_doors.pet_art",
    "auth_file_path": "agent_runtime.upstream_doors.sign_in",
    "auth_persist_provider_state": "agent_runtime.upstream_doors.sign_in",
    "auth_store_lock": "agent_runtime.upstream_doors.sign_in",
    "auth_store_paths": "agent_runtime.upstream_doors.sign_in",
    "checkout_revision_fingerprint": "agent_runtime.upstream_doors.install_and_update",
    "checkpoint_base": "agent_runtime.upstream_doors.checkpoints",
    "checkpoint_file_sha256": "agent_runtime.upstream_doors.checkpoints",
    "checkpoint_git": "agent_runtime.upstream_doors.checkpoints",
    "checkpoint_git_timeout": "agent_runtime.upstream_doors.checkpoints",
    "checkpoint_ledger": "agent_runtime.upstream_doors.checkpoints",
    "checkpoint_path_error": "agent_runtime.upstream_doors.checkpoints",
    "checkpoint_project_index": "agent_runtime.upstream_doors.checkpoints",
    "checkpoint_project_ref": "agent_runtime.upstream_doors.checkpoints",
    "checkpoint_save_ledger": "agent_runtime.upstream_doors.checkpoints",
    "checkpoint_store": "agent_runtime.upstream_doors.checkpoints",
    "classify_exhausted_status": "agent_runtime.upstream_doors.credentials",
    "clear_transparent_rgb": "agent_runtime.upstream_doors.pet_art",
    "codex_access_token_is_expiring": "agent_runtime.upstream_doors.credentials",
    "codex_account_claims": "agent_runtime.upstream_doors.credentials",
    "codex_account_usage": "agent_runtime.upstream_doors.credentials",
    "codex_bounded_prompt_cache_key": "agent_runtime.upstream_doors.model_transports",
    "codex_browser_login": "agent_runtime.upstream_doors.sign_in",
    "codex_cache_scope_from_session_id": "agent_runtime.upstream_doors.model_transports",
    "codex_content_cache_key": "agent_runtime.upstream_doors.model_transports",
    "codex_device_code_login": "agent_runtime.upstream_doors.sign_in",
    "codex_profile_declared_efforts": "agent_runtime.upstream_doors.model_transports",
    "codex_ranked_models": "agent_runtime.upstream_doors.model_transports",
    "codex_save_tokens": "agent_runtime.upstream_doors.sign_in",
    "compression_threshold_for_model": "agent_runtime.upstream_doors.agent_loop",
    "config_credential_env_refs": "agent_runtime.upstream_doors.cli_home",
    "config_env_ref_pattern": "agent_runtime.upstream_doors.cli_home",
    "config_env_ref_var_name": "agent_runtime.upstream_doors.cli_home",
    "config_last_expanded": "agent_runtime.upstream_doors.cli_home",
    "configured_model_label": "agent_runtime.upstream_doors.credentials",
    "cron_pools_present": "agent_runtime.upstream_doors.gateway_state",
    "default_hermes_home": "agent_runtime.upstream_doors.cli_home",
    "delegation_knobs": "agent_runtime.upstream_doors.subagents",
    "delegation_managed_keys": "agent_runtime.upstream_doors.subagents",
    "disabled_plugins": "agent_runtime.upstream_doors.plugins",
    "discussion_bounded_int": "agent_runtime.upstream_doors.hosted_rooms",
    "discussion_bounded_task_delta": "agent_runtime.upstream_doors.hosted_rooms",
    "discussion_build_prompt": "agent_runtime.upstream_doors.hosted_rooms",
    "discussion_identifier": "agent_runtime.upstream_doors.hosted_rooms",
    "discussion_make_task_plan": "agent_runtime.upstream_doors.hosted_rooms",
    "discussion_terminal_event_kinds": "agent_runtime.upstream_doors.hosted_rooms",
    "discussion_thread_messages": "agent_runtime.upstream_doors.hosted_rooms",
    "discussion_turn_id_match": "agent_runtime.upstream_doors.hosted_rooms",
    "dispatch_streams": "agent_runtime.upstream_doors.agent_loop",
    "display_source": "agent_runtime.upstream_doors.credentials",
    "doctor_section": "agent_runtime.upstream_doors.cli_home",
    "effective_approval_mode": "agent_runtime.upstream_doors.tool_guards",
    "effective_provider_label": "agent_runtime.upstream_doors.credentials",
    "enabled_plugins": "agent_runtime.upstream_doors.plugins",
    "ensure_terminal_env_bridged": "agent_runtime.upstream_doors.tool_guards",
    "evict_plugin_modules": "agent_runtime.upstream_doors.plugins",
    "exhausted_until": "agent_runtime.upstream_doors.credentials",
    "file_tool_path_for_task": "agent_runtime.upstream_doors.tool_guards",
    "first_env_value": "agent_runtime.upstream_doors.credentials",
    "fit_to_cell": "agent_runtime.upstream_doors.pet_art",
    "format_exhausted_status": "agent_runtime.upstream_doors.credentials",
    "frame_is_blank": "agent_runtime.upstream_doors.pet_art",
    "gateway_agent_pending_sentinel": "agent_runtime.upstream_doors.gateway_state",
    "gateway_profile_arg": "agent_runtime.upstream_doors.cli_home",
    "gguf_file_header": "agent_runtime.upstream_doors.model_transports",
    "has_configured_provider": "agent_runtime.upstream_doors.install_and_update",
    "hosted_room_actor_id": "agent_runtime.upstream_doors.hosted_rooms",
    "hosted_room_id": "agent_runtime.upstream_doors.hosted_rooms",
    "hosted_room_positive_int": "agent_runtime.upstream_doors.hosted_rooms",
    "hosted_room_read": "agent_runtime.upstream_doors.hosted_rooms",
    "hosted_room_require_authority": "agent_runtime.upstream_doors.hosted_rooms",
    "hosted_room_row_with_bytes": "agent_runtime.upstream_doors.hosted_rooms",
    "hosted_room_table_exists": "agent_runtime.upstream_doors.hosted_rooms",
    "hosted_room_with_bytes": "agent_runtime.upstream_doors.hosted_rooms",
    "hosted_room_write": "agent_runtime.upstream_doors.hosted_rooms",
    "insert_pending_steer_rows": "agent_runtime.upstream_doors.steering",
    "is_serve_unit": "agent_runtime.upstream_doors.install_and_update",
    "is_session_store": "agent_runtime.upstream_doors.sessions",
    "iter_named_profile_dirs": "agent_runtime.upstream_doors.cli_home",
    "join_pending_steer": "agent_runtime.upstream_doors.steering",
    "join_steer_texts": "agent_runtime.upstream_doors.steering",
    "kept_launcher_interpreter": "agent_runtime.upstream_doors.install_and_update",
    "launcher_bootstrap_script": "agent_runtime.upstream_doors.install_and_update",
    "load_auth_store": "agent_runtime.upstream_doors.credentials",
    "load_openai_cls": "agent_runtime.upstream_doors.agent_loop",
    "looks_like_help_or_version_command": "agent_runtime.upstream_doors.tool_guards",
    "main_model_and_provider": "agent_runtime.upstream_doors.agent_loop",
    "mcp_key_name": "agent_runtime.upstream_doors.mcp_client",
    "mcp_register_server_tools": "agent_runtime.upstream_doors.mcp_client",
    "mcp_resolve_server_key": "agent_runtime.upstream_doors.mcp_client",
    "mcp_sdk_available_flag": "agent_runtime.upstream_doors.mcp_client",
    "mcp_server_map": "agent_runtime.upstream_doors.mcp_client",
    "mcp_wait_for_session": "agent_runtime.upstream_doors.mcp_client",
    "minimax_oauth_login": "agent_runtime.upstream_doors.sign_in",
    "non_continuation_child_filter": "agent_runtime.upstream_doors.sessions",
    "normalize_provider": "agent_runtime.upstream_doors.credentials",
    "nous_device_code_login": "agent_runtime.upstream_doors.sign_in",
    "nous_sync_pool_from_auth_store": "agent_runtime.upstream_doors.sign_in",
    "openrouter_account_usage": "agent_runtime.upstream_doors.credentials",
    "pending_steer_rows": "agent_runtime.upstream_doors.steering",
    "pid_exists": "agent_runtime.upstream_doors.gateway_state",
    "platform_default_hermes_home": "agent_runtime.upstream_doors.cli_home",
    "plugin_config_write_lock": "agent_runtime.upstream_doors.cli_home",
    "pool_codex_credential": "agent_runtime.upstream_doors.credentials",
    "pool_source_is_manual": "agent_runtime.upstream_doors.credentials",
    "profiles_root": "agent_runtime.upstream_doors.cli_home",
    "prompt_assumed_strip_width": "agent_runtime.upstream_doors.pet_art",
    "prompt_background": "agent_runtime.upstream_doors.pet_art",
    "prompt_spacing_spec": "agent_runtime.upstream_doors.pet_art",
    "provider_base_url": "agent_runtime.upstream_doors.credentials",
    "publish_module": "agent_runtime.upstream_doors.module_publish",
    "read_codex_tokens": "agent_runtime.upstream_doors.credentials",
    "reasoning_caps_disk_load": "agent_runtime.upstream_doors.model_transports",
    "reasoning_caps_disk_save": "agent_runtime.upstream_doors.model_transports",
    "reasoning_caps_disk_ttl": "agent_runtime.upstream_doors.model_transports",
    "sanitize_surrogates": "agent_runtime.upstream_doors.agent_loop",
    "scan_bundled_platform_names": "agent_runtime.upstream_doors.gateway_state",
    "secret_profile_alias_target": "agent_runtime.upstream_doors.cli_home",
    "secret_profile_name": "agent_runtime.upstream_doors.cli_home",
    "session_active_transcript_counts": "agent_runtime.upstream_doors.sessions",
    "session_async_delivery_unset": "agent_runtime.upstream_doors.gateway_state",
    "session_async_delivery_var": "agent_runtime.upstream_doors.gateway_state",
    "session_chain_search_where": "agent_runtime.upstream_doors.sessions",
    "session_check_transcript_write_guards": "agent_runtime.upstream_doors.sessions",
    "session_clone_message_rows": "agent_runtime.upstream_doors.sessions",
    "session_db_active_clause": "agent_runtime.upstream_doors.sessions",
    "session_db_display_messages": "agent_runtime.upstream_doors.sessions",
    "session_db_execute_write": "agent_runtime.upstream_doors.sessions",
    "session_db_list_row": "agent_runtime.upstream_doors.sessions",
    "session_db_read_all": "agent_runtime.upstream_doors.sessions",
    "session_db_resume_lineage_ids": "agent_runtime.upstream_doors.sessions",
    "session_dedupe_display_generations": "agent_runtime.upstream_doors.sessions",
    "session_fetch_conversation_rows": "agent_runtime.upstream_doors.sessions",
    "session_list_columns_sql": "agent_runtime.upstream_doors.sessions",
    "session_rows_to_conversation": "agent_runtime.upstream_doors.sessions",
    "session_store": "agent_runtime.upstream_doors.sessions",
    "session_store_holder": "agent_runtime.upstream_doors.sessions",
    "session_store_path": "agent_runtime.upstream_doors.sessions",
    "session_turn_lease_key": "agent_runtime.upstream_doors.sessions",
    "skill_manage_target": "agent_runtime.upstream_doors.skill_lookups",
    "skills_sync_primitives": "agent_runtime.upstream_doors.skill_lookups",
    "skills_tool_inspection_doors": "agent_runtime.upstream_doors.skill_lookups",
    "skills_walker": "agent_runtime.upstream_doors.skill_lookups",
    "status_api_keys": "agent_runtime.upstream_doors.credentials",
    "strip_quotes": "agent_runtime.upstream_doors.tool_guards",
    "subagent_compute_supervisor": "agent_runtime.upstream_doors.subagents",
    "subagent_registry": "agent_runtime.upstream_doors.subagents",
    "subagent_session_authority": "agent_runtime.upstream_doors.subagents",
    "subagent_transport_matches": "agent_runtime.upstream_doors.subagents",
    "subagent_uses_compute": "agent_runtime.upstream_doors.subagents",
    "subagent_visible_records": "agent_runtime.upstream_doors.subagents",
    "terminal_foreground_timeouts": "agent_runtime.upstream_doors.tool_guards",
    "terminate_host_pid": "agent_runtime.upstream_doors.tool_guards",
    "tool_registry_generation": "agent_runtime.upstream_doors.tool_guards",
    "tool_search_bm25_score": "agent_runtime.upstream_doors.tool_guards",
    "tool_search_corpus_stats": "agent_runtime.upstream_doors.tool_guards",
    "tui_claim_parked_notifications": "agent_runtime.upstream_doors.tui_sessions",
    "tui_history_to_messages": "agent_runtime.upstream_doors.tui_sessions",
    "tui_interrupt_session_turn": "agent_runtime.upstream_doors.tui_sessions",
    "tui_replay_ring": "agent_runtime.upstream_doors.tui_sessions",
    "tui_session_db": "agent_runtime.upstream_doors.tui_sessions",
    "tui_unhold_parked_notifications": "agent_runtime.upstream_doors.tui_sessions",
    "unpublish_module": "agent_runtime.upstream_doors.module_publish",
    "update_backup_outcome": "agent_runtime.upstream_doors.install_and_update",
    "update_base_git_cmd": "agent_runtime.upstream_doors.install_and_update",
    "update_begin_receipt_and_plan": "agent_runtime.upstream_doors.install_and_update",
    "update_checkout_move": "agent_runtime.upstream_doors.install_and_update",
    "update_complete_source": "agent_runtime.upstream_doors.install_and_update",
    "update_desktop_present": "agent_runtime.upstream_doors.install_and_update",
    "update_git_operation_in_progress": "agent_runtime.upstream_doors.install_and_update",
    "update_git_run": "agent_runtime.upstream_doors.install_and_update",
    "update_interrupted_pull_marker": "agent_runtime.upstream_doors.install_and_update",
    "update_is_object_id": "agent_runtime.upstream_doors.install_and_update",
    "update_map_ssl_cert_file": "agent_runtime.upstream_doors.install_and_update",
    "update_pause_gateways": "agent_runtime.upstream_doors.install_and_update",
    "update_pre_move_backup": "agent_runtime.upstream_doors.install_and_update",
    "update_project_root": "agent_runtime.upstream_doors.install_and_update",
    "update_refuse_before_commit_point": "agent_runtime.upstream_doors.install_and_update",
    "update_resolve_options": "agent_runtime.upstream_doors.install_and_update",
    "update_resume_paused_gateways": "agent_runtime.upstream_doors.install_and_update",
    "update_snapshot_stage": "agent_runtime.upstream_doors.install_and_update",
    "update_source_completion_request": "agent_runtime.upstream_doors.install_and_update",
    "valid_approval_modes": "agent_runtime.upstream_doors.tool_guards",
    "whisper_confident_text": "agent_runtime.upstream_doors.transcription",
    "xai_device_code_login": "agent_runtime.upstream_doors.sign_in",
}

__all__ = sorted(_LAZY_EXPORTS)


def __getattr__(name: str):
    """Resolve a public name from its module on every read (PEP 562).

    Not cached here, so a test that replaces a name on its own module is what every caller of the door gets."""
    module_name = _LAZY_EXPORTS.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    return getattr(importlib.import_module(module_name), name)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
