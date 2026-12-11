"""``plugins/eternia-harness``'s door: every runtime name the harness plugin uses (its dashboard has its own,
``harness_dashboard.py``, at the dashboard's lower layer).

LAZY (:func:`agent_runtime.vocabulary.lazy_door.lazy_door`): the plugin imports from here inside its setup,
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

_PROMPT_GUIDANCE = "agent_runtime.prompt_guidance"

#: door name -> ``"<module>"`` (same name there) or ``"<module>:<attr>"``.
DOOR: dict[str, str] = {
    # CLI: the harness verb and postinstall (fork-only modules in upstream packages)
    "setup_harness_parser": "hermes_cli.harness_cli_setup",
    "add_postinstall_arguments": "hermes_cli.fork_install",
    "cmd_postinstall": "hermes_cli.fork_install",
    "install_harness_globals": "hermes_cli.harness_parts.start_time_setup",
    # system-prompt sections
    "WORK_SUBMIT_TOOLS": _PROMPT_GUIDANCE,
    "TOOL_DESCRIBE_GUIDANCE": _PROMPT_GUIDANCE,
    "SHELL_TOOL_PREFERENCE_GUIDANCE": _PROMPT_GUIDANCE,
    "CLARIFY_CHOICES_GUIDANCE": _PROMPT_GUIDANCE,
    "SKILL_MANAGE_CONFIRM_GUIDANCE": _PROMPT_GUIDANCE,
    "DELEGATION_HANDOFF_GUIDANCE": _PROMPT_GUIDANCE,
    "DELEGATION_HANDOFF_WORK_CLAUSE": _PROMPT_GUIDANCE,
    "WINDOWS_NATIVE_TOOLING_HINT": _PROMPT_GUIDANCE,
    "rewrite_request_safety_sentence": _PROMPT_GUIDANCE,
    "app_function_guidance_lines": "agent_runtime.launcher_app_functions",
    "offered_to_bound_link": "agent_runtime.launcher_app_functions",
    "SAFETY_BLOCK_GUIDANCE": "agent_runtime.chat_tools",
    "classify_terminal_block": "agent_runtime.chat_tools",
    "windows_timeout_result": "agent_runtime.chat_tools",
    "terminal_env": "terminal_backends.terminal_scope",
    # tools
    "skill_search": "agent_runtime.skills.search",
    "check_skills_requirements": "tools.skills_tool",
    "SCHEDULE_MANAGE_SCHEMA": "agent_runtime.work_store.schedule_tool",
    "SCHEDULE_TOOLSET": "agent_runtime.work_store.schedule_tool",
    "handle_schedule_manage": "agent_runtime.work_store.schedule_tool",
    "register_phone_file_tools": "agent_runtime.phone_file_tools",
    # request / turn hooks
    "route_persona_cache": "agent_runtime.providers",
    "drop_blocked_request_tools": "agent_runtime.chat_tools",
    "reprune_turn_agent": "agent_runtime.chat_tools",
    "blocked_tools_for": "agent_runtime.chat_tools",
    "blocked_call_message": "agent_runtime.chat_tools",
    "brief_request_tools": "agent_runtime.chat_tools",
    "capture_final_request_tools": "agent_runtime.persona_turn_binding",
    "current_persona_turn_agent": "agent_runtime.persona_turn_binding",
    "settle_turn_tool_form": "agent_runtime.chat_tools",
    "arm_review_prompts": "agent_runtime.skills.review_prompts",
    "fold_review_timing": "agent_runtime.skills.review_prompts:on_post_tool_call",
    "record_review_skill_change": "agent_runtime.skills.review_changes:on_post_tool_call",
    "fold_turn_outcome": "agent_runtime.turn_outcome:on_post_tool_call",
    "generated_tree_write_refusal": "agent_runtime.chat_tools",
    "generated_tree_read_result": "agent_runtime.chat_tools",
    "flutter_build_refusal": "agent_runtime.chat_tools",
    "spawn_pause_refusal": "agent_runtime.agents.subagents.spawning",
    "gate_tool_call": "agent_runtime.lens.act",
    "finish_tool_call": "agent_runtime.lens.act",
    "review_shared_skill_write": "agent_runtime.skills.review_gate",
    "namespace_config_write_refusal": "agent_runtime.install_roots",
    "attribute_commits": "agent_runtime.agent_commit_attribution",
    "default_background_notify": "agent_runtime.background_completion",
    "remember_stream_agent": "agent_runtime.observability",
    "install_stream_observers": "agent_runtime.observability",
    "time_provider_dispatch": "agent_runtime.observability",
    "transform_skill_view_result": "agent_runtime.skills",
    "on_post_api_request": "agent_runtime.usage_ledger",
    "answer_queue_status": "agent_runtime.gateway_queue_status",
    "classify_challenge_refusal": "agent_runtime.providers",
    "request_effort": "agent_runtime.providers",
    # registration
    "register_suggestion_task": "agent_runtime.console_suggestions.generation",
    "register_summary_tasks": "agent_runtime.text_summary",
    "arm_summary_usage": "agent_runtime.summary_call_usage",
}

__all__ = sorted(DOOR)
__getattr__ = lazy_door(__name__, DOOR)
