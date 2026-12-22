"""``plugins/eternia-harness``'s door: every runtime name the harness plugin uses (its dashboard has its own,
``harness_dashboard.py``, at the dashboard's lower layer).

LAZY (:func:`agent_runtime.vocabulary.lazy_doors.lazy_door`): the plugin imports from here inside its setup,
render and hook bodies, and a name's module is imported only when that name is read, so loading the
plugin still costs nothing until its own command is built or a hook runs. A name is read at CALL time,
so a test that replaces the runtime function on its own module is what the hook calls. Published in
``hermes_cli/data/plugin_api_fork.json``. The fork-only modules that sit in upstream packages
(``hermes_cli.harness_*``, ``hermes_cli.fork_install``'s postinstall handler and flags,
``agent_runtime.chat_tools.downstream_schema``) and the upstream names the plugin reads (
``tools.skills_tool.check_skills_requirements``, ``terminal_backends.terminal_scope.terminal_env``) are reached here,
in fork core, so no plugin file names them.
"""

from __future__ import annotations

from agent_runtime.vocabulary import lazy_door

__layer__ = "wiring"

#: door name -> ``"<module>"`` (same name there) or ``"<module>:<attr>"``.
DOOR: dict[str, str] = {
    # CLI: the harness verb and postinstall (fork-only modules in upstream packages)
    "setup_harness_parser": "hermes_cli.harness_parts.entry",
    "add_postinstall_arguments": "hermes_cli.fork_postinstall",
    "cmd_postinstall": "hermes_cli.fork_postinstall",
    "install_harness_globals": "hermes_cli.harness_parts.start_time_setup",
    # system-prompt sections
    "WORK_SUBMIT_TOOLS": "agent_runtime.chat_turn",
    "TOOL_DESCRIBE_GUIDANCE": "agent_runtime.chat_turn",
    "SHELL_TOOL_PREFERENCE_GUIDANCE": "agent_runtime.chat_turn",
    "CLARIFY_CHOICES_GUIDANCE": "agent_runtime.chat_turn",
    "SKILL_MANAGE_CONFIRM_GUIDANCE": "agent_runtime.chat_turn",
    "DELEGATION_HANDOFF_GUIDANCE": "agent_runtime.chat_turn",
    "DELEGATION_HANDOFF_WORK_CLAUSE": "agent_runtime.chat_turn",
    "WINDOWS_NATIVE_TOOLING_HINT": "agent_runtime.chat_turn",
    "rewrite_request_safety_sentence": "agent_runtime.chat_turn",
    "app_function_guidance_lines": "agent_runtime.chat_tools",
    "offered_to_bound_link": "agent_runtime.chat_tools",
    "settle_lost_automation": "agent_runtime.chat_turn",
    "hold_connections_to_their_account": "agent_runtime.chats",
    "fall_back_as_the_install": "agent_runtime.agents",
    "mask_settled_inputs": "agent_runtime.chats",
    "tell_chat_moves": "agent_runtime.chats",
    "quicken_owner_start": "agent_runtime.serve",
    "learn_eternias_model_picks": "agent_runtime.chat_verbs",
    "leave_remote_writes_to_the_owners_answer": "agent_runtime.chat_turn",
    "hold_other_shells": "agent_runtime.chat_tools",
    "AuthorityAnswerers": "agent_runtime.chat_tools",
    "let_go_of_chat": "agent_runtime.agents",
    "profile_agent": "agent_runtime.agents",
    "readable_chats_rpc": "agent_runtime.chats",
    "adopt_legacy_chats_rpc": "agent_runtime.chats",
    "waited_messages_rpc": "agent_runtime.chats",
    "waited_shown_rpc": "agent_runtime.chats",
    "archived_chats_rpc": "agent_runtime.chats",
    "move_chat_rpc": "agent_runtime.chats",
    "stamp_chat_owner": "agent_runtime.chats",
    "lent_local_model": "agent_runtime.serve",
    "lent_turn_token": "agent_runtime.serve",
    "SAFETY_BLOCK_GUIDANCE": "agent_runtime.chat_tools",
    "classify_terminal_block": "agent_runtime.chat_tools",
    "windows_timeout_result": "agent_runtime.chat_tools",
    "terminal_env": "terminal_backends.terminal_scope",
    # tools
    "skill_search": "agent_runtime.skills",
    "check_skills_requirements": "tools.skills_tool",
    "SCHEDULE_MANAGE_SCHEMA": "agent_runtime.work_schedules",
    "SCHEDULE_TOOLSET": "agent_runtime.work_schedules",
    "handle_schedule_manage": "agent_runtime.work_schedules",
    "WORK_ROW_SCHEMA": "agent_runtime.work",
    "WORK_ROW_TOOL": "agent_runtime.work",
    "handle_work_row": "agent_runtime.work",
    "runs_here": "agent_runtime.install_roots",
    # request / turn hooks
    "route_persona_cache": "agent_runtime.providers",
    "drop_blocked_request_tools": "agent_runtime.chat_tools",
    "reprune_turn_agent": "agent_runtime.chat_tools",
    "blocked_tools_for": "agent_runtime.chat_tools",
    "blocked_call_message": "agent_runtime.chat_tools",
    "brief_request_tools": "agent_runtime.chat_tools",
    "capture_final_request_tools": "agent_runtime.chat_turn",
    "current_persona_turn_agent": "agent_runtime.vocabulary",
    "settle_turn_tool_form": "agent_runtime.chat_tools",
    "arm_review_prompts": "agent_runtime.skill_review",
    "fold_review_timing": "agent_runtime.skill_review",
    "fold_turn_outcome": "agent_runtime.chat_turn:on_post_tool_call",
    "generated_tree_write_refusal": "agent_runtime.chat_tools",
    "generated_tree_read_result": "agent_runtime.chat_tools",
    "flutter_build_refusal": "agent_runtime.chat_tools",
    "spawn_pause_refusal": "agent_runtime.agents",
    "remote_turn_approval": "agent_runtime.public_access",
    "gate_tool_call": "agent_runtime.lens",
    "finish_tool_call": "agent_runtime.lens",
    "lent_lens_turn": "agent_runtime.lens",
    "agent_skill_write_refusal": "agent_runtime.skill_review",
    "namespace_config_write_refusal": "agent_runtime.install_roots",
    "attribute_commits": "agent_runtime.chat_turn",
    "default_background_notify": "agent_runtime.chat_turn",
    "remember_stream_agent": "agent_runtime.observability",
    "install_stream_observers": "agent_runtime.observability",
    "on_stream_delta": "agent_runtime.observability",
    "time_provider_dispatch": "agent_runtime.observability",
    "transform_skill_view_result": "agent_runtime.skills",
    "on_post_api_request": "agent_runtime.chat_turn",
    "classify_challenge_refusal": "agent_runtime.providers",
    "request_effort": "agent_runtime.providers",
    "keep_turn_capture": "agent_runtime.console",
    "open_chat": "agent_runtime.chats",
    "recorded_chat_head_home": "agent_runtime.chats",
    "SuggestionSettings": "agent_runtime.console",
    "suggestion_failure_reason": "agent_runtime.console",
    "keep_owner_capture": "agent_runtime.chat_turn",
    "note_plan_call": "agent_runtime.chat_turn",
    "request_suggestion": "agent_runtime.chat_turn",
    # the chat's turn facts and live extras on the session authority's stream
    "read_turn_facts": "agent_runtime.chat_turn",
    "price_turn_usage": "agent_runtime.chat_turn",
    "mark_compacted_rows": "agent_runtime.chats",
    "forget_turn_facts": "agent_runtime.chat_turn",
    "add_turn_text": "agent_runtime.chat_turn",
    "SubmissionLends": "agent_runtime.chat_turn",
    "require_loadable_turn_skills": "agent_runtime.chats",
    "course_grant": "agent_runtime.course",
    "tool_extra": "agent_runtime.chat_turn",
    "redact_persona_chat_text": "agent_runtime.chat_turn",
    "open_spoken_turn": "agent_runtime.speech",
    "hear_spoken_delta": "agent_runtime.speech",
    "finish_spoken_turn": "agent_runtime.speech",
    # what the session owner tells the serve: a chat's turns and open prompts
    "owner_turn_started": "agent_runtime.chats",
    "side_run_refusal": "agent_runtime.chat_turn",
    "profile_personas": "agent_runtime.agents",
    "owner_turn_ended": "agent_runtime.chats",
    "owner_prompt_opened": "agent_runtime.chats",
    "owner_prompt_settled": "agent_runtime.chats",
    # what the serve asks the session owner of a running turn's tool calls
    "running_turns_rpc": "agent_runtime.chat_turn",
    "stop_call_rpc": "agent_runtime.chat_turn",
    "background_call_rpc": "agent_runtime.chat_turn",
    "export_after_owner_turn": "agent_runtime.shared_chats",
    # registration
    "register_summary_tasks": "agent_runtime.console",
    "arm_summary_usage": "agent_runtime.chat_turn",
    "compress_local_chats_on_a_lent_model": "agent_runtime.chat_turn",
}

__all__ = sorted(DOOR)
__getattr__ = lazy_door(__name__, DOOR)
