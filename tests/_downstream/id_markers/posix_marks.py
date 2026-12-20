"""Rows whose PREMISE is POSIX -- retired by upstream ``linux_only`` marks.

The unconditional block is the fork's own ``platforms("linux")`` marks (they gate
themselves on every host); every other row is win32 only.

``_posix_only`` skips and ``_posix_xfail`` strict xfails, the WSL-premise skips, the
TCC POSIX-venv rows, and ``IMPORT_TIME_POSIX_SHIMS``. Every
row retires with the open branch ``up/win-posix-only-apis``.

One ``ROWS`` table, already host-filtered; ``hooks._merge`` concatenates the four.
The map is ``tests/_downstream/id_markers/__init__.py``.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

import pytest

from tests._downstream.id_markers.reasons import (
    __layer__,
    _POSIX_ONLY,
    _posix_only,
    _posix_xfail,
    _TCC_POSIX_VENV,
    _WIN,
    _WSL_FAKE,
)

__layer__ = "models"

_LINUX_ONLY = pytest.mark.platforms("linux")

_EVERY_HOST: dict[str, tuple[pytest.MarkDecorator, ...]] = {
    # Lane FOOTPRINT-DROP (2026-09-27): the fork's own `platforms("linux")` marks, moved
    # out of upstream's files by test id. On every host: the mark gates itself. Retires
    # with an upstream linux-only marks PR (each test pins a Linux-only behaviour).
    **{
        f"{path}::{test}": (_LINUX_ONLY,)
        for path, tests in (
            ("tests/hermes_cli/test_gateway_migrate_multiplex.py", (
                "test_unresolvable_system_unit_user_is_unknown_principal_not_directory_owner",
                "test_known_bringup_refusal_is_rejected_before_any_secondary_is_touched",
                "test_unknown_default_system_principal_blocks_the_update_hook",
                # systemd's mask (a unit symlinked to /dev/null): on Windows realpath() of a link
                # to "nul" is "<dir>\nul", never os.devnull; red on the pure upstream tip
                # e6899c8090d (lane r-sync, 2026-10-16).
                "test_update_hook_reads_a_masked_default_unit_as_an_opt_out",
            )),
            ("tests/hermes_cli/test_kanban_worktree_teardown.py", (
                "test_cleanup_proceeds_when_cwd_was_deleted",
            )),
            ("tests/hermes_cli/test_linux_desktop_entry.py", (
                "test_install_writes_entry_with_absolute_exec_and_icon",
                "test_install_prefers_themed_icon_from_hicolor",
                "test_install_icon_copy_failure_falls_back_to_absolute",
                "test_installed_entry_is_executable",
                "test_exec_falls_back_to_interpreter_module",
                "test_exec_prefixes_interpreter_for_env_shebang_python_script",
                "test_exec_leaves_shell_wrapper_launchers_alone",
                "test_exec_leaves_venv_shebang_scripts_alone",
                "test_exec_converges_from_repo_script_argv0_to_installed_wrapper",
                "test_exec_never_persists_a_bare_interpreter_command",
                "test_exec_keeps_resolver_fallback_when_no_wrapper_on_path",
                "test_exec_uses_known_wrapper_when_path_lookup_misses",
                "test_exec_never_persists_a_checkout_internal_path_hit",
                "test_exec_finds_known_wrapper_when_resolver_has_no_candidate",
                "test_exec_rejects_known_wrapper_from_another_checkout",
                "test_known_wrapper_candidates_cover_installer_layouts",
                "test_install_is_idempotent_and_skips_cache_refresh",
                "test_install_without_source_icon_uses_themed_name",
                "test_exec_falls_back_to_running_interpreter_when_probe_fails",
                "test_probe_accepts_shell_launcher_wrapper",
            )),
            ("tests/hermes_cli/test_orphan_desktop_serve_reap.py", (
                "test_reap_only_kills_ppid1_local_serves",
                "test_reap_spare_lock_owned_ssh_remote_backend_of_foreign_client",
                "test_reap_age_boundary_makes_180_second_orphan_eligible",
            )),
        )
        for test in tests
    },
}

_WINDOWS_ONLY = {
    # Lane h10-fhrest (2026-09-29): install.sh refuses a MINGW/MSYS host by design
    # ("unsupported platform ... On Windows use install.ps1"), so these bash-driven
    # cases have a POSIX premise upstream never marked.
    "tests/scripts/install/test_install_diverged_rescue_ref.py::"
    "test_install_sh_repository_stage_parks_local_commits_before_reset": (
        _posix_only("install.sh refuses MINGW/MSYS; Windows installs via install.ps1"),
    ),
    "tests/scripts/install/test_install_sh_termux_refusal.py::"
    "test_plain_linux_host_passes_platform_check": (
        _posix_only("install.sh refuses MINGW/MSYS; Windows installs via install.ps1"),
    ),
    # Lane r-reds-a (2026-10-16): the worker-log stub opens the literal "/dev/null",
    # which Windows resolves to <drive>:\dev\null (PermissionError).
    "tests/gateway/test_kanban_multiplex_served_profile_parity.py::"
    "test_worker_for_served_profile_gets_its_own_env_and_toolset_pin": (
        _posix_xfail('stubs _open_worker_log with open("/dev/null", "w"); '
                     "Windows has no /dev/null (os.devnull is nul)"),
    ),
    # Lane r-gateway (2026-10-17, owner ruling 2026-10-18): the test spins on
    # `st_ctime_ns` moving under `os.utime`; win32 st_ctime is creation time, so the
    # loop never ends (30 s cap), and `utils.file_signature` documents mtime + size there.
    # Replaces the upstream_reds xfail row (class e-ID: copy2 keeps the NTFS file id and
    # creation ctime): an xfail still ran the loop to the cap.
    "tests/tui_gateway/test_tui_gateway_server.py::"
    "test_load_cfg_raw_sees_replacement_with_pinned_mtime_and_size": (
        _posix_only("POSIX change-time premise; win32 st_ctime is creation time and "
                    "os.utime never moves it"),
    ),
    # Lane w1022a-tests (2026-10-22, FH-MAIN-IMPORTER-REDS-1021): upstream's C4 kill -9 test
    # kills its child with os.kill(pid, signal.SIGKILL) and pins returncode == -SIGKILL;
    # Windows has no signal.SIGKILL. Red alone on an idle box and on pure tag v0.22.4.
    "tests/e2e/core/compaction/test_compaction_kill9.py::"
    "test_kill9_mid_compaction_leaves_state_consistent_and_resumable": (
        _posix_only("signal.SIGKILL; the test kills its child mid-compaction with it"),
    ),
    "tests/hermes_cli/test_relaunch.py::TestRelaunch::test_calls_execvp": (
        pytest.mark.skip(reason=_POSIX_ONLY),
    ),
    "tests/tools/test_voice_mode.py::TestDetectAudioEnvironment::"
    "test_wsl_without_pulse_blocks_voice": (pytest.mark.skip(reason=_WSL_FAKE),),
    "tests/tools/test_voice_mode.py::TestWSL2PowerShellFallback::"
    "test_powershell_pipeline_preserves_real_exit_status": (
        pytest.mark.skip(reason=_WSL_FAKE),
    ),
    "tests/tools/test_voice_mode.py::TestWSL2PowerShellFallback::"
    "test_wsl2_unique_temp_filename": (pytest.mark.skip(reason=_WSL_FAKE),),
    "tests/tools/test_browser_homebrew_paths.py::TestRunBrowserCommandPathConstruction::"
    "test_subprocess_path_includes_termux_fallback_dirs": (
        _posix_only("clears the env to HOME only; Windows Path.home() needs USERPROFILE"),
    ),
    "tests/hermes_cli/test_update_system_dashboard_unit.py::"
    "test_desktop_handoffs_add_the_gateway_hint_only_when_gateways_are_blamed": (
        _posix_only("runs posix.sh in a bare `bash`, which on Windows is WSL; the live-system guard "
                    "blocks it (a v0.22.4 test, green on the pure tag only where bash is Git's)"),
    ),
    **{
        f"tests/tools/test_find_shell.py::TestFindShellPrefersUserShell::{test}": (
            _posix_only("$SHELL is read only on _find_shell's non-Windows arm"),
        )
        for test in (
            "test_returns_shell_env_when_set_and_exists",
            "test_honours_allowlisted_bash_and_dash",
        )
    },
    "tests/tools/test_code_execution.py::TestRpcTokenAuthorization::"
    "test_missing_token_rejected": (_posix_only("socket.AF_UNIX socketpair"),),
    **{
        f"tests/tools/test_local_interrupt_cleanup.py::{test}": (_posix_only("os.getpgid"),)
        for test in (
            "test_kill_process_uses_cached_pgid_if_wrapper_already_exited",
            "test_exit_cleanup_kills_foreground_command_still_running",
        )
    },
    **{
        f"tests/tools/test_local_shell_init.py::TestResolveShellInitFiles::{test}": (
            _posix_only(
                "auto-sourcing is gated on not _IS_WINDOWS, and HOME does not move ~ there"
            ),
        )
        for test in (
            "test_auto_sources_bashrc_when_present",
            "test_auto_sources_profile_when_present",
            "test_auto_sources_profile_before_bashrc",
        )
    },
    # Windows argv quoting mangles the multi-line `sh -c` script (sh:
    # "unexpected end of file"); two of them also need POSIX modes/euid.
    **{
        f"tests/tools/test_stage2_hook_api_server_keygen.py::{test}": (
            _posix_only("a multi-line `sh -c` argv does not survive Windows quoting"),
        )
        for test in (
            "test_keygen_creates_env_when_missing",
            "test_keygen_appends_to_existing_env_without_key",
            "test_keygen_never_overwrites_operator_key",
            "test_keygen_refuses_symlinked_env",
            "test_keygen_skips_when_container_env_provides_key",
            "test_keygen_env_key_with_existing_env_file_key_warns_not_clobbers",
            "test_keygen_env_key_drops_stale_empty_assignment",
            "test_keygen_readonly_env_degrades_to_warning_not_boot_abort",
            "test_keygen_warns_on_weak_container_env_key",
            "test_keygen_weak_env_key_warning_suppressed_when_env_file_key_wins",
        )
    },
    "tests/tools/test_voice_wsl_pipewire.py::test_wsl_without_forwarding_still_blocks": (
        _posix_only("WSL premise; a Windows host finds powershell.exe and degrades to a notice"),
    ),
    "tests/tools/test_process_registry.py::TestPopenLeakOnSetupFailure::"
    "test_popen_killed_when_thread_creation_fails": (_posix_only("os.getpgid"),),
    "tests/tools/test_process_registry.py::TestKillProcess::"
    "test_kill_detached_session_uses_host_pid": (
        _posix_only("pins the psutil terminate seam; Windows kills the tree via taskkill"),
    ),
    # Class X (triage-561, lane h12-fix 2026-09-29): red identically on pure upstream
    # ee5f49b943, deterministic over three fork runs.
    **{
        f"tests/tools/test_process_registry.py::TestTerminateHostPidPosix::{test}": (
            _posix_xfail("patches os.kill / os.killpg for the SIGTERM order; Windows "
                         "terminates the tree by handle, so no signal is recorded"),
        )
        for test in (
            "test_posix_terminates_parent_before_snapshot_descendants",
            "test_posix_oserror_falls_back_to_os_kill",
        )
    },
    "tests/tools/test_process_registry.py::TestSpawnRewriteCompoundBackground::"
    "test_pty_path_uses_rewritten_command": (
        _posix_xfail("the PTY branch spawns /bin/bash, which does not exist on Windows; "
                     "the pipe fallback then launches for real"),
    ),
    **{
        f"tests/gateway/test_systemd_notify.py::{test}": (
            _posix_only("no socket.AF_UNIX, so no systemd notify socket"),
        )
        for test in (
            "test_notify_uses_nonblocking_datagram_send",
            "test_watchdog_sends_ready_heartbeat_and_stopping",
        )
    },
    "tests/gateway/test_update_command.py::TestHandleUpdateCommand::"
    "test_fallback_when_no_setsid": (
        _posix_only("pins the bash -c / setsid spawn; win32 spawns the interpreter"),
    ),
    "tests/gateway/test_update_streaming.py::TestUpdateCommandGatewayFlag::"
    "test_spawns_with_gateway_flag": (
        _posix_only("reads the bash -c command string; win32 spawns an argv list"),
    ),
    # A bare "bash" argv on Windows resolves to System32's WSL bash, which reads
    # "C:\...\out.bin" as a relative name and litters the cwd with PUA-mapped files.
    # Skipped so the child never spawns; upstream fix: write from Python or hand bash
    # the POSIX spelling (runtime-queue row, h10-rtseam 2026-09-29).
    **{
        f"tests/tools/test_file_write_surrogate_roundtrip.py::{test}": (
            _posix_only("spawns a bare `bash -c`; win32 PATH order reaches WSL bash"),
        )
        for test in (
            "TestPipeStdinSurrogates::test_roundtrips_surrogateescape_bytes",
            "TestPipeStdinSurrogates::test_unencodable_surrogate_captures_error_and_closes_stdin",
            "TestPipeStdinSurrogates::test_normal_content_unchanged",
            "TestPipeStdinRemainingBranches::test_bytes_input_passes_through_untouched",
            "TestPipeStdinRemainingBranches::test_stdin_none_records_runtime_error",
        )
    },
    "tests/gateway/test_complete_path_at_filter.py::"
    "test_leading_slash_prefers_a_real_absolute_path": (
        _posix_only('"/etc" is drive-relative on Windows'),
    ),
    **{
        f"tests/hermes_cli/test_active_sessions.py::{test}": (
            _posix_xfail("pid 1 is init on POSIX; Windows has no pid 1, so it reads dead"),
        )
        for test in (
            "test_unknown_sibling_liveness_only_fences_its_own_session",
            "test_unknown_sibling_does_not_block_guarded_release_or_orphan_sweep",
        )
    },
    **{
        f"tests/hermes_cli/test_config.py::TestEnvWriteDenylist::"
        f"test_non_exec_near_misses_still_writable[{name}]": (
            _posix_xfail("env names are case-insensitive on Windows, so the "
                         "lowercase near-miss IS the denied variable"),
        )
        for name in ("git_config_parameters", "ld_preload")
    },
    "tests/hermes_cli/test_gateway_restart_loop.py::TestTerminalToolGatewayLifecycleGuard::"
    "test_non_regular_referenced_script_fails_closed": (_posix_xfail("os.mkfifo"),),
    "tests/hermes_cli/test_profiles.py::TestWrapperScript::test_creates_sh_on_posix": (
        _posix_xfail("the wrapper is mybot.bat on Windows; issue #83938"),
    ),
    "tests/hermes_cli/test_terminal_breadcrumbs.py": (_posix_xfail("os.ttyname"),),
    # Triage-561 class U4, settled on the 3.14 suite venv (lane h11-env): the Bot
    # Desktop (Xvnc + xfce, sudo install) and the freedesktop entry are Linux
    # features; each id below dies on a POSIX-only API or premise, every run.
    **{f"tests/tools/test_bot_desktop_install.py::{test}": (
        _posix_xfail("fcntl / os.geteuid / os.killpg (Linux sudo install)"),) for test in (
        "test_empty_password_cancels_without_spawning",
        "test_second_install_for_same_profile_is_refused",
        "test_claim_is_atomic_and_refuses_a_second_claim",
        "test_passwordless_sudo_runs_the_install_without_asking_for_a_password",
        "test_root_installs_without_sudo_and_without_asking",
        "test_no_sudo_binary_returns_the_host_command_instead_of_a_password_card",
        "test_timeout_finishes_the_group_when_only_the_leader_dies_on_term",
        "test_install_slot_is_held_across_processes",
    )},
    **{f"tests/tools/test_bot_desktop_runtime.py::{test}": (_posix_xfail("fcntl"),) for test in (
        "test_recorded_display_held_by_a_live_server_is_not_reused",
        "test_a_running_desktop_is_never_refused_for_the_memory_it_is_using",
        "test_a_tight_but_sufficient_start_is_logged",
        "test_a_comfortable_start_is_not_logged",
    )},
    **{f"tests/tools/test_bot_desktop_browser.py::{test}": (_posix_xfail(detail),) for test, detail in (
        ("test_pinned_profile_honours_tilde_and_resolves_relative_paths_against_hermes_home",
         "`~` expands from USERPROFILE on Windows, not the HOME the test sets"),
        ("test_unprivileged_user_under_apparmor_userns_restriction_gets_the_system_browser", "os.geteuid"),
        ("test_root_dock_browser_starts_with_the_same_sandbox_args_as_the_agents_browser", "os.geteuid"),
    )},
    "tests/tools/test_bot_desktop_resources.py::test_start_refuses_and_status_explains_when_memory_is_short": (
        _posix_xfail("the desktop is supported=False off Linux, so start never reaches the memory check"),
    ),
    **{f"tests/hermes_cli/test_linux_desktop_entry.py::{test}": (
        _posix_xfail("freedesktop entry: Exec quoting and wrapper capability are POSIX"),) for test in (
        "test_exec_skips_managed_environment_cli_without_desktop",
        "test_capability_follows_wrapper_to_its_target",
        "test_resolver_skips_incapable_primary_for_wrapper",
        "test_install_skips_write_when_exec_provably_cannot_serve_desktop",
        "test_install_leaves_existing_entry_untouched_when_exec_incapable",
        "test_install_through_wrapper_when_primary_is_incapable",
    )},
    **{node: (_posix_xfail('termios'),) for node in (
        'tests/hermes_cli/test_cli_light_mode.py::TestOsc11DrainGuard::test_late_reply_is_consumed_not_leaked',
        'tests/hermes_cli/test_cli_light_mode.py::TestOsc11DrainGuard::test_post_deadline_straggler_is_drained',
    )},
    **{node: (_posix_xfail('os.chown (s6 supervision)'),) for node in (
        'tests/hermes_cli/test_container_boot.py::test_a_named_profile_slot_is_registered_but_never_autostarted',
        'tests/hermes_cli/test_container_boot.py::test_the_retired_opt_out_cannot_boot_a_second_gateway_in_the_container[config-false]',
        'tests/hermes_cli/test_container_boot.py::test_the_retired_opt_out_cannot_boot_a_second_gateway_in_the_container[env-false-overrides-config]',
    )},
    **{node: (_posix_xfail('os.geteuid / sudo (monkeypatched in setup)'),) for node in (
        'tests/hermes_cli/test_dashboard_system_gateway_elevation.py::test_only_system_scope_lifecycle_verbs_are_spawned_under_sudo[subcommand0-False-True]',
        'tests/hermes_cli/test_dashboard_system_gateway_elevation.py::test_only_system_scope_lifecycle_verbs_are_spawned_under_sudo[subcommand1-False-True]',
        'tests/hermes_cli/test_dashboard_system_gateway_elevation.py::test_only_system_scope_lifecycle_verbs_are_spawned_under_sudo[subcommand2-False-False]',
        'tests/hermes_cli/test_dashboard_system_gateway_elevation.py::test_only_system_scope_lifecycle_verbs_are_spawned_under_sudo[subcommand3-True-False]',
        'tests/hermes_cli/test_dashboard_system_gateway_elevation.py::test_restart_without_passwordless_sudo_fails_the_request',
        'tests/hermes_cli/test_dashboard_system_gateway_elevation.py::test_targeted_nopasswd_sudoers_still_elevates',
    )},
    **{node: (_posix_xfail('asyncio.start_unix_server'),) for node in (
        'tests/hermes_cli/test_display_ws_drop_keeps_lease.py::test_only_a_clean_viewer_close_hands_the_screen_back[1006-True]',
        'tests/hermes_cli/test_display_ws_drop_keeps_lease.py::test_only_a_clean_viewer_close_hands_the_screen_back[1005-True]',
        'tests/hermes_cli/test_display_ws_drop_keeps_lease.py::test_only_a_clean_viewer_close_hands_the_screen_back[1000-False]',
        'tests/hermes_cli/test_display_ws_drop_keeps_lease.py::test_a_takeover_made_by_another_process_stops_input_within_the_refresh_interval',
        'tests/hermes_cli/test_display_ws_drop_keeps_lease.py::test_no_bridge_task_or_socket_outlives_the_bridge',
    )},
    **{node: (_posix_xfail('os.getuid (XDG runtime ownership)'),) for node in (
        'tests/hermes_cli/test_gateway_foreign_xdg_runtime.py::TestRuntimeDirIsOurs::test_true_when_owned_by_current_uid',
        'tests/hermes_cli/test_gateway_foreign_xdg_runtime.py::TestRuntimeDirIsOurs::test_false_when_owned_by_other_uid',
        'tests/hermes_cli/test_gateway_foreign_xdg_runtime.py::TestRuntimeDirIsOurs::test_false_when_missing',
        'tests/hermes_cli/test_gateway_foreign_xdg_runtime.py::TestEnsureUserSystemdEnvForeignRuntime::test_replaces_foreign_leaked_xdg_runtime_dir',
        'tests/hermes_cli/test_gateway_foreign_xdg_runtime.py::TestEnsureUserSystemdEnvForeignRuntime::test_keeps_own_xdg_runtime_dir',
        'tests/hermes_cli/test_gateway_foreign_xdg_runtime.py::TestEnsureUserSystemdEnvForeignRuntime::test_does_not_crash_when_foreign_bus_is_unreadable',
    )},
    **{node: (_posix_xfail('os.geteuid / pwd (systemd linger)'),) for node in (
        'tests/hermes_cli/test_gateway_linger.py::TestEnsureLingerEnabled::test_loginctl_failure_shows_manual_guidance',
        'tests/hermes_cli/test_gateway_linger.py::TestEnsureLingerEnabled::test_system_scope_warning_uses_system_restart',
        'tests/hermes_cli/test_gateway_linger.py::TestEnsureSystemServiceLinger::test_fresh_enable_waits_on_target_uid_and_hints_restart_only_when_running[True]',
        'tests/hermes_cli/test_gateway_linger.py::TestEnsureSystemServiceLinger::test_fresh_enable_waits_on_target_uid_and_hints_restart_only_when_running[False]',
    )},
    **{node: (_posix_xfail('os.geteuid (systemd linger)'),) for node in (
        'tests/hermes_cli/test_multiplex_host_topology_reporting.py::test_doctor_checks_host_unit_linger_under_a_served_profile[False]',
        'tests/hermes_cli/test_multiplex_host_topology_reporting.py::test_doctor_checks_host_unit_linger_under_a_served_profile[True]',
    )},
    **{node: (_posix_xfail('POSIX argv carries raw non-UTF-8 bytes; Windows argv is UTF-16'),) for node in (
        'tests/hermes_cli/test_process_identity.py::test_register_self_survives_non_utf8_argv',
    )},
    **{node: (_posix_xfail('os.geteuid'),) for node in (
        'tests/hermes_cli/test_ssh_ownership_endpoint.py::test_ssh_runtime_readonly_purelib_falls_back_to_stat',
    )},
    **{node: (_posix_xfail('chmod cannot make an NTFS directory unwritable'),) for node in (
        'tests/hermes_cli/test_update_host_obligation.py::test_unwritable_host_state_dir_still_arms_the_obligation',
    )},
    **{node: (_posix_xfail('st_uid ownership; NTFS reports uid 0 for every file'),) for node in (
        'tests/hermes_cli/test_update_venv_ownership_preflight.py::test_foreign_owned_dist_info_child_detected',
        'tests/hermes_cli/test_update_venv_ownership_preflight.py::test_foreign_owned_refuses_with_chown_hint',
    )},
    **{
    f"tests/agent/test_prompt_builder.py::{test}": (
        _posix_only("chmod(0) does not make a directory unreadable on Windows"),
    )
    for test in (
        "TestFindHermesMd::test_unreadable_cwd_is_treated_as_not_found",
        "TestCursorrulesCandidates::test_unreadable_cwd_is_treated_as_absent",
    )
    },
    # The fixture builds a POSIX venv; the one id the fork also scoped-undoes
    # (fork_marks) carries both marks -- hooks._merge concatenates.
    **{node: (_TCC_POSIX_VENV,) for node in (
        *(f"tests/hermes_cli/test_macos_tcc_anchor.py::TestEnsureTccAnchor::{test}" for test in (
            "test_install_signs_the_anchor_copy",
            "test_anchors_repair_generation_interpreter",
            "test_anchors_uv_managed_interpreter",
            "test_idempotent",
            "test_repairs_alias_symlinks_left_by_predecessor",
            "test_reanchors_after_patch_bump",
            "test_skips_homebrew_interpreter",
            "test_provisions_libpython_as_hardlink_when_present",
            "test_boot_gate_refusal_leaves_venv_untouched",
            "test_alias_failure_leaves_anchor_unmarked",
        )),
        *(f"tests/hermes_cli/test_macos_tcc_anchor.py::TestTccAnchorState::{test}" for test in (
            "test_state_active_through_unpatched_home_symlink",
            "test_state_missing_then_active",
            "test_state_skip_for_homebrew",
            "test_state_stale_after_patch_bump",
        )),
    )},
    # Lane TRIAGE (2026-09-26): the Windows-main reds of fork-hygiene-queue's
    # "25 failed in 18 files" row whose premise is POSIX.
    "tests/hermes_state/test_auto_vacuum_in_process_holder_gate.py::"
    "test_auto_vacuum_is_not_starved_by_a_retired_write_fenced_generation": (
        _posix_only("replaces state.db while a SessionDB still holds it open; Windows "
                    "refuses the rename over an open file (WinError 5)"),
    ),
    **{
        f"tests/hermes_state/test_cross_vm_fs_wal_refusal.py::TestDetectCrossVmFs::"
        f"test_only_virtiofs_and_9p_mounts_are_flagged[{param}]": (
            _posix_only("virtiofs/9p detection reads Linux /proc/self/mountinfo; "
                        "_detect_cross_vm_fs returns False off Linux by design"),
        )
        for param in ("/data/agent-True", "/mnt/host/db-True", "/mnt/my share/db-True")
    },
    **{
        f"tests/hermes_state/test_shared_session_db_registry.py::"
        f"TestMultiGenerationTeardownBarrier::{test}": (
            _posix_only("unlinks state.db under a live connection to mint a new inode; "
                        "Windows refuses to delete an open file (WinError 32)"),
        )
        for test in (
            "test_retired_drain_does_not_lift_a_pending_current_teardown",
            "test_replacement_is_not_published_before_the_last_close_settles",
        )
    },
    "tests/hermes_state/test_state_db_second_process_maintenance.py::"
    "test_holder_scan_sees_through_a_symlinked_home": (
        _posix_only("compares the holder to Popen(sys.executable).pid; a Windows venv "
                    "python.exe is a redirector, so the SQLite holder Restart Manager "
                    "names is its child (the scan itself resolves the alias)"),
    ),
    "tests/hermes_state/test_write_lock_owner_attribution.py::"
    "test_parse_proc_locks_keeps_only_write_locks_on_our_inodes_and_decodes_the_wal_write_byte": (
        _posix_only("Linux /proc/locks parsing keyed by os.makedev, which Windows lacks"),
    ),
    # Lane DROP-EXEC (2026-09-26): the Feishu adapter reverted to upstream bytes.
    **{
        f"tests/gateway/test_feishu.py::{test}": (
            _posix_only("FeishuAdapter.__init__ resolves get_hermes_home(); "
                        "patch.dict(os.environ, {}, clear=True) leaves no home on Windows"),
        )
        for test in (
            "TestAdapterBehavior::test_bot_origin_reactions_are_dropped_to_avoid_feedback_loops",
            "TestAdapterBehavior::test_build_event_handler_registers_reaction_and_card_processors",
            "TestAdapterBehavior::test_extract_audio_message_downloads_and_caches",
            "TestAdapterBehavior::test_extract_post_message_downloads_embedded_resources",
            "TestAdapterBehavior::test_extract_text_file_injects_content",
            "TestAdapterBehavior::test_extract_text_message_starting_with_slash_becomes_command",
            "TestAdapterBehavior::test_group_message_matches_bot_name_when_only_name_available",
            "TestAdapterBehavior::test_media_batch_merges_rapid_photo_messages",
            "TestAdapterBehavior::test_message_event_submits_to_adapter_loop",
            "TestAdapterBehavior::test_process_inbound_message_uses_event_sender_identity_only",
            "TestAdapterBehavior::test_reaction_on_peer_bot_message_is_not_routed",
            "TestAdapterBehavior::test_send_document_reply_uses_thread_flag",
            "TestAdapterBehavior::test_send_splits_fenced_code_blocks_into_separate_post_rows",
            "TestAdapterBehavior::test_send_uses_post_for_every_chunk_of_multi_chunk_markdown",
            "TestAdapterBehavior::test_text_batch_flushes_when_message_count_limit_is_hit",
            "TestAdapterBehavior::test_url_verification_requires_configured_verification_token",
            "TestAdapterBehavior::test_user_reaction_with_managed_emoji_is_still_routed",
            "TestAdapterBehavior::test_webhook_request_uses_same_message_dispatch_path",
            "TestDedupTTL::test_duplicate_within_ttl_is_rejected",
            "TestDedupTTL::test_persist_on_new_message_runs_off_event_loop_thread",
            "TestDeleteMessage::test_delete_message_calls_im_message_delete",
            "TestFeishuAdapterMessaging::test_connect_websocket_sets_channel_ua_tag_and_uses_owned_executor",
            "TestFeishuAdapterMessaging::test_edit_message_falls_back_to_text_when_post_update_is_rejected",
            "TestGroupMentionAtAll::test_at_all_still_requires_policy_gate",
            "TestPendingInboundQueue::test_drainer_replays_queued_events_when_loop_becomes_ready",
            "TestPendingInboundQueue::test_event_queued_when_loop_not_ready",
            "TestWebhookSecurity::test_rate_limit_resets_after_window_expires",
            "TestWebhookSecurity::test_signature_valid_passes",
            "TestWebhookSecurity::test_webhook_connect_requires_inbound_auth_secret",
            "TestWebhookSecurity::test_webhook_loads_auth_secrets_from_platform_extra",
        )
    },
    # Lane h10b-triage (2026-09-29): POSIX premises that also red in a pure-upstream
    # tree at merge-base ee5f49b943 (docs/downstream/triage-561-2026-09-29.md).
    **{
        f"tests/agent/test_file_safety_write_credentials.py::TestProfileHomeProcessHome::{test}": (
            _posix_xfail("the guard enumerates homes through the pwd module"),
        )
        for test in ("test_benign_paths_stay_writable", "test_every_home_is_guarded")
    },
    **{
        node: (_posix_xfail("asserts a POSIX owner-only mode; NTFS reports 0o666 / 0o777"),)
        for node in (
            "tests/tools/test_browser_vault.py::TestVaultHardening::test_vault_dir_is_owner_only",
            "tests/tools/test_browser_vault.py::TestVaultStore::test_file_permissions_0600",
            "tests/tools/test_memory_tool.py::TestMemoryFileLockPermissions::"
            "test_existing_loose_lock_file_is_tightened",
            "tests/tools/test_memory_tool.py::TestMemoryFileLockPermissions::"
            "test_new_lock_file_is_owner_only_under_permissive_umask",
            "tests/tools/test_stage2_hook_nous_routing_env.py::"
            "test_container_values_reach_home_and_every_profile_env",
            "tests/tools/test_stage2_hook_nous_routing_env.py::"
            "test_container_wins_over_stale_line_then_idempotent_then_removed_when_unset",
        )
    },
    "tests/hermes_cli/test_node_runtime_npm_resolution.py::"
    "test_resolve_node_runtime_npm_never_rescans_path_past_a_windows_shim": (
        _posix_xfail("a Windows npm shim is refused only on a POSIX host (its docstring)"),
    ),
    "tests/tools/test_spill_safety.py::test_refuses_dangling_symlink": (
        _posix_xfail("a dangling symlink write raises on POSIX; Windows creates the target"),
    ),
    # Upstream test files back at upstream's bytes (FH-FOOTPRINT-UPSTREAM-TEST-FILES-GO-BACK-TO-UPSTREAM-BYTES):
    # POSIX-shaped bodies; the fork's Windows-safe versions run from the named *_downstream.py siblings.
    "tests/tui_gateway/test_serve_exit_flush.py::test_ignored_sigint_leaves_terminal_commands_runnable": (
        _posix_only("os.kill(pid, SIGINT) is TerminateProcess on Windows and ends pytest; fork copy in "
                    "tests/tui_gateway/test_serve_exit_flush_downstream.py"),
    ),
    "tests/tui_gateway/test_serve_exit_flush.py::test_shutdown_mid_tool_kills_the_command_and_keeps_its_result": (
        _posix_only("waits for a `sleep` binary; fork copy in tests/tui_gateway/test_serve_exit_flush_downstream.py"),
    ),
    "tests/hermes_cli/test_win_pty_bridge.py::TestWinPtyBridgeEnv::test_cwd_is_respected": (
        _posix_only("expects an unwrapped path; ConPTY hard-wraps at 80 columns; fork copy in "
                    "tests/hermes_cli/test_win_pty_bridge_downstream.py"),
    ),
    "tests/hermes_cli/test_backup.py::TestProfileRestoration::test_import_skips_profile_dirs_without_config": (
        _posix_only("expects a suffixless wrapper; Windows writes valid.bat; fork copy in "
                    "tests/hermes_cli/test_backup_downstream.py"),
    ),
    "tests/hermes_cli/test_backup.py::TestQuickSnapshotProjectsKanban::test_board_db_copied_wal_safely": (
        _posix_only("matches a /-separated suffix; fork copy in tests/hermes_cli/test_backup_downstream.py"),
    ),
} if _WIN else {}

#: The table: every part above, merged in order (a later part's key wins), read-only.
ROWS: Mapping[str, tuple[pytest.MarkDecorator, ...]] = MappingProxyType({
    **_EVERY_HOST,
    **_WINDOWS_ONLY,
})

#: Upstream test modules that call a POSIX-only ``os`` attribute at IMPORT (a
#: ``skipif`` argument), so they cannot even collect on Windows. The fork lends
#: the attribute for that one module's import and takes it back; the tests the
#: condition guarded carry a ``_posix_only`` row. Retires with the open PR
#: branch ``up/win-posix-only-apis`` (the ``os.name != "nt" and`` form).
IMPORT_TIME_POSIX_SHIMS: dict[str, dict[str, object]] = {
    "tests/agent/test_prompt_builder.py": {"geteuid": lambda: -1},
} if _WIN else {}

#: Upstream test modules that import a POSIX-only stdlib module at TOP LEVEL
#: (``import pty`` pulls ``termios``), so their own ``platforms("posix")`` mark
#: never gets to apply on Windows: collection fails first. A collection that
#: failed on exactly that missing module is reported as a skip; any other
#: collection error still fails. Retires with the open PR branch
#: ``up/win-posix-only-apis`` (a module-level ``pytest.importorskip``).
IMPORT_TIME_POSIX_MODULES: dict[str, str] = {
    "tests/scripts/install/test_install_sh_output.py": "termios",
    "tests/hermes_cli/test_profile_rename_service.py": "pwd",
} if _WIN else {}
