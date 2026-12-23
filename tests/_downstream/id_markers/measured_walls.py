"""The measured walls of long upstream end-to-end test files, split out of fork_marks.py (the downstream
size ceiling: split to a layout, never add a row). ``fork_marks`` turns each wall into a timeout row."""

from __future__ import annotations

__layer__ = "models"

# Upstream real-gateway end-to-end files (each test boots one or more python -m gateway.run
# daemons, often twice across a restart, or runs real managed-worker / pm subprocesses) whose
# slowest test fills the fork's 30 s per-test default on this box. Upstream's runner sets no
# per-test default; these files are bounded upstream by their own waits and the runner's file cap.
# Seen 2026-11-21 (daily full run, hermes origin/main, -j 24): 57 such files killed at 30 s with
# no result ("never ended") and 64 more killed once and green on the serial retry, which then
# outran the step's 5400 s cap. Run again at -j 24 with --timeout=600 (lane w1118a-hmA), every
# one finished: none blocks; the wall is real daemon boots (~5-12 s each), turns and restarts.
# Each value is the slowest test's wall (s) in that -j 24 run; the bound is three times it
# (the runner's own file-cap rule), never under 90 s, so a test that truly blocks is still
# killed with its stacks, and each bound sits above the shared daemon helpers' own ready waits
# (40 s in test_native_http_auth.daemon, 120 s in fixtures/local_recovery_probe.daemon only
# for files measured past 40 s).
# Each row is (wall, upstream blob): the file's blob at the upstream base the wall was measured
# against -- the upstream manifest's `# base` (tests/fixtures/upstream_manifest.txt), which every
# release merge re-bases. These are upstream-owned files, so after a merge that brings a new version of
# one its wall is re-measured and its blob moved (owner 2026-11-21: "a don't forget to track upstream code";
# Harness_Brain/50 — Agent Handoffs/Merging upstream.md, step 5e).
# The first measurement (2026-11-21) was on base 3b42157858 (v0.23.1).
# The five files v1.0.7 split off measured rows (…_restart, …_rotate, …_stop_live, …_lossy, …_discard)
# were measured 2026-12-19 on base 364f658202, each file alone under --timeout=600 (its file wall).
# The 28 rows v1.0.7 changed were re-measured 2026-12-19 on base 364f658202 (lane w1219ap-hmv1), each file
# alone under --timeout=600 (-p scripts.daily_test_timings, slowest test). tests/pm/test_cold_runtime_e2e.py,
# red on the merge candidate, was re-measured once green (2026-12-19, lane w1219at-hmreds: 14.6 s alone).
# Four v1.0.7 files past the fork's 30 s default, measured 2026-12-19 on base 364f658202 (lane w1219at-hmreds,
# each alone, pure tag and fork): 40 seeded config cases loading plugins under the home-I/O guard (63 s), three
# real gateway daemon boots around two restores (32 s), two daemon boots and a paused-queue resume (31 s), four
# 6 s idle windows of a real launcher.sh (34 s); six 5 s store-lock waits in one reader-patience test (30 s,
# fork and tag alike).
# Ten more that start a real gateway once or twice, measured 2026-12-23 on base 364f658202 (lane w1222z-hmchatid),
# each file alone under --timeout=600 at a load of 14 to 25 on 52 threads, with the start-up shortcut of
# ``child_startup``: up to "ready" one start is 6.1 to 6.6 CPU seconds, 3.3 to 3.6 with the shortcut.
_MEASURED_E2E_WALLS: dict[str, tuple[int, str]] = {
    "tests/gateway/test_config_platform_blocks_property.py": (63, "a04efe6b2381"),
    "tests/hermes_cli/test_runtime_maintenance_exclusion.py": (32, "428c3e755ad9"),
    "tests/gateway/test_reset_paused_queue_notice.py": (31, "7281d903888e"),
    "tests/bots/desktop/test_bot_desktop_idle_self_stop.py": (34, "f7f2ec0e252f"),
    "tests/hermes_cli/test_store_reader_patience.py": (31, "a350b9312a98"),
    "tests/acp_adapter/test_gateway_editor_mcp.py": (46, "71806deb00d8"),
    "tests/acp_adapter/test_gateway_new_cold.py": (26, "4df587ba1e0e"),
    "tests/cron/test_scheduled_occurrence.py": (23, "c75c90904e59"),
    "tests/gateway/test_api_authority_controls.py": (11, "852438730f57"),
    "tests/gateway/test_api_authority_daemon.py": (14, "facb141529ff"),
    "tests/gateway/test_api_authority_execution.py": (15, "7c690c910bba"),
    "tests/gateway/test_api_authority_retry.py": (11, "938950737783"),
    "tests/gateway/test_api_authority_runs.py": (10, "a3dfc95a47b9"),
    "tests/gateway/test_api_crash_recovery.py": (35, "6452fa6cf099"),
    "tests/gateway/test_api_hosted_daemon.py": (23, "b473b7d1d052"),
    "tests/gateway/test_api_pending_daemon.py": (14, "0f640a29701d"),
    "tests/gateway/test_authority_automation.py": (83, "2451e8f19171"),
    "tests/gateway/test_authority_stream.py": (61, "02b73e0ec2f2"),
    "tests/gateway/test_bot_authority.py": (54, "a2dcaa8e3f1f"),
    "tests/gateway/test_bot_roster_fleet.py": (21, "eadf03fae534"),
    "tests/gateway/test_branch_after_compressed_root_delete.py": (14, "8c1bc97846c3"),
    "tests/gateway/test_child_notice_profile_admission.py": (2, "f6b6bc915099"),
    "tests/gateway/test_clarify_lock_owner.py": (37, "d3dd8dc165fb"),
    "tests/gateway/test_cli_plugin_command_in_gateway.py": (31, "8cfca5b6d2cd"),
    "tests/gateway/test_command_discovery.py": (27, "766eb6971e4b"),
    "tests/gateway/test_config_policy_daemon.py": (32, "5070e4e855c8"),
    "tests/gateway/test_failure_writer_ownership.py": (42, "6eea1102bc4d"),
    "tests/gateway/test_goal_single_pending_continuation.py": (33, "5a222c6c9f2f"),
    "tests/gateway/test_handoff_completion_parent_context.py": (26, "257e552b4e6c"),
    "tests/gateway/test_hosted_room_auth_daemon.py": (25, "e7ebeaec43e3"),
    "tests/gateway/test_journey_compress_restart_fifo.py": (34, "f68fafec96c4"),
    "tests/gateway/test_journey_restart_open_prompts.py": (27, "7f6c8e8ee6fa"),
    "tests/gateway/test_kanban_recovery.py": (48, "508509652ba0"),
    "tests/gateway/test_local_automation.py": (27, "59131a0ea907"),
    "tests/gateway/test_local_automation_gui.py": (52, "20970f8fa56e"),
    "tests/gateway/test_local_automation_restart.py": (68, "83c4af07f56a"),
    "tests/gateway/test_local_review_without_cached_agent.py": (38, "42eabe245d8a"),
    "tests/gateway/test_local_session.py": (32, "01d170cb8dfa"),
    "tests/gateway/test_local_session_recovery.py": (58, "b201e7c14a63"),
    "tests/gateway/test_local_session_voice_tts.py": (12, "b9e9fc998599"),
    "tests/gateway/test_managed_worker_background_output.py": (53, "288cbdfde4cc"),
    "tests/gateway/test_managed_worker_checkpoint_limits.py": (26, "680b6166df59"),
    "tests/gateway/test_managed_worker_construct.py": (48, "150306a95c22"),
    "tests/gateway/test_managed_worker_delegation.py": (50, "764194fedf38"),
    "tests/gateway/test_managed_worker_frozen_config.py": (26, "35148459e458"),
    "tests/gateway/test_managed_worker_images.py": (24, "c65f0f000ed3"),
    "tests/gateway/test_managed_worker_launch.py": (21, "3d14aab3423d"),
    "tests/gateway/test_managed_worker_launch_lifecycle.py": (51, "16e29e9ec2c0"),
    "tests/gateway/test_managed_worker_lineage.py": (13, "930199f35766"),
    "tests/gateway/test_managed_worker_turn_flags.py": (39, "2645263bdba6"),
    "tests/gateway/test_managed_worker_lineage_managed.py": (37, "d1a7f301eb27"),
    "tests/gateway/test_messaging_refine_without_cached_agent.py": (32, "893f6301e3ef"),
    "tests/gateway/test_multiplex_hot_serve_live.py": (36, "d1e99a50c4f0"),
    "tests/gateway/test_multiplex_hot_serve_stop_live.py": (68, "9741ee6aab9e"),
    "tests/gateway/test_native_fifo_compression_identity.py": (29, "3462504e0a63"),
    "tests/gateway/test_native_http_auth.py": (34, "89dc44e37d16"),
    "tests/gateway/test_native_ingress_media.py": (17, "dc8eace4319e"),
    "tests/gateway/test_native_pause_notice.py": (22, "6c9181d28f72"),
    "tests/gateway/test_native_profile_registry_grant.py": (22, "32f7a3e9d99a"),
    "tests/gateway/test_native_reply_crash_recovery.py": (33, "9588d716790c"),
    "tests/gateway/test_native_startup_recovery.py": (57, "e43090e57063"),
    "tests/gateway/test_native_telegram_startup_recovery.py": (42, "b5427423905a"),
    "tests/gateway/test_platform_hot_start.py": (81, "4d24e25f8e61"),  # v1.0.7: MCP connect_timeout 60 s inside
    "tests/gateway/test_plugin_keyless_inject.py": (31, "241247d4e779"),
    "tests/gateway/test_pool_claim_lifecycle.py": (40, "b763cd170a0f"),
    "tests/gateway/test_pre_command_in_gateway.py": (16, "1107174ff66f"),
    "tests/gateway/test_session_approval_commands.py": (17, "29f36b37f4ce"),
    "tests/gateway/test_session_authoring_commands.py": (16, "19f92d197663"),
    "tests/gateway/test_session_authority.py": (31, "9b070ac29ef8"),
    "tests/gateway/test_session_commands.py": (14, "fce7b709b2f7"),
    "tests/gateway/test_session_deferred_pick_restart.py": (45, "7d7c8f98a627"),
    "tests/gateway/test_session_events_overflow.py": (17, "b390b5a66b99"),
    "tests/gateway/test_session_group_peer_approvals.py": (33, "aefcc419b220"),
    "tests/gateway/test_session_group_peer_daemons.py": (49, "2a6755b75f3a"),
    "tests/gateway/test_session_group_peer_daemons_lossy.py": (59, "4cc52c42c352"),
    "tests/gateway/test_session_group_peer_setup_daemons.py": (70, "5ed5e4c3048b"),
    "tests/gateway/test_session_hosted_daemon.py": (44, "2d0ef6cc4090"),
    "tests/gateway/test_session_hosted_daemon_discard.py": (47, "9f54026e438c"),
    "tests/gateway/test_session_kanban.py": (30, "7500fc97a06f"),
    "tests/gateway/test_session_llm_oneshot.py": (13, "c1894cd66f35"),
    "tests/gateway/test_session_model_command_commits.py": (19, "9e8f6b6a20de"),
    "tests/gateway/test_session_mutation_branch.py": (26, "40e2db178956"),
    "tests/gateway/test_session_mutation_cold.py": (20, "f6b2a94f5bd6"),
    "tests/gateway/test_session_mutation_compress.py": (47, "9232deb55d1d"),
    "tests/gateway/test_session_mutation_compress_managed.py": (93, "872bb418f2e5"),
    "tests/gateway/test_session_mutation_compress_managed_rotate.py": (99, "4007e444d4b8"),
    "tests/gateway/test_session_mutation_compress_plugin_engine.py": (18, "c629e8b4a2de"),
    "tests/gateway/test_session_mutation_import_owner.py": (10, "4cd72041a057"),
    "tests/gateway/test_session_mutation_lineage_delete.py": (12, "356acbfcb999"),
    "tests/gateway/test_session_mutation_model.py": (27, "cd1123820fcb"),
    "tests/gateway/test_session_mutation_reset.py": (21, "07522cbfb677"),
    "tests/gateway/test_session_mutation_retirement.py": (36, "938cb43ad046"),
    "tests/gateway/test_session_open_hook.py": (23, "cff70817f25a"),
    "tests/gateway/test_session_policy_workspace_readiness.py": (22, "6c7f9a2471b4"),
    "tests/gateway/test_session_read_commands.py": (21, "df568a8b4f74"),
    "tests/gateway/test_session_setting_commands.py": (22, "bd999bfb0151"),
    "tests/gateway/test_session_subagent_live.py": (14, "ea22d05cc201"),
    "tests/gateway/test_session_terminal_cwd_restart.py": (34, "0c13bca56537"),
    "tests/gateway/test_session_transcript_handoff_owner.py": (8, "1e24d69c7287"),
    "tests/gateway/test_session_tui_config.py": (18, "af84cd613878"),
    "tests/gateway/test_session_tui_ops.py": (13, "34ecfd43e24a"),
    "tests/gateway/test_static_token_session_mutations.py": (17, "77d36b22126f"),
    "tests/gateway/test_surface_admission.py": (32, "b3366edf22ef"),
    "tests/gateway/test_terminal_commit_crash.py": (23, "5879b71ee802"),
    "tests/gateway/test_turn_client_prompt_cache.py": (40, "1f2b24efdfd7"),
    "tests/gateway/test_unified_gateway_native_live.py": (46, "79cabc107c23"),
    "tests/gateway/test_used_delete_restart.py": (25, "dca73a5ffdb0"),
    "tests/gateway/test_worker_compression_admission.py": (72, "c09965d9ceee"),
    "tests/gateway/test_worker_rotation_adoption.py": (38, "9febd61d9539"),
    "tests/hermes_cli/test_gateway_chat_flags_live.py": (43, "4373f597e79a"),
    "tests/hermes_cli/test_oneshot_streamed_live.py": (25, "d22d5f2daf7f"),
    "tests/hermes_cli/test_gateway_chat_title_live.py": (38, "fbe04eba0474"),
    "tests/hermes_cli/test_gateway_snapshot_restore_live.py": (36, "b7329d1a90b9"),
    "tests/hermes_cli/test_update_restore_authority.py": (38, "e9a346c1343a"),
    "tests/pm/test_cold_runtime_e2e.py": (15, "a544e1acf187"),
    "tests/pm/test_pip_check.py": (16, "cd41a39ea7a8"),
    "tests/pm/test_takeover_preparation.py": (23, "cc7b049fd1cf"),
    "tests/scripts/test_boundary_lint.py": (62, "d1894a73e6f3"),
    "tests/tui_gateway/test_hosted_room_discussion_limits.py": (8, "2c9666820f02"),
    "tests/tui_gateway/test_hosted_room_discussion_retry_budget.py": (9, "88f4032736d1"),
}


def _measured_bound(wall: int) -> int:
    """Three times the measured wall, rounded up to 30 s, floor 90 s."""
    return max(90, -(-3 * wall // 30) * 30)
