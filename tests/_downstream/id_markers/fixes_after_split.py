"""TABLE: upstream tests a recorded fork defect or fork guard gap keeps red -- retired by the fix its row names.

Owner 2026-12-19: "record them but save the fixes and reviews till after everything is split extracted and
clean behind doors". A red whose cause is a real fork defect (or a guard the fork must keep strict) gets a
queue row naming the test, and its mark here cites that row; the fixing slice deletes the mark with the row.
Split out of fork_marks.py (the downstream size ceiling: split to a layout, never add a row).
"""

from __future__ import annotations

import pytest

from tests._downstream.id_markers.reasons import _FORK_LIVE_GUARD_REAL_BACKEND

__layer__ = "models"

ROWS: dict[str, tuple[pytest.MarkDecorator, ...]] = {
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
    # Recorded 2026-12-19 (lane w1219at-hmreds), fixed after the split (owner 2026-12-19: "record them but
    # save the fixes ... till after everything is split extracted and clean behind doors"):
    # the fork's skill_view transform re-serialises the result, so upstream's dedup never sees its own
    # result as the delivered row's prefix and drops the entry.
    **{node: (pytest.mark.xfail(strict=True, reason=(
        "the fork's transform_skill_view_result (agent_runtime/skills/view_result.py) re-serialises the "
        "result, so skills_tool_dedup releases its entry; row RT-PKG-A-STAMPED-SKILL-VIEW-STILL-DEDUPS-ITS-REPEATS")),)
       for node in (
        "tests/agent/test_skill_view_dedup_after_spill.py::test_a_batch_of_skills_over_the_turn_budget_loads_every_skill_whole",
        "tests/agent/test_skill_view_dedup_after_spill.py::test_a_skill_over_the_result_budget_loads_whole_and_repeat_views_dedup",
        "tests/agent/test_skill_view_dedup_after_spill.py::test_dedup_stub_row_does_not_release_the_entry_it_points_at",
        "tests/agent/test_skill_view_dedup_after_spill.py::test_view_delivered_whole_with_a_guardrail_warning_keeps_its_entry",
    )},
    # The phone child's boot sweep imports the serve listing its bundle switches off (110dff8417 vs
    # bundled-phone.yaml since 405fc95131); recorded, fixed after the split.
    "tests/agent_runtime/test_embedded_phone_session.py::"
    "test_sign_in_and_one_chat_turn_leave_no_secret_on_disk_and_protect_the_history[phone]": (
        pytest.mark.xfail(strict=True, reason=(
            "the phone serve's boot sweep imports agent_runtime.install_roots.serve_listing, which "
            "bundled-phone.yaml switches off; row RT-PKG-THE-PHONE-SERVE-BOOTS-WITHOUT-A-MODULE-ITS-BUNDLE-SWITCHES-OFF")),
    ),
}
