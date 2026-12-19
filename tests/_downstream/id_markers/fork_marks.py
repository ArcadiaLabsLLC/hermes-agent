"""Rows that hold on EVERY host because of FORK behaviour -- retired by a fork change or a fork PR.

Fixture opt-ins (the credentials file, the real Windows pause, config reads through
load_config, the scoped monkeypatch undo, the claude home), the rule-4 strict xfails
that name the fork symbol and its ``*_downstream.py`` sibling, and the timeouts the
fork's ``--timeout=30`` cannot hold. A row whose premise happens to be win32 but whose
cause is the fork (``_FORK_SYSTEM_PATH``) is here, under ``if _WIN:``.

One ``ROWS`` table, already host-filtered; ``hooks._merge`` concatenates the four.
The map is ``tests/_downstream/id_markers/__init__.py``.
"""

from __future__ import annotations

import sysconfig

import pytest

from tests._downstream.id_markers.reasons import (
    _CHILDREN_DIE_WITH_THE_TEST,
    _CLAUDE_HOME_TMP,
    _COLD_PLUGIN_DISCOVERY,
    _PLATFORM_HOME_TMP,
    _CREDENTIALS_FILE,
    _CRON_DRAIN_PINNED,
    _FORK_FILES_TRAVEL,
    _FORK_LIVE_GUARD_ENSURE,
    _FORK_LIVE_GUARD_REAL_BACKEND,
    _FORK_LIVE_SYSTEM_GUARD,
    _FORK_MANAGED_PYTHON,
    _fork_replaces,
    _FORK_SPAWN_DETACHED,
    _FORK_SYSTEM_PATH,
    _GATE,
    _HOST_DISK_HAS_ROOM,
    _STORE_PNPM_ON_PATH,
    __layer__,
    _LIVE_GUARD_BYPASS,
    _LOOKALIKE,
    _NO_LIVE_GATEWAY,
    _NO_REAL_ORPHAN_REAP,
    _REAL_PAUSE,
    _REAL_PROCESS_TABLE,
    _STATE_DB_THROUGH_SCOPE,
    _STRIP_REAL_HOME_PATH,
    _UPSTREAM_WIRE_UNBRIEFED,
    _WIN,
)

__layer__ = "models"

ROWS: dict[str, tuple[pytest.MarkDecorator, ...]] = {
    # Upstream's wire snapshots (v0.21.6) pin the registry's tool descriptions; the
    # fork's llm_request brief rewrites them. The fixture turns the brief off for these.
    # v0.21.6's #82010 test expects platform_toolsets.cli: [] to resolve to no toolsets; the
    # fork's plugins register default-on plugin toolsets (catalog, desktop_ui, lens, project)
    # and upstream's _enabled_plugin_toolsets keeps default-on plugin toolsets on an explicit
    # empty list (queue row, release merge v0.21.6). "skills" left this list 2026-10-30
    # (RT-LOCAL-RECOVERY-FROZEN-SAFE-TOOLS: a built-in toolset a plugin also names stays built-in).
    "tests/tui_gateway/test_gui_surface_toolsets.py::TestExplicitEmptySelection::"
    "test_explicit_empty_list_yields_no_toolsets": (
        _fork_replaces(
            "plugins' default-on plugin toolsets (catalog, desktop_ui, lens, project)",
            "tests/agent_runtime/chat_tools/test_chat_lane_toolsets.py",
        ),
    ),
    # The local recovery probe asserts a frozen-safe recovered turn carries NO tools; the
    # eternia-lens plugin's ``lens`` toolset is a default-on plugin toolset, and its tools
    # defer, so the request carries the tool_search/tool_describe/tool_call bridge
    # (RT-LOCAL-RECOVERY-FROZEN-SAFE-TOOLS, owner 2026-10-29: id-mark it for whatever
    # plugin toolset stays on by default; ``skills`` and ``schedule`` no longer do).
    "tests/gateway/test_local_session_recovery.py::"
    "test_real_daemon_recovers_only_authorized_never_started_local_work": (
        _fork_replaces(
            "plugins/eternia-lens toolset 'lens' (a default-on plugin toolset whose deferred tools add the bridge)",
            "tests/hermes_cli/test_plugin_toolset_defaults_downstream.py",
        ),
    ),
    **{
        f"tests/agent/transports/test_provider_wire_snapshot.py::{name}": (_UPSTREAM_WIRE_UNBRIEFED,)
        for name in ("test_provider_wire_matches_snapshot", "test_base_url_only_wire_matches_snapshot")
    },
    # Upstream v0.23.1 (e240d617e8): the control half rewrites clarify's schema and reads it back
    # off the wire, which the brief would collapse first.
    "tests/agent/test_session_prompt_refresh.py::test_refresh_keeps_the_sessions_tools_pin": (
        _UPSTREAM_WIRE_UNBRIEFED,
    ),
    # Upstream's journey pins PRESSURE_1 as the summarised middle; the fork's larger system prompt
    # fires the compaction one pressure turn earlier, so the middle is ACK_PRESSURE_0 and PRESSURE_1
    # stays in the protected tail (merge-caused since v0.23.1 c042b98019; green on upstream parent
    # 3b42157858). The sibling derives the middle from the transcript (red-fix pass 2026-11-21).
    "tests/gateway/test_journey_compress_restart_fifo.py::"
    "test_followers_survive_compression_and_restart_in_order_exactly_once": (
        _fork_replaces(
            "system prompt (larger than upstream's, so the compaction fires a pressure turn earlier)",
            "tests/gateway/test_journey_compress_restart_fifo_downstream.py",
        ),
    ),
    # v0.23.1's gateway delegation-mode tests read delegate_task's registry text (END YOUR TURN /
    # "results return in this tool call") off the provider request the brief collapsed.
    "tests/gateway/test_gateway_delegation_mode.py": (_UPSTREAM_WIRE_UNBRIEFED,),
    # v0.23.1's model-variant wire snapshots pin the same registry text.
    "tests/agent/transports/test_provider_wire_snapshot_variants.py::test_model_variant_wire_matches_snapshot": (
        _UPSTREAM_WIRE_UNBRIEFED,
    ),
    # The fork's standalone tool_describe rides every non-empty tool list, so the web
    # toolset serves three names once a web key lights it.
    "tests/tools/test_web_tools_config.py::TestCheckWebApiKey::"
    "test_xai_only_env_end_to_end_toolset_gate": (
        _fork_replaces(
            "model_tools.get_tool_definitions via agent_runtime.chat_tools.tool_defs_observability.with_tool_describe",
            "tests/agent_runtime/chat_tools/test_tool_search_downstream.py",
        ),
    ),
    # A UNC path to an unresolvable host: Path.resolve() waits out the host's SMB name
    # lookup (70.6 s measured 2026-09-29); the fork's --timeout=30 cannot hold it.
    "tests/agent/test_nt_namespace_guard.py::TestNtNamespaceGuard::"
    "test_predicate_and_both_chokepoint_classifiers": (pytest.mark.timeout(240),),
    # v1.0.7 approval corpora that run upstream's command detection thousands of times: the quoted-word
    # corpus (2,333 commands, twice) took 35.8 s and the guard-invariant trace (the whole state product,
    # computed by whichever test of the file runs first) 67.0 s, alone, 2026-12-19. Profiled: upstream's
    # detection variants and HERMES_HOME fold are the cost; the fork's read_only_code hook is ~3%.
    "tests/approval/test_approval_quoted_words.py::"
    "test_corpus_head_equals_base_except_quoted_command_and_option_words": (pytest.mark.timeout(120),),
    "tests/approval/test_guard_invariants.py": (pytest.mark.timeout(210),),
    # MCF-66: these classes exercise the real ~/.claude/.credentials.json
    # reader/writer; each redirects Path.home() at its tmp_path (enforced by
    # tests/test_claude_code_credentials_file_gate.py, which reads this table).
    **{
        f"tests/agent/test_anthropic_adapter.py::{cls}": (_CREDENTIALS_FILE,)
        for cls in (
            "TestReadClaudeCodeCredentials",
            "TestResolveAnthropicToken",
            "TestRefreshOauthToken",
            "TestWriteClaudeCodeCredentials",
            "TestResolveWithRefresh",
            "TestRunOauthSetupToken",
        )
    },
    # A test ABOUT _pause_windows_gateways_for_update opts out of the fork conftest
    # default that returns None; its transports are mocked and the gateway fence
    # still stands behind it (upstream renamed the seven it replaced, 2026-09-25).
    "tests/hermes_cli/test_update_concurrent_quarantine.py::"
    "test_pause_stops_launcher_after_worker_drain": (_REAL_PAUSE,),
    # API work shares the 30 s cron drain floor, so upstream's settle-window test waits it out:
    # 30.6 s green at upstream bytes, 2026-11-10. The fixture pins the floor the file once pinned.
    "tests/gateway/test_api_server_active_work_drain.py::TestShutdownSettleWindow::"
    "test_settle_window_waits_for_interrupted_api_work": (_CRON_DRAIN_PINNED,),
    # The fork runner's 30s default is below the child PowerShell's own 30s
    # budget; this upstream test needs the headroom.
    "tests/scripts/desktop_update/test_desktop_update_windows_retry_policy.py::"
    "test_retry_policy_distinguishes_self_lock_deferral": (pytest.mark.timeout(45),),
    # Upstream's stub never marks an unloaded model unloaded, so production's unload
    # confirmation waits out its 15 s deadline once per model: two models, ~30.2 s
    # measured 2026-09-27. Lane FOOTPRINT-DROP moved the fork's stub fix out of the file.
    "tests/hermes_cli/test_local_runtime.py::test_idle_sweep_unloads_idle_models": (
        pytest.mark.timeout(90),
    ),
    # Two fetches of https://127.0.0.1:9, each of which uv retries three times
    # (~15 s apiece): 36.97 s green on pure tag v0.21.6 818c13be1d, 2026-10-10.
    "tests/pm/test_plugin_survival_contract.py::"
    "test_update_sync_retries_a_fetch_failure_once_before_disabling": (pytest.mark.timeout(90),),
    # The carried PR #125263 test waits its 30 s scaled bound out by design (the pool
    # attempt hangs and is killed at 30 s), then a ~15 s retry: 31 s Timeout alone at
    # load 16, 2026-10-17. 180 s sits above the test's own subprocess bound (170 s), so
    # a real hang fails that assertion instead of killing the file's process.
    "tests/scripts/test_run_tests_parallel.py::"
    "test_isolation_retry_keeps_the_scaled_timeout_and_counts_skips": (pytest.mark.timeout(180),),
    # Two v0.22.4 tests that run a real gateway turn in a child process under its own bound (130 s,
    # 180 s): 43-46 s and 37 s green alone on the merge, 2026-10-22, so the runner's 30 s default
    # killed them (green on the pure tag, whose runner has no default). Each sits above its child bound.
    "tests/gateway/test_session_policy.py::test_launch_policy_reaches_real_turn_runner": (pytest.mark.timeout(150),),
    "tests/gateway/test_session_policy.py::test_ordinary_daemon_cli_launch_policy": (pytest.mark.timeout(200),),
    # A v0.23.1 test recovers a lost peer admission only once its 30 s lease expires (by design),
    # then waits up to 60 s for the settle: 32.7 s green alone at --timeout=150, 2026-11-10, so the
    # runner's 30 s default killed the file. 90 s sits above the test's own 60 s wait.
    "tests/tui_gateway/test_hosted_room_two_gateway_peer.py::"
    "test_lost_admission_reply_and_refused_replay_run_the_turn_once": (pytest.mark.timeout(90),),
    # FH-TOOLING-LANE-TIMEOUTS-ICON-INSTALL (2026-10-25, measured alone): the installer file's three
    # git-staging tests take 29-70 s. The fork's --timeout=30 killed every one, so the file only ever
    # reported "no tests ran". The bound sits above its own subprocess bound (180 s); the runner's file
    # bound comes from scripts/fork_heavy_test_files.txt.
    "tests/scripts/install/test_install_ps1_native_calls.py": (pytest.mark.timeout(400),),
    # v0.23.6: two full approval evaluations of a 500-line grep script; 36 s alone on the Linux box,
    # past the fork's --timeout=30.
    "tests/approval/test_approval_scan_incomplete_human_only.py::"
    "test_approvals_test_matches_the_runtime": (pytest.mark.timeout(120),),
    # v1.0.7: the retry's second `import openai` meets the first Gate again, which waits out its own
    # 30 s release bound before falling through (by the test's design): 31.9 s alone, 2026-12-19,
    # past the fork's --timeout=30. 120 s sits above that wait and below the test's 300 s child bound.
    "tests/agent/test_openai_loader_first_init.py::"
    "test_failed_first_import_publishes_nothing_and_retries": (pytest.mark.timeout(120),),
    # v0.23.6: the patched 0.05 s batch timeout is raised to terminal's own 180 s deadline floor
    # (upstream tools/terminal_tool.py::_terminal_deadline_floor), so the guard fires at ~188 s.
    "tests/agent/test_interrupt_issuer_attribution.py::"
    "test_soft_interrupt_with_tool_reason_is_attributed_to_the_system": (pytest.mark.timeout(300),),
    # MCF-66: reads the real ~/.claude/.credentials.json via the fixture's
    # redirected Path.home() (gate: tests/test_claude_code_credentials_file_gate.py).
    "tests/hermes_cli/test_codex_cli_model_picker.py::"
    "test_claude_code_file_detected_by_model_picker": (_CREDENTIALS_FILE,),
    # Identity-only inspection of the frozen updater surface; never invokes it.
    "tests/hermes_cli/test_lazy_command_exports.py::"
    "test_frozen_updater_surface_resolves_to_real_objects": (_REAL_PAUSE,),
    # The real negative liveness poll takes 30 s plus process startup; the
    # fork's repo-wide --timeout=30 cannot observe the expected refusal.
    "tests/hermes_cli/test_gateway_job_teardown_live.py::TestResumeVerificationLive::"
    "test_dead_relaunch_is_not_reported_as_success": (
        pytest.mark.timeout(90),
        # A live gateway anywhere on the machine answers the fleet-wide poll.
        _NO_LIVE_GATEWAY,
    ),
    "tests/test_tests_tree_layout.py::"
    "test_every_test_directory_mirrors_a_source_directory_or_is_declared": (
        pytest.mark.xfail(strict=True, reason=(
            "the fork's tests/_downstream/ (id marks, conftest plugin) and "
            "tests/tooling/ (fork gates) mirror no source package and upstream's "
            "_NON_MIRROR_DIRS cannot name them; fork half: "
            "tests/test_tests_tree_layout_downstream.py"
        )),
    ),
    "tests/hermes_cli/test_dashboard_tui_backcompat.py::"
    "test_dashboard_tui_flag_is_accepted_not_rejected": (
        pytest.mark.xfail(reason=_FORK_LIVE_SYSTEM_GUARD, strict=True),
    ),
    # FH-HERMES-CLI-GATEWAY-UPDATE-REDS-REMAINDER: the guard is right to refuse (a broken
    # update fence would start a real gateway against the developer's HOME).
    "tests/hermes_cli/test_gateway_runtime_ensure.py::"
    "test_public_ensure_json_deadline_and_invalid_invocation": (
        pytest.mark.xfail(reason=_FORK_LIVE_GUARD_ENSURE, strict=True),
    ),
    "tests/hermes_cli/test_gateway_windows.py::"
    "test_build_gateway_argv_keeps_venv_console_python_for_uv_venv": (
        pytest.mark.xfail(reason=_FORK_MANAGED_PYTHON, strict=True),
    ),
    **{
        f"tests/hermes_cli/test_gateway_windows.py::{test}": (
            pytest.mark.xfail(reason=_FORK_SPAWN_DETACHED, strict=True),
        )
        for test in (
            "test_spawn_detached_marks_primary_breakaway_success",
            "test_spawn_detached_warns_and_marks_no_breakaway_fallback",
        )
    },
    # MCF-66: these files drive the real ~/.claude/.credentials.json
    # reader/writer; the fork opts them in AND points Path.home() at tmp_path.
    **{
        f"tests/agent/{name}.py": (_CREDENTIALS_FILE, _CLAUDE_HOME_TMP)
        for name in (
            "test_anthropic_borrowed_row_authority",
            "test_anthropic_credential_persist_failure",
            "test_anthropic_spent_rotation_verdict",
            # h10b-fix: arm A needs the real reader over CLAUDE_CONFIG_DIR=tmp_path.
            "test_anthropic_external_login_optout",
            # v0.23.6 (#154242 Foundry key binding, the pool-bound refresh): each seeds a Claude
            # Code login under a tmp CLAUDE_CONFIG_DIR and needs the real reader to load it.
            "test_anthropic_foundry_pool_rotation",
            "test_anthropic_pool_bound_refresh",
            "test_auxiliary_anthropic_foundry_key",
            # v1.0.7: a Hermes refresh writes the borrowed login back to a tmp CLAUDE_CONFIG_DIR and
            # reads it again; the fixture's stubbed writer would leave the file unwritten.
            "test_anthropic_credfile_writeback",
        )
    },
    "tests/hermes_cli/test_runtime_provider_anthropic_foundry_pool.py": (_CREDENTIALS_FILE, _CLAUDE_HOME_TMP),
    # macOS-only classes; each _setup redirects Path.home() itself.
    **{
        f"tests/agent/test_anthropic_keychain.py::{cls}": (_CREDENTIALS_FILE,)
        for cls in ("TestReadClaudeCodeCredentialsPriority", "TestReadClaudeCodeCredentialsDesync")
    },
    "tests/agent/test_external_skills.py::TestGetAllSkillsDirs::test_local_always_first": (
        _fork_replaces(
            "agent.skill_utils.get_all_skills_dirs (shared skills root second)",
            "tests/agent/test_external_skills_downstream.py",
        ),
    ),
    # RT-CONTEXT-MANIFEST-SHADOWED: upstream's parity test expects CLAUDE.md, .cursorrules,
    # .cursor/rules/*.mdc and both AGENTS files shadowed; the fork loads every present kind.
    "tests/agent/test_context_file_sources.py::test_manifest_matches_what_the_prompt_actually_loads": (
        _fork_replaces(
            "agent.context_file_sources.list_context_file_sources (every present kind loaded)",
            "tests/agent/test_context_file_sources_downstream.py",
        ),
    ),
    "tests/agent/test_prompt_builder.py::TestBuildContextFilesPrompt::"
    "test_hermes_md_still_wins_over_agents_override": (
        _fork_replaces(
            "agent.prompt_builder.build_context_files_prompt (context sources load additively)",
            "tests/agent/test_prompt_builder_downstream.py",
        ),
    ),
    **{
        f"tests/test_live_system_guard.py::{test}": (
            _fork_replaces(
                "_live_system_guard backend-spawn arm (tests/conftest.py)",
                "tests/test_live_system_guard_downstream.py",
            ),
        )
        for test in (
            "test_gateway_start_inside_a_container_exec_is_not_blocked",
            "test_gateway_start_on_the_host_is_still_blocked",
        )
    },
    "tests/test_live_system_guard_self_test.py::"
    "test_subprocess_run_gateway_status_passes_through": (_LOOKALIKE,),
    # v0.23.1's ssh spawn tests run the remote spawn script in a local sh against a test-owned
    # ``hermes`` stand-in (a sleeper script under tmp_path, HOME=tmp_path). The tests/hermes_cli
    # gateway fence reads ``hermes ... serve`` in it as a backend start; the lookalike mark is the
    # fence's exemption for a test-owned stand-in. Upstream already bypasses the root guard on the
    # two that detach; the update-marker one never reaches the stand-in, but the root guard's
    # backend-spawn arm (fork) refuses the script before it can refuse, so it takes the bypass too.
    "tests/hermes_cli/test_gateway_connections_ssh.py::"
    "test_spawn_command_detaches_serve_and_publishes_its_pid": (_LOOKALIKE,),
    "tests/hermes_cli/test_gateway_connections_ssh.py::"
    "test_a_quote_in_the_hermes_path_still_proves_ownership_of_our_serve": (_LOOKALIKE,),
    "tests/hermes_cli/test_gateway_connections_ssh.py::"
    "test_spawn_command_refuses_while_an_update_marker_is_live": (_LOOKALIKE, _LIVE_GUARD_BYPASS),
    # v1.0.7's deprecation-notice tests start a real ``python -m hermes_cli.main serve --port 0`` (or one
    # refused on an occupied port) with HERMES_HOME=tmp_path/home and HOME=tmp_path, and terminate it in the
    # test; the root guard's backend-spawn arm (fork) admits only an ``--isolated`` serve on such a home, and
    # the tests/hermes_cli gateway fence refuses any serve: the lookalike mark is that fence's exemption.
    **{
        f"tests/hermes_cli/test_dashboard_serve_deprecation_notice.py::{test}": (_LOOKALIKE, _LIVE_GUARD_BYPASS)
        for test in (
            "test_a_real_serve_keeps_stdout_and_says_it_once_on_a_terminal",
            "test_on_one_terminal_the_ready_line_comes_first_and_the_notice_after_it",
            "test_on_one_terminal_a_port_in_use_refusal_prints_no_notice_and_its_sentinel_first",
        )
    },
    # v1.0.7's managed cron toolsets expect exactly the job's own {cronjob, file}; the fork's eternia-lens
    # plugin adds the default-on plugin toolset ``lens`` to every resolved set.
    "tests/cron/test_cron_plugin_api_agent_scheduling.py::test_managed_toolsets_and_scheduling_agree_with_cron": (
        _fork_replaces(
            "plugins/eternia-lens toolset 'lens' (a default-on plugin toolset)",
            "tests/hermes_cli/test_plugin_toolset_defaults_downstream.py",
        ),
    ),
    # v0.23.6's explicit-empty platform toolsets expect no toolset; the fork's eternia-lens plugin
    # registers the default-on plugin toolset ``lens``, which upstream keeps on an explicit empty list.
    **{
        f"tests/hermes_cli/test_tools_config.py::{test}": (
            _fork_replaces(
                "plugins/eternia-lens toolset 'lens' (a default-on plugin toolset)",
                "tests/hermes_cli/test_plugin_toolset_defaults_downstream.py",
            ),
        )
        for test in ("test_explicit_empty_platform_toolsets_merge_no_mcp_servers",
                     "test_explicit_empty_gateway_platform_toolsets_keep_mcp_controls")
    },
    # v1.0.7's Microsoft Store launcher tests (#154335) steer the interpreter through gateway.get_python_path
    # (the folder conftest's ``store`` fixture); the fork's resolve_managed_python ignores it and, finding no
    # Hermes virtualenv beside the package's bundled python, raises ManagedPythonUnavailable (in the test or
    # in the ``broken`` fixture's render). Lane decision on Store installs pending (w1219ap-hmv1).
    **{
        f"tests/hermes_cli/gateway_windows_store/{test}": (
            pytest.mark.xfail(reason=_FORK_MANAGED_PYTHON, strict=True),
        )
        for test in (
            "test_render.py::test_install_refuses_without_the_alias_and_writes_nothing",
            "test_render.py::test_repairs_and_drift_report_the_missing_alias_without_raising",
            "test_render.py::test_starts_from_a_running_hermes_keep_running_python",
            "test_repair.py::test_a_gone_alias_is_never_swapped_for_the_shared_one",
            "test_repair.py::test_a_home_that_cannot_be_resolved_leaves_the_launcher",
            "test_repair.py::test_ensure_heals_the_task_launcher_then_runs_the_task",
            "test_repair.py::test_ensure_skips_a_task_that_cannot_start_while_the_alias_is_off",
            "test_repair.py::test_ensure_skips_the_task_when_the_alias_is_turned_off_after_install",
            "test_repair.py::test_the_repair_replaces_a_launcher_that_runs_python_inside_the_package",
            "test_repair.py::test_with_the_alias_off_the_repair_leaves_the_launcher",
            "test_repair.py::test_a_store_install_leaves_a_script_install_s_launcher_alone",
            "test_repair.py::test_a_task_drift_repair_keeps_a_script_install_s_working_launcher",
            "test_repair.py::test_a_task_drift_repair_renders_a_launcher_that_cannot_run",
            "test_status.py::test_status_does_not_call_a_blocked_or_alias_less_auto_start_healthy",
            "test_status.py::test_status_names_the_alias_when_only_the_shared_one_is_there",
            "test_status.py::test_status_judges_the_program_the_installed_launcher_runs",
        )
    },
    # v0.23.6's Store-update launcher repair steers the interpreter through gateway.get_python_path;
    # the fork's resolve_managed_python renders the launcher instead (test_an_unstattable_... passes).
    **{
        f"tests/hermes_cli/test_gateway_windows_dead_launcher.py::{test}": (
            pytest.mark.xfail(reason=_FORK_MANAGED_PYTHON, strict=True),
        )
        for test in (
            "test_ensure_rerenders_the_task_launcher_before_running_it",
            "test_ensure_rerenders_the_startup_entry_launcher",
            "test_an_unreadable_cmd_helper_blocks_neither_discovery_nor_the_vbs",
            "test_a_named_profile_client_renders_the_root_launcher_for_the_root",
            "test_the_repair_keeps_the_installed_home_spelling",
            "test_a_live_or_foreign_launcher_is_left_alone",
        )
    },
    # v0.23.6 reads least_used's per-login request_count back from auth.json; the fork keeps the
    # counts in the rotation-cursor sidecar and writes no auth.json row per pick (MCF-16).
    "tests/hermes_cli/test_external_process_provider_seam.py::"
    "test_least_used_spreads_fresh_runtimes_and_overlapping_picks_both_count": (
        _fork_replaces(
            "agent_runtime/providers/pool_rotation.py PoolRotationMixin._record_pick (counts in the cursor sidecar, no "
            "auth.json write per pick)",
            "tests/agent/test_credential_pool_least_used_durability.py",
        ),
    ),
    # v1.0.7 reads a round-robin pick back as auth.json's renumbered priorities; the fork's MCF-44 cursor
    # keeps the rotation in a typed sidecar and leaves auth.json's order alone (fork-diverged by ruling;
    # row RT-FU-THE-ANTHROPIC-POOL-ROTATES-ON-UPSTREAMS-STORED-ORDER-OR-SAYS-WHY-NOT).
    **{
        f"tests/agent/test_credential_pool_disk_order.py::{test}": (
            _fork_replaces(
                "agent_runtime/providers/pool_rotation.py PoolRotationMixin (round-robin cursor in a sidecar, no "
                "auth.json reorder per pick)",
                "tests/agent/test_credential_pool_rotation_cursor.py",
            ),
        )
        for test in ("test_stale_cooldown_write_keeps_concurrent_round_robin_order",
                     "test_round_robin_pick_still_rotates_disk_order")
    },
    # v1.0.7 expects two waited retries before an exhausted 429 with Retry-After 90 s; the test caps each
    # wait (RETRY_AFTER_CAP_S) far below 90 s, so the fork's retry ladder ends the cycle after attempt 1
    # (a reset no remaining capped wait reaches is not slept into; RT-RETRY-AFTER-CAP-RETRIES-WEEK-LIMIT).
    "tests/agent/test_turn_end_failure_class.py::"
    "test_exhausted_rate_limit_is_one_classified_event_without_provider_text": (
        _fork_replaces(
            "agent_runtime/providers/retry_wait.py reset_outlasts_retries",
            "tests/agent_runtime/test_provider_retry_wait.py",
        ),
    ),
    # v1.0.7 recognizes an upstream v0.23.6 Desktop launcher by rebuilding it from the CURRENT launcher
    # template minus one fragment; the fork's template passes ``python=sys.executable`` to
    # print_runtime_command (RT-PRINT-RUNTIME-COMMAND-NAMES-OTHER-STORE), so the rebuild never equals
    # upstream's v0.23.6 bytes and the switch defers. No legacy-launcher work (owner 2026-11-22/23).
    **{
        f"tests/hermes_cli/test_bundle_migration.py::{test}[{legacy}]": (
            pytest.mark.xfail(strict=True, reason=(
                "the fork's hermes_cli/_launchers.py launcher template (print_runtime_command(..., "
                "python=sys.executable)) is not upstream's, so upstream's v0.23.6 launcher is not recognized; "
                "no legacy-launcher support (owner ruling)")),
        )
        for test, legacy in (
            ("test_desktop_switch_recognizes_generated_local_launchers_without_permitting_deletion", "v0.23.6"),
            ("test_desktop_switch_requires_unmodified_windows_bootstrap", "v0.23.6-.cmd"),
            ("test_desktop_switch_requires_unmodified_windows_bootstrap", "v0.23.6-.exe"),
            ("test_desktop_switch_verifies_windows_user_bin_separately", "v0.23.6-.cmd"),
            ("test_desktop_switch_verifies_windows_user_bin_separately", "v0.23.6-.exe"),
        )
    },
    # v0.23.6: the backend under test is a test-owned stand-in (a sleeper written to
    # tmp_path/checkout/hermes_cli/main.py; a systemd-run recorder on a tmp PATH) whose argv
    # spells ``dashboard`` / ``gateway``; the fork's backend-spawn arm and the tests/hermes_cli
    # gateway fence are the only refusals (the lookalike mark is that fence's stand-in exemption).
    **{
        f"tests/hermes_cli/gateway_migrate_backends_apply/test_preflight_round5.py::{test}": (
            _LOOKALIKE, _LIVE_GUARD_BYPASS)
        for test in ("test_a_working_directory_that_cannot_be_entered_is_refused",
                     "test_a_working_directory_that_exists_still_migrates")
    },
    "tests/hermes_cli/test_gateway_migrate_backends_host_writes.py::"
    "test_a_detached_run_starts_the_real_located_systemd_run_with_a_string_argv": (_LOOKALIKE, _LIVE_GUARD_BYPASS),
    # v0.23.6 boots a REAL ``hermes -p worker serve --isolated`` whose env keeps the developer's
    # HOME, which is not the re-homed isolated serve the guard admits; the guard is right to refuse.
    "tests/hermes_cli/test_isolated_scope_listing.py::"
    "test_real_profile_flag_isolated_serve_lists_only_its_profile": (
        pytest.mark.xfail(strict=True, reason=(
            "the fork's live-system guard (tests/_downstream/live_guard_classify.py::refuse_backend_spawn) "
            "refuses a real `hermes -p worker serve --isolated` that keeps the developer's HOME")),
    ),
    # v0.23.1's holder scan finds a sleeper the test spawned with its cwd in tmp_path's release
    # dir; tests/hermes_cli's _no_live_process_table empties psutil.process_iter, so it found none.
    "tests/hermes_cli/test_desktop_release_holders.py": (_REAL_PROCESS_TABLE,),
    # The same fork arm refuses the host start first, with its own message, so upstream's
    # "REAL hermes gateway runtime" match fails off Windows too (seen red on Linux main, lane
    # w1101h-h); on win32 the v0.22.4 upstream-red row already xfails it.
    **({} if _WIN else {
        "tests/test_live_system_guard_self_test.py::"
        "test_host_gateway_start_blocked_but_container_exec_allowed": (
            _fork_replaces(
                "_live_system_guard backend-spawn arm (tests/conftest.py)",
                "tests/test_live_system_guard_downstream.py",
            ),
        ),
    }),
    # An argless SessionDB() must resolve through the profile scope; the hermetic
    # DEFAULT_DB_PATH pin (set only once hermes_state is imported) beat it whenever an
    # earlier test in the process imported it (tests/_downstream/state_db_scope.py).
    "tests/gateway/test_multiplex_residue_parity.py::"
    "test_stale_served_turn_never_recreates_archived_profile": (_STATE_DB_THROUGH_SCOPE,),
    "tests/gateway/test_multiplex_routing_authz.py::"
    "test_completion_preflight_runs_in_target_profile_scope": (_STATE_DB_THROUGH_SCOPE,),
    # Each probe spawns twelve children through spawn_local (bash + python per child,
    # ~0.3 s apiece on Windows): 3.5-4 s a probe measured outside pytest, nine probes in the
    # first test and six in the second -> 35.96 s and 24.51 s alone with --timeout=0
    # (lane r-gateway, 2026-10-17); the fork's 30 s cap killed the first every run.
    # A timeout's os._exit skipped the probe's finally and left its busy-waiters alive
    # (40 on 2026-10-18); the job keeps them from outliving the test (tests/_downstream/child_job.py).
    "tests/hermes_cli/test_completion_backlog.py": (pytest.mark.timeout(120), _CHILDREN_DIE_WITH_THE_TEST),
    # Upstream e2e files whose module fixtures drive real `hermes` children; no hang, the work is
    # that long (FH-E2E-KANBAN-ROUTING-RED-ON-MAIN, lane w1110d-hm, alone at 1 worker, load ~22 on
    # this 52-core box, 2026-11-10). The kanban flow runs eight `hermes kanban` CLI boots (~2 s each)
    # and two real workers (13.5 s and 5.9 s, the first cold-starting the profile daemon):
    # 32.4 s setup, then 23.6 s for the clean-handoff flow. The routing table runs its 17 CLI cases
    # six wide (45.5 s setup) and a real gateway's /model switch (14.9 s). Run side by side at load
    # ~50 the two files took 100 s and 94 s whole, so each bound is ~5x its longest alone item.
    "tests/e2e/core/kanban/test_kanban_rate_limit_review.py": (pytest.mark.timeout(180),),
    "tests/e2e/core/tenancy/test_routing_truth_table.py": (pytest.mark.timeout(240),),
    # Upstream's safe-mode contract starts a real gateway daemon, runs an in-process turn, then two
    # real `hermes chat` CLIs on a PTY against a loopback model; its own waits are 60 s and 90 s.
    # No hang: 54.9 s alone at load ~24 on this 52-core box (FH-MAIN-RED-SAFE-MODE-TIMEOUT, lane
    # w1110d-foot, 2026-11-10), so the bound is ~4x that.
    "tests/hermes_cli/test_safe_mode.py": (pytest.mark.timeout(240),),
    # The fork runs the whole tree under --timeout=30; these PowerShell
    # harnesses carry their own child budgets above that.
    "tests/scripts/desktop_update/test_desktop_update_windows_cwd.py": (pytest.mark.timeout(75),),
    # Upstream's live uninstall starts a real gateway and four `hermes` CLI children, each under
    # its own 180 s budget: 32.4 s (killed by the 30 s cap) and 42.8 s green alone at 1 worker on
    # this box, 2026-10-17 (lane r-plugins).
    "tests/hermes_cli/test_plugin_uninstall_windows_live.py::"
    "test_uninstall_while_gateway_has_plugin_loaded": (pytest.mark.timeout(180),),
    # Upstream's bootstrap repair runs a real `uv lock` and a real bootstrap child per case (own
    # budgets 60-90 s): 16.2-17.3 s per case alone on this box, 2026-10-17, so the 30 s cap kills
    # a case once the box is loaded (lane r-plugins).
    "tests/pm/test_startup_recovery.py::test_bootstrap_repairs_before_dependency_activation": (
        pytest.mark.timeout(120),
    ),
    # v0.22.2's PowerShell clone-failure case runs install.ps1 under its own 240 s child
    # budget and takes 29.2 s alone on this box (2026-10-16), so the 30 s cap killed it
    # under load (release lane rel-0222-reds).
    "tests/scripts/install/test_install_clone_throttle_fallback.py::"
    "test_clone_failure_reason_carries_gits_own_error": (pytest.mark.timeout(120),),
    # Upstream's scripts/check CLI tests drive real git hooks and checker children; each child
    # costs 6-9 s on this box, so several outrun the 30 s cap alone. Measured alone with
    # --timeout=0, 2026-10-22 (lane w1022a-tests, FH-CODE-HEALTH-CLI-HOOK-TIMEOUT): msys hooks
    # 102.4 s, pre-push 99.7 s, npm tooling failure 63.5 s, venv hooks 43.9 s, staged health
    # 39.9 / 34.7 s. Each bound is about twice its measurement.
    **{
        f"tests/scripts/test_code_health_cli.py::{test}": (pytest.mark.timeout(bound),)
        for test, bound in (
            ("test_hooks_run_with_msys_path_conversion_disabled", 240),
            ("test_pre_push_judges_a_checker_branch_pushed_from_an_older_checkout", 240),
            ("test_tooling_failure_exits_2_without_a_traceback", 150),
            ("test_hooks_prefer_the_repo_virtualenv_over_path_python", 120),
            ("test_staged_health_ignores_unstaged_policy_and_engine", 120),
        )
    },
    # Upstream's GitSpawn index-probe test ends with an ls-remote and a fetch --unshallow to
    # ssh://git@example.invalid; each waits out the host's name lookup (13.3 s for one
    # ls-remote on this box). 49.4 s alone with --timeout=0, 2026-10-22 (lane w1022a-tests,
    # FH-MAIN-IMPORTER-REDS-1021).
    "tests/security/test_gitspawn_config_injection.py::"
    "test_index_reading_probes_and_kanban_gc_git_are_safe": (pytest.mark.timeout(120),),
    # Lane h10-fhrest (2026-09-29): _apply_tui_python_env runs shutil.which("") for an
    # unset HERMES_PYTHON, which stats every PATH directory; a developer PATH that
    # carries a real hermes home's bin trips the home-I/O guard. Upstream PR candidate:
    # an empty HERMES_PYTHON is unset before the lookup.
    "tests/hermes_cli/test_web_server_profile_unification.py::TestProfileScopedChatPty": (
        _STRIP_REAL_HOME_PATH,
    ),
    "tests/scripts/desktop_update/test_desktop_update_windows_progress.py": (pytest.mark.timeout(120),),
    "tests/scripts/desktop_update/test_desktop_update_windows_ui_delivery.py": (pytest.mark.timeout(75),),
    "tests/scripts/desktop_update/test_desktop_update_windows_pipe_drain.py::"
    "test_update_step_survives_pipe_leak_flood_and_live_child_stall": (pytest.mark.timeout(330),),
    # Upstream's bundle test copies the host interpreter's whole prefix into its
    # payload and tree-digests it ~55 times under the home-I/O guard (a realpath per
    # stat): 57 s on X:, ~245 s under the runner's C: temp root (lane h7-reds, 2026-09-29).
    "tests/scripts/test_bundle_native.py::"
    "test_bundle_stages_git_tree_and_runs_native_children_before_manifest": (pytest.mark.timeout(360),),
    # Shared-provider correction 2026-09-29: an IDLE compute-host model pick reaches the live
    # owner (agent_runtime.chat_turn.engine.gateway.compute_model_selection.forward) instead of deferring.
    "tests/tui_gateway/test_compute_host_pending_model_switch.py::"
    "test_config_set_model_defers_on_compute_host_session": (
        _fork_replaces(
            "tui_gateway.methods_config_set._set_model (idle compute picks forward to the owner)",
            "tests/tui_gateway/test_compute_host_pending_model_switch_downstream.py",
        ),
    ),
    # v0.23.1 (#150283): upstream's compute-host relay stubs answer respond() with None / a bare bool;
    # the fork relays only on the child's respond.ack (the mirror stays until it acknowledges).
    **{
        f"tests/tui_gateway/test_vault_preview_fill.py::{name}": (
            _fork_replaces(
                "tui_gateway.compute_host_bridge._answer_compute_host_request (child respond.ack required)",
                "tests/tui_gateway/test_vault_preview_fill_downstream.py",
            ),
        )
        for name in (
            "test_preview_vault_request_is_live_only_and_still_resolves[True]",
            "test_isolated_preview_read_is_redacted_in_the_owning_profile_before_the_child",
            "test_non_preview_relayed_reply_is_forwarded_untouched",
        )
    },
    # v0.23.1's body undoes its `ssh` fixture's fake backend with monkeypatch.undo(); the fork
    # narrows that undo to the body's own patches, so the fake survives and the stream 404s.
    "tests/hermes_cli/test_web_server_ssh_media_stream.py::test_a_down_ssh_host_is_unavailable_to_the_stream": (
        _fork_replaces(
            "scoped_monkeypatch_undo (tests/_downstream/body_patch_scope.py keeps the fixture's fake _fs_backend)",
            "tests/hermes_cli/test_web_server_ssh_media_stream_downstream.py",
        ),
    ),
    # v0.23.1 pins the startup checkout-SHA read to one `git rev-parse HEAD`; the fork's q-version
    # seam answers it from the git files, so it spawns none.
    # v0.23.1's serve handler ledger lists upstream's verbs; the fork's serve adds its own, so the
    # whole-ledger equality lives on the fork-owned copy and upstream's file keeps its bytes.
    "tests/hermes_cli/test_serve_handler_ledger.py::test_committed_ledger_lists_every_live_handler": (
        _fork_replaces(
            "agent_runtime gateway verbs (eternia.*, session.recover/recovery/retire)",
            "tests/hermes_cli/test_serve_handler_ledger_downstream.py",
        ),
    ),
    "tests/hermes_cli/test_version_info_startup_git.py::test_startup_checkout_sha_read_is_one_rev_parse": (
        _fork_replaces(
            "hermes_cli.fork_install.version_info_cache.memoize_run_git (rev-parse HEAD read from the git files)",
            "tests/hermes_cli/test_version_info_startup_git_downstream.py",
        ),
    ),
    # v0.23.1: upstream's BRIDGE counts tool_describe, which the fork's standalone tool_describe
    # keeps in every non-empty tool list; the fork half runs these bodies with the search bridge.
    **{
        f"tests/tools/test_tool_defs_memo_availability.py::{name}": (
            _fork_replaces(
                "model_tools.get_tool_definitions via agent_runtime.chat_tools.tool_defs_observability.with_tool_describe",
                "tests/tools/test_tool_defs_memo_availability_downstream.py",
            ),
        )
        for name in (
            "test_bridge_tools_stay_out_of_a_live_session_when_its_only_deferrable_tools_recover",
            "test_pin_restore_in_the_same_process_keeps_the_pinned_bridge_through_an_outage",
        )
    },
    # Lane bridge-direct (2026-10-08): an in-scope eager name sent through tool_call is
    # dispatched by name, not refused; upstream's correction stays for unknown names.
    "tests/tools/test_tool_search.py::TestRegression_OpenClawCron84141::"
    "test_unwrap_rejects_core_tool_attempt": (
        _fork_replaces(
            "tools.deferral.resolve_underlying_call via agent_runtime.chat_tools.bridge_rebinds.admit_direct_in_resolve",
            "tests/agent_runtime/chat_tools/test_tool_search_downstream.py",
        ),
    ),
    # Same admission: since v1.0.7 the test process registers read_file (tools.builtin.files.tool) before its
    # last row, so the fork dispatches it by name instead of "directly-listed tool"; the unknown-name and
    # did-you-mean corrections it also pins stay upstream's (test_tool_search_downstream's eager/unknown case).
    "tests/tools/test_connector_bridge_wiring.py::test_resolve_unknown_name_points_at_tool_search_not_direct_call": (
        _fork_replaces(
            "tools.deferral.resolve_underlying_call via agent_runtime.chat_tools.bridge_rebinds.admit_direct_in_resolve",
            "tests/agent_runtime/chat_tools/test_tool_search_downstream.py",
        ),
    ),
    "tests/tools/test_tool_search_multiquery.py::TestBatchedDescribe::"
    "test_registered_direct_surface_name_keeps_exact_error": (
        _fork_replaces(
            "tools.deferral.dispatch_tool_describe (details for an in-session direct tool)",
            "tests/tools/test_tool_search_multiquery_downstream.py",
        ),
    ),
    # Lane REDS3: the bundled eternia-harness plugin (kind backend, auto-loaded)
    # registers post_api_request for the usage ledger (f5c9838487), and upstream's
    # test does not take the bundled tree out of its sweep.
    "tests/hermes_cli/test_plugins.py::TestPluginHooks::test_request_hooks_are_invokeable": (
        _fork_replaces(
            "eternia-harness post_api_request hook (plugins/eternia-harness, usage ledger)",
            "tests/hermes_cli/test_plugins_downstream.py",
        ),
    ),
    # Daily branch at upstream e6899c8090d (lane r-sync, 2026-10-16): upstream's new
    # session_policy.build_policy discovers plugins, so the bundled eternia-harness plugin's
    # pre_tool_call refuse_tool_call (blocked tools + the flutter-build guard) sits in the hook
    # list these tests expect to hold only shell hooks. All three green on the pure upstream tip.
    **{
        f"tests/gateway/test_shell_hook_resync.py::{name}": (
            _fork_replaces(
                "eternia-harness pre_tool_call hook refuse_tool_call (plugins/eternia-harness)",
                "tests/agent_runtime/test_native_worker_permissions.py",
            ),
        )
        for name in (
            "test_gateway_resync_follows_config_and_allowlist_without_prompting",
            "test_resync_keeps_in_memory_consent_and_never_disarms_on_bad_input",
        )
    },
    # Upstream v0.23.1's conversation_id probe reads its event list off the FIRST pre_tool_call
    # hook, which is the bundled eternia-harness refuse_tool_call; the fork half re-runs the same
    # test bodies on a fixture that takes the probe plugin's own hook.
    **{
        f"tests/agent/test_plugin_conversation_id.py::{name}": (
            _fork_replaces(
                "eternia-harness pre_tool_call hook refuse_tool_call (plugins/eternia-harness)",
                "tests/agent/test_plugin_conversation_id_downstream.py",
            ),
        )
        for name in (
            "test_conversation_id_survives_compression_rotation[sequential-cli]",
            "test_conversation_id_survives_compression_rotation[concurrent-tool]",
            "test_delegated_child_reports_its_delegators_conversation",
        )
    },
    # Upstream v0.23.1 (6393828580) anchors "a shipped built-in the session lacks" on an eager,
    # available browser_exec; the fork's tool_search scope holds eager in-session names too
    # (bridge_rebinds.admit_direct_in_scope), so that browser_exec is in the session.
    **{
        f"tests/hermes_cli/test_shared_metrics_signals.py::{name}": (
            _fork_replaces(
                "agent_runtime.chat_tools.bridge_rebinds.admit_direct_in_scope (eager in-session names are in scope)",
                "tests/hermes_cli/test_shared_metrics_signals_downstream.py",
            ),
        )
        for name in (
            "test_only_a_disabled_shipped_builtin_is_reported",
            "test_turn_validation_reports_disabled_builtin_once_and_unknown_names_never",
        )
    },
    # The test makes load_config_readonly unreadable for all of create_profile; the fork's plugin
    # discovery reads through it too, and v0.23.1's create discovers plugins before the memory hook.
    "tests/hermes_cli/test_profiles_memory_hooks.py::test_an_unreadable_config_backend_never_fails_create": (
        _fork_replaces(
            "hermes_cli/plugins_discovery.py reader moved to load_config_readonly (upstream-footprint ledger)",
            "tests/hermes_cli/test_profiles_memory_hooks_downstream.py",
        ),
    ),
    # The same refuse_tool_call registration reaches session.create's launch-hook consent:
    # upstream counts exactly one pre_tool_call hook (row FH-SESSION-POLICY-HOOK-COUNT-RED).
    "tests/gateway/test_session_policy.py::"
    "test_launch_options_reach_the_owner_frozen_and_hooks_consented": (
        _fork_replaces(
            "eternia-harness pre_tool_call hook refuse_tool_call (plugins/eternia-harness)",
            "tests/gateway/test_session_policy_downstream.py",
        ),
    ),
    # Same branch: upstream's test drives a completion into a CLOSING session and expects the
    # claim to reach _run_prompt_submit (whose admission refuses and refunds). The fork fences a
    # closing session at the claim itself (d5aae459f2d); dropping the fence reds
    # test_retirement_releases_replay_not_transcript_or_execution_evidence, so it is kept.
    "tests/tui_gateway/test_notification_admission_refusal.py::"
    "test_refused_notification_retains_result_without_spending_attempts[completion]": (
        _fork_replaces(
            "tui_gateway.session_lifecycle._session_turn_admission closing fence (d5aae459f2d)",
            "tests/tui_gateway/test_native_session_retirement.py",
        ),
    ),
    # Same branch: a real daemon + CLI subprocess turn against a fake provider; 50 s alone on
    # main 3c4c2cd3aca and 86 s on the daily tip, both past the fork's --timeout=30 (red bare
    # on main too; the row's "green on main" was a runner pass).
    "tests/tools/test_completed_process_results.py::test_headless_terminal_result_survives_cli_exit": (
        pytest.mark.timeout(240),
    ),
    # Lane REDS3 (wave-close gate): the pool's round-robin position is a sidecar
    # cursor (agent_runtime.providers.pool_rotation, MCF-44), so select() leaves auth.json.
    "tests/hermes_cli/test_oauth_status_pool_observation.py::"
    "test_status_snapshot_leaves_round_robin_order_and_counts_untouched": (
        _fork_replaces(
            "agent_runtime.providers.pool_rotation sidecar cursor (credential_rotation.json)",
            "tests/hermes_cli/test_oauth_status_pool_observation_downstream.py",
        ),
    ),
    # Lane r-reds-a (2026-10-16): the test's premise is a REAL hermes console-script
    # install, found through the operator's PATH; on a fork workstation that install is
    # <real store>/bin, inside the root run_tests.sh hands the home I/O guard
    # (HERMES_TEST_REAL_ROOT), so shutil.which() probing it is refused as real-home I/O.
    "tests/tools/test_build_subprocess_env.py::"
    "test_e2e_scrubbed_env_resolves_bare_hermes_under_minimal_parent_path": (
        pytest.mark.skip(reason="probes the real hermes install, which the fork keeps under "
                                "the guarded real store root (<root>/bin/hermes.exe)"),
    ),
    # Upstream asserts an all-ok readiness while probing the REAL test-tmp volume; the
    # fork's test-tmp drive is over the probe's 90 % line (fixture: host_disk_room).
    "tests/gateway/test_readiness.py::"
    "test_collect_runtime_readiness_reports_healthy_local_runtime": (_HOST_DISK_HAS_ROOM,),
    # uv records a python-build-standalone interpreter's REAL directory as the venv home, not the
    # symlink upstream asserts; the shared test venv (and PM's store Python) is one. The point
    # (PM-built, no pre-PM baseline) is the twin's on any interpreter
    # (FH-SOURCE-LAUNCHER-AND-PM-TESTS-RED-ON-MAIN).
    "tests/pm/test_environment_build.py::"
    "test_a_checkout_venv_built_on_an_external_python_is_not_a_pre_pm_install": (
        pytest.mark.xfail(
            sysconfig.get_config_var("PYTHON_BUILD_STANDALONE") == 1, strict=True,
            reason="uv records a standalone build's real directory as the venv home, not the "
                   "symlink; fork half: tests/pm/test_environment_build_external_python_downstream.py",
        ),
    ),
    # Upstream's pnpm_project drives the REAL pnpm a developer's activated shell finds on PATH;
    # the fork's shared-venv runs never activate, so a box whose only pnpm is PM's own reds
    # here (FH-SOURCE-LAUNCHER-AND-PM-TESTS-RED-ON-MAIN; fixture: store_pnpm_on_path).
    **{
        f"tests/pm/test_update_dependency_legs.py::{name}": (_STORE_PNPM_ON_PATH,)
        for name in (
            "test_pnpm_refresh_uses_its_installed_entry_and_owned_project",
            "test_pnpm_refresh_prunes_unlocked_excludes_and_names_too_young_picks",
        )
    },
    # Upstream's PM, bundle and runner fixtures copy a cut-down checkout; the fork lines in the
    # copied files reach fork files the copy list never names (pm/ -> hermes_cli.fork_install since
    # c994c87d26, hermes_cli -> agent_runtime, run_tests.sh -> _fork_test_env.sh). Fixture:
    # fork_files_travel. The cold e2e row names its test: the file key is measured_walls' timeout.
    "tests/pm/test_activation_runtime.py": (_FORK_FILES_TRAVEL("tests.pm.activation_support"),),
    **{path: (_FORK_FILES_TRAVEL,) for path in (
        "tests/pm/test_startup_recovery.py", "tests/scripts/test_bundle_native.py",
        "tests/scripts/test_pm_runtime_bundle.py", "tests/scripts/test_tool_store_pins.py",
        "tests/pm/test_cold_runtime_e2e.py::test_cold_cli_builds_own_runtime_discovers_plugins_and_repairs_app",
    )},
    # v0.23.6's explicit-pick test (410176be97) expects a plugin key named like a built-in toolset
    # (``delegation``) to ride a pick that covers it; the fork keeps a built-in toolset built-in
    # (tools/toolsets.py fork seam, RT-LOCAL-RECOVERY-FROZEN-SAFE-TOOLS, c3b0c033f2), so the key never
    # switches on. Same tools either way: ``coding`` already holds delegate_task.
    "tests/gateway/test_session_policy_explicit_pick.py::test_a_pick_covering_a_builtin_named_plugin_key_keeps_it": (
        _fork_replaces(
            "built-in toolset stays built-in seam in tools/toolsets.py (RT-LOCAL-RECOVERY-FROZEN-SAFE-TOOLS)",
            "tests/hermes_cli/test_plugin_toolset_defaults_downstream.py",
        ),
    ),
    # Upstream's dashboard-beside-gateway and migrate tests start REAL `serve` / `dashboard`
    # backends (not --isolated); the fork's live-system guard refuses them however the child is
    # re-homed. Their read-only spawns (dashboard --status, gateway status, printing migrate, a
    # python -c CLI driver) pass the guard's precise carve-outs. Row
    # RT-PKG-THE-UPSTREAM-BACKEND-SPAWN-TESTS-RUN-UNDER-A-ROOT-THE-LIVE-GUARD-ACCEPTS.
    **{node: (pytest.mark.xfail(strict=True, reason=_FORK_LIVE_GUARD_REAL_BACKEND),) for node in (
        "tests/hermes_cli/test_dashboard_auth_prompt.py::test_the_prompt_stores_a_hash_and_a_signing_secret_and_the_backend_signs_in_with_it",
        "tests/hermes_cli/test_dashboard_auth_prompt.py::test_with_the_secret_in_the_environment_and_basic_disabled_the_prompt_still_writes_a_secret",
        "tests/hermes_cli/test_dashboard_beside_gateway_after_migration.py::test_the_old_command_on_another_address_of_the_gateways_port_stops_after_a_migration",
        "tests/hermes_cli/test_dashboard_password_command.py::test_the_new_password_signs_in_on_an_old_backend_on_a_wildcard_address",
        "tests/hermes_cli/test_dashboard_password_command.py::test_a_restart_keeps_sign_ins_and_one_after_a_change_ends_them",
        "tests/hermes_cli/test_dashboard_password_command.py::test_a_password_the_calling_environment_also_sets_is_named_and_still_wins_where_it_is_set",
        "tests/hermes_cli/test_dashboard_port_free_parity.py::test_a_port_held_by_another_process_keeps_the_old_answer_and_the_homes_files",
        "tests/hermes_cli/test_dashboard_port_free_parity.py::test_a_port_held_by_another_process_beside_this_homes_gateway_keeps_the_old_answer",
        "tests/hermes_cli/test_dashboard_port_held_by_gateway.py::test_the_old_command_on_the_gateways_port_names_the_gateway_and_stops_retrying[command0-hermes dashboard]",
        "tests/hermes_cli/test_dashboard_port_held_by_gateway.py::test_the_old_command_on_the_gateways_port_names_the_gateway_and_stops_retrying[command1-hermes serve]",
        "tests/hermes_cli/test_dashboard_port_held_by_gateway.py::test_the_sentinel_is_the_first_line_on_stdout",
        "tests/hermes_cli/test_dashboard_port_held_by_gateway.py::test_another_address_on_the_gateways_port_held_by_something_else_keeps_the_old_answer[::1]",
        "tests/hermes_cli/test_dashboard_port_held_by_gateway.py::test_another_address_on_the_gateways_port_held_by_something_else_keeps_the_old_answer[::]",
        "tests/hermes_cli/test_dashboard_port_held_by_gateway.py::test_a_wildcard_request_on_a_loopback_gateway_promises_no_other_device",
        "tests/hermes_cli/test_dashboard_port_held_by_gateway.py::test_the_hint_names_the_live_listener_not_a_config_edit_it_has_not_applied",
        "tests/hermes_cli/test_dashboard_status_beside_gateway.py::test_status_naming_a_listed_backends_port_never_asks_this_homes_gateway",
        "tests/hermes_cli/test_dashboard_status_beside_gateway.py::test_a_backend_on_another_address_of_the_port_does_not_hide_the_gateway_the_probe_reached",
        "tests/hermes_cli/test_dashboard_status_beside_gateway.py::test_a_process_with_no_listener_is_still_listed_but_does_not_hide_the_gateway",
        "tests/hermes_cli/test_dashboard_status_beside_gateway.py::test_a_backend_listening_on_another_address_of_the_same_port_does_not_hide_the_gateway",
        "tests/hermes_cli/test_gateway_migrate_backends_dry_run_readonly.py::test_the_dry_run_changes_no_file_unit_config_or_process[serve-by-hand]",
        "tests/hermes_cli/test_gateway_migrate_backends_dry_run_readonly.py::test_the_dry_run_changes_no_file_unit_config_or_process[plus-a-user-unit-file]",
        "tests/hermes_cli/test_gateway_migrate_backends_dry_run_readonly.py::test_status_and_restore_without_a_migration_change_nothing[serve-by-hand]",
        "tests/hermes_cli/test_update_old_backend_notice.py::test_an_old_backend_of_this_home_gets_one_paragraph_with_the_plan_command_and_nothing_changes",
        "tests/hermes_cli/test_update_old_backend_notice.py::test_reading_the_mode_of_the_active_home_writes_nothing",
    )},
    # The profile-create tests hang past the guard (an unreachable-URL create; a multiplex daemon
    # waiting on its gateway); same row. Not run: a hang is no xfail.
    **{node: (pytest.mark.xfail(run=False, reason=_FORK_LIVE_GUARD_REAL_BACKEND),) for node in (
        "tests/gateway/test_profile_create_through_gateway.py::test_cli_creates_through_a_live_gateway_local_and_by_url",
        "tests/gateway/test_profile_create_through_gateway.py::test_a_terminal_on_a_served_profile_creates_from_that_profile",
    )},
    # Upstream's runner tests drive scripts/run_tests.sh's activation path; on a workstation (no CI)
    # the fork's runner never activates and takes the shared test venv instead (owner 2026-10-15,
    # scripts/_fork_test_env.sh fork_shared_test_venv_fallback), which a faked account lacks.
    **{node: (_fork_replaces("shared-test-venv runner rule (scripts/_fork_test_env.sh)",
                             "tests/scripts/test_fork_test_env.py"),) for node in (
        "tests/scripts/test_tool_store_pins.py::test_faked_home_run_naming_the_account_store_never_provisions_other_pins_into_it[HERMES_RUNTIME_DIR]",
        "tests/scripts/test_tool_store_pins.py::test_faked_home_run_naming_the_account_store_never_provisions_other_pins_into_it[HERMES_HOME]",
        "tests/scripts/test_tool_store_pins.py::test_faked_home_whose_own_store_aliases_the_account_store_is_refused[.hermes]",
        "tests/scripts/test_tool_store_pins.py::test_faked_home_whose_own_store_aliases_the_account_store_is_refused[.hermes/tools]",
        "tests/scripts/test_tool_store_pins.py::test_suffixed_account_store_is_protected_like_the_default_one[HERMES_RUNTIME_DIR]",
        "tests/scripts/test_tool_store_pins.py::test_suffixed_account_store_is_protected_like_the_default_one[HERMES_HOME]",
        "tests/scripts/test_tool_store_pins.py::test_store_that_cannot_be_checked_without_a_bootstrap_python_is_refused",
        "tests/scripts/test_tool_store_pins.py::test_explicit_runtime_dir_is_checked_without_a_bootstrap_python",
        "tests/scripts/test_tool_store_pins.py::test_runtime_dir_naming_the_account_store_through_a_missing_component_is_recognised[True]",
        "tests/scripts/test_tool_store_pins.py::test_runtime_dir_naming_the_account_store_through_a_missing_component_is_recognised[False]",
        "tests/scripts/test_tool_store_pins.py::test_suffix_leading_the_faked_homes_store_back_to_the_account_store_is_refused",
        "tests/scripts/test_tool_store_pins.py::test_store_pm_cannot_resolve_is_refused_with_pms_reason",
        "tests/scripts/test_tool_store_pins.py::test_runtime_dir_through_a_link_into_the_account_store_is_recognised[missing/..]",
        "tests/scripts/test_tool_store_pins.py::test_runtime_dir_through_a_link_into_the_account_store_is_recognised[sub/..]",
        "tests/scripts/test_tool_store_pins.py::test_link_target_ending_in_a_newline_is_followed_as_named[host]",
        "tests/scripts/test_tool_store_pins.py::test_link_target_ending_in_a_newline_is_followed_as_named[bsd]",
        "tests/scripts/test_tool_store_pins.py::test_resolved_store_preserves_its_final_newline[account]",
        "tests/scripts/test_tool_store_pins.py::test_resolved_store_preserves_its_final_newline[fallback]",
        "tests/scripts/test_tool_store_pins.py::test_bootstrap_uv_is_not_staged_into_the_account_store_the_faked_home_links_to",
        "tests/scripts/test_tool_store_pins.py::test_relative_store_is_read_from_the_checkout_like_setup_reads_it[HERMES_RUNTIME_DIR]",
        "tests/scripts/test_tool_store_pins.py::test_relative_store_is_read_from_the_checkout_like_setup_reads_it[HERMES_HOME]",
        "tests/scripts/test_tool_store_pins.py::test_runtime_dir_through_a_link_loop_is_refused",
        "tests/scripts/test_tool_store_pins.py::test_runtime_dir_through_a_link_readlink_cannot_read_is_refused",
    )},
    # Upstream web-server tests whose restart / desktop-startup path runs the REAL
    # gateway orphan reap and its 30 s exit wait (fixture: conftest_plugin).
    **{
        node: (_NO_REAL_ORPHAN_REAP,)
        for node in (
            "tests/hermes_cli/test_web_server.py::TestWebServerEndpoints::"
            "test_telegram_onboarding_apply_reports_restart_failure_after_save",
            "tests/hermes_cli/test_web_server.py::TestDesktopCronTicker::test_ticker_runs_when_desktop",
        )
    },
    # Upstream's whole-tests/ shadow walk parses ~7,000 files (33.4 s alone, over the 30 s
    # cap under load); the fork half runs the same check through the shared parse.
    "tests/test_no_shadowed_test_definitions.py::test_no_shadowed_definitions_in_test_modules": (
        pytest.mark.skip(reason="run by tests/test_no_shadowed_test_definitions_downstream.py "
                                "(upstream's _duplicates_in, the shared parse, a def-name pre-filter)"),
    ),
    # Upstream test files the gate directory lists (its lint checkers): an upstream file
    # takes no edit, so its file-level ``gate`` mark is applied here
    # (tests/tooling/test_gate_directory_current.py reads it through ``ids_marked``).
    **{
        path: (_GATE,)
        for path in (
            "tests/hermes_cli/test_config_backend.py",
            "tests/hermes_cli/test_config_yaml_comment_preservation.py",
            "tests/scripts/test_bash_shebangs.py",
            "tests/scripts/test_case_collision_check.py",
            "tests/scripts/test_check_desktop_design_tokens.py",
            "tests/scripts/test_check_detached_spawns.py",
            "tests/scripts/test_check_dotenv_readers.py",
            "tests/scripts/test_check_no_tmp_literals.py",
            "tests/scripts/test_check_packaged_imports.py",
            "tests/scripts/test_check_profile_scope_patterns.py",
            "tests/scripts/test_check_tool_discovery.py",
            "tests/scripts/test_code_health_cli.py",
            "tests/scripts/test_footgun_subprocess_encoding.py",
            "tests/tools/test_subprocess_stdin_guard.py",
        )
    },
    # Upstream's own deadline, not a fork change: v1.0.7 (the running release, read off the tag) is past
    # hermes_state._REMOVAL_RELEASE v0.27.0 while v1.0.7 still ships the hermes_state stand-in. Removing
    # it is upstream's multi-file removal (hermes_state.py, plugin_api.json, the docs); retired when
    # upstream drops the stand-in or moves the release.
    "tests/test_hermes_state_standin.py::test_the_stand_in_is_removed_before_its_removal_release_ships": (
        pytest.mark.xfail(strict=True, reason=(
            "upstream v1.0.7 is past its own hermes_state removal release (v0.27.0) and still ships the "
            "stand-in; red on the pure tag")),
    ),
    # Upstream v1.0.7's reap-mid-check tests: the leader/child is reaped inside the guard's ancestry
    # walk. The fork's guard (tests/_fixtures/live_system_guard.py ``_own_children``) snapshots this
    # test's children lazily at the first guarded kill, so the second kill of the same PID is allowed
    # off that snapshot without a walk: no check runs for the reap to race, and the real kill of the
    # zombie succeeds. The verdict (own subtree, allowed) is upstream's.
    **{
        node: (pytest.mark.xfail(strict=True, reason=(
            "the fork's lazy children snapshot (tests/_fixtures/live_system_guard.py _own_children) "
            "allows a kill of this test's own child without the ancestry walk the reap races")),)
        for node in (
            "tests/test_live_system_guard.py::"
            "test_killing_an_own_group_whose_leader_is_reaped_mid_check_is_not_blocked",
            "tests/test_live_system_guard_self_test.py::"
            "test_a_kill_whose_target_is_reaped_mid_check_answers_like_the_real_kill",
        )
    },
    # FH-W1108C-WAVE-END-REDS (first Linux whole-tree run, 2026-11-08): upstream files red on
    # every host for a fork reason, each seen red alone on main.
    # The eternia-lens plugin's ``lens`` toolset is a default-on plugin toolset (owner 2026-10-29:
    # id-mark whatever plugin toolset stays on by default), so a profile-default session carries it.
    # An explicit pick drops unnamed plugin toolsets since upstream #147832 (410176be97, merged with
    # v0.23.6), so only the no-pick cases are left here (w1219at-hmreds 2026-12-19).
    **{
        node: (
            _fork_replaces(
                "plugins/eternia-lens toolset 'lens' (a default-on plugin toolset)",
                "tests/hermes_cli/test_plugin_toolset_defaults_downstream.py",
            ),
        )
        for node in (
            "tests/gateway/test_session_policy_coding_posture.py::"
            "test_profile_default_outside_a_workspace_or_without_focus",
            "tests/gateway/test_session_policy_coding_posture.py::"
            "test_a_project_file_written_mid_session_does_not_switch_toolsets",
            "tests/gateway/test_session_policy_coding_posture.py::"
            "test_tool_sources_and_picks_keep_their_toolsets_in_a_workspace[params0]",
            "tests/gateway/test_session_policy_coding_posture.py::"
            "test_only_session_create_opts_into_the_workspace_posture",
            "tests/gateway/test_session_policy_coding_posture.py::"
            "test_a_following_session_takes_a_profile_coding_context_change",
        )
    },
    # The lens tools defer, so the probe's no-tools request carries the bridge (as on the
    # test_local_session_recovery row above). Two real daemon boots: 22 s alone, past the fork's
    # --timeout=30 under the prepush's -j 8 (a pytest-timeout kill is no xfail).
    "tests/gateway/test_local_session_lineage.py::test_real_local_lineage_survives_cold_daemon": (
        _fork_replaces(
            "plugins/eternia-lens toolset 'lens' (a default-on plugin toolset whose deferred tools add the bridge)",
            "tests/hermes_cli/test_plugin_toolset_defaults_downstream.py",
        ),
        pytest.mark.timeout(90),
    ),
    # The FH-DEFER-PR-128649-SHARED-TLS carry: with no TLS setting, resolve_httpx_verify hands
    # one shared truststore context instead of ``True`` (the probe's urllib call keeps
    # upstream's no-context shape: hermes_cli.models._custom_provider_ssl_context's seam).
    **{
        f"tests/agent/test_custom_provider_ca_probes.py::test_probe_policy_edges[False-{case}]": (
            _fork_replaces(
                "agent.ssl_verify.resolve_httpx_verify shared default context (PR #128649 carry)",
                "tests/agent/test_ssl_verify.py",
            ),
        )
        for case in ("no-url", "unmatched", "missing-ca", "config-error")
    },
    # The fork's tool_call bridge admits an in-scope EAGER tool (bridge_rebinds
    # admit_direct_in_resolve), so a reachable core tool is dispatched, not told "call it directly".
    **{
        f"tests/tools/test_managed_worker_tool_diagnostics.py::"
        f"test_core_tool_guidance_follows_the_session[{case}-Call it directly]": (
            _fork_replaces(
                "agent_runtime.chat_tools.bridge_rebinds eager admission on the tool_call bridge",
                "tests/agent_runtime/chat_tools/test_tool_search_downstream.py",
            ),
        )
        for case in ("clarify-toolsets1", "delegate_task-toolsets2")
    },
    "tests/gateway/test_multiplex_cold_profile_sidebar_mutation.py::"
    "test_cold_profile_archive_unarchive_while_another_profile_is_attached": (
        pytest.mark.xfail(reason=_FORK_LIVE_GUARD_ENSURE, strict=True),
    ),
    **({} if _WIN else {
        # On win32 upstream_reds.py already xfails it with the same cause.
        "tests/hermes_cli/test_isolated_serve_ledger_marker.py::"
        "test_isolated_serve_ledger_row_is_marked_and_ordinary_serve_is_not": (
            _fork_replaces(
                "_live_system_guard backend-spawn arm (a real `hermes serve` on a tmp home)",
                "tests/test_live_system_guard_backend_arm_downstream.py",
            ),
        ),
        # The fork's bundled plugins change the stock prompt surface (skill_search, tool_search's
        # schema); the snapshot is upstream-owned, so regenerating it is an [up-fp] raise. On win32
        # upstream_reds_v0217.py already xfails it.
        "tests/ci/test_prompt_surface.py::test_committed_prompt_surface_is_current": (
            _fork_replaces(
                "bundled plugins' prompt and tool schemas (eternia-harness skill_search, tool_search)",
                "tests/agent_runtime/test_prompt_surface_downstream.py",
            ),
        ),
    }),
    # Upstream's minted "selected source" tree copies upstream's packages only, and the fork's
    # hermes_cli imports agent_runtime at module level (hermes_cli/main.py), so the completion
    # child exits "No module named 'agent_runtime'" before the behaviour under test. The fork does
    # not ship upstream's updater (ADR 0015; the file is skip-listed `unused`), so no fork twin is
    # owed; copying agent_runtime in would be an [up-fp] raise (FH-LINUX-SOURCE-UPDATE-FILES-RED-ON-MAIN).
    **{
        f"tests/hermes_cli/test_update_finish.py::{node}": (
            _fork_replaces(
                "agent_runtime import in hermes_cli (absent from upstream's minted update tree; ADR 0015 unused)",
                "none owed: the fork does not ship upstream's updater",
            ),
        )
        for node in (
            "test_failure_preserves_original_receipt_before_build[plan]",
            "test_interrupt_after_verification_closed_the_run_keeps_gateway_status_0",
            "test_missing_desktop_observation_uses_installed_products",
            "test_pre_pull_restart_enters_current_cli_with_original_arguments",
            "test_raising_fleet_restart_after_commit_is_a_followup_not_exit_1",
            "test_refused_gateway_resume_after_commit_is_a_followup_not_exit_1",
        )
    },
    # The store-Python "no generation" premise: the fork's borrowed-home activation finds this checkout's
    # real install under ~/.hermes (owning_home_root) and boots on it, so the children get a tmp $HOME.
    **{
        f"tests/tui_gateway/test_ink_helper_dependencies.py::{node}": (_PLATFORM_HOME_TMP,)
        for node in (
            "test_store_python_without_a_generation_names_the_remedy",
            "test_clipboard_helper_without_a_generation_answers_false",
        )
    },
    # v1.0.7's #161877 test releases the sudo worker in its finally by answering every frame again with
    # ``{}``; the fork's answer receipts (tui_gateway/server_requests.py ``_answer_receipts``) refuse a
    # settled question re-answered differently with ValueError, so the cleanup raises after the pass.
    "tests/tui_gateway/test_display_methods.py::"
    "test_install_sudo_answer_settles_only_on_the_socket_that_clicked_install": (
        _fork_replaces(
            "answer receipts (agent_runtime/chat_turn/engine/gateway/answer_receipts.py: a differing re-answer raises)",
            "tests/tui_gateway/test_native_answer_ack.py",
        ),
    ),
    # v1.0.7's basic dashboard-auth tests assert a forced discover_plugins() evicts and re-executes
    # the plugin module; the fork's tests/_downstream/plugin_module_keep.py hands the kept module back
    # instead, so these run cold.
    **{
        f"tests/plugins/dashboard_auth/test_basic_provider.py::TestRegister::{node}": (_COLD_PLUGIN_DISCOVERY,)
        for node in (
            "test_forced_discover_plugins_without_secret_keeps_sessions",
            "test_forced_discover_plugins_preserves_unsaved_logout_after_write_failure",
        )
    },
}


from tests._downstream.id_markers.measured_walls import _MEASURED_E2E_WALLS, _measured_bound  # noqa: E402

ROWS.update({path: (pytest.mark.timeout(_measured_bound(wall)),)
             for path, (wall, _blob) in _MEASURED_E2E_WALLS.items()})

if _WIN:
    ROWS.update({
        "tests/tools/test_local_env_blocklist.py::TestSanePathIncludesHomebrew::"
        "test_make_run_env_preserves_windows_mixed_case_path_key": (
            pytest.mark.xfail(reason=_FORK_SYSTEM_PATH, strict=True),
        ),
        # Upstream runs the bare binary name, which Windows resolves from System32 first; the fork's
        # PR #121226 copies run the PATH binary (FH-FOOTPRINT-FORK-TEST-HUNKS-OUT: upstream bytes kept).
        "tests/tools/test_execution_flag_detection.py::test_real_read_tool_binaries_confirm_option_ownership": (
            pytest.mark.skip(reason="bare-name spawn hits System32 on Windows; fork copy: "
                                    "tests/tools/test_execution_flag_detection_downstream.py"),
        ),
        "tests/hermes_cli/test_setup_hermes_script.py::test_setup_hermes_script_is_valid_shell": (
            pytest.mark.skip(reason="bare 'bash' is the WSL launcher on Windows; fork copy: "
                                    "tests/hermes_cli/test_setup_hermes_script_downstream.py"),
        ),
        # match= is a regex and a Windows path is not a valid one; the fork's PR #121224 copy escapes it.
        "tests/hermes_cli/test_deleted_profile_tombstone.py::TestDeletedProfileTombstone::"
        "test_marker_less_shell_is_not_a_profile": (
            pytest.mark.skip(reason="raw Windows path in pytest.raises(match=); fork copy: "
                                    "tests/hermes_cli/test_deleted_profile_tombstone_downstream.py"),
        ),
    })
