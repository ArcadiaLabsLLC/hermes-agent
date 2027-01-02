"""The small parts an owner's first turn loads one by one, each where it is first used.

Together a hundred files: a seventh of a second of the first message on a warm disk, and far more where a virus scanner looks at
each file that is opened for the first time. ``owner_start`` loads them with the large ones, in the quiet after the chats are open.
One that a later version uses first is loaded by the turn itself, as before; a system trace of
a first message shows what is missing.
"""

from __future__ import annotations

__layer__ = "lanes"
__all__ = ["SMALL_PARTS"]

_PARTS = {
    "unittest": "mock",  # upstream asks of each client whether it is a test's
    "gateway": (
        "session_display session_managed_worker session_setting_commands session_mutation_policy "
        "session_queue_batch session_completion_notes session_operator session_moa_turn run_heartbeat_acceptance "
        "session_context_refs message_timestamps run_turn_runner_clarify_delivery local_viewer_events "
        "local_desktop_ui run_media_append session_secret_prompt session_sudo_prompt session_vault_prompt "
        "session_bot_outcome run_turn_runner_approval_transport active_lease_io run_turn_final_reconcile"),
    "agent": (
        "managed_worker reply_delivery estop vault_backends prompt_suggestion notification_presentation "
        "plugin_session_fork aux_accounting relay_cwd interrupt_scope turn_facade_lease turn_liveness "
        "periodic_scheduler turn_tool_tally turn_observer_lifecycle bot_chain agent_runtime_credentials "
        "fallback_notice agent_runtime_helpers_dead_connections agent_init_plugin_deps side_question_lease "
        "side_question_request system_prompt tool_snapshot user_device_prompt anthropic_thinking_replay "
        "codex_service_tiers plugin_stream_hooks chat_completion_helpers_tool_calls chat_completion_helpers_relay "
        "relay_llm rate_limit_tracker kanban_stop persisted_turn_receipt reactions image_replay auxiliary_hooks"),
    "agent_runtime.turn_run": "authority_text operator_turn_conversation side_runs persona_turn_binding",
    "hermes_cli.observability": "shared_metrics_events shared_metrics_send_config",
    "approval": "yolo",
    "agent_runtime.chat_binding": "current_chat chat_bind chat_heads persona_chat_durability",
    "agent_runtime.agents": "instance_write_spans",
    "agent_runtime.agent_lifecycle": "staff",
    "agent_runtime.store": "correlation_ids",
    "agent_runtime.agents.identity": "edit_preimage",
    "agent.vault_backends": "base unlock",
    "agent_runtime.upstream_doors": "steering agent_loop",
    "agent_runtime.turn_run.profile_runner": "mcp_lane",
    "agent_runtime.workspaces.slots": "workspace_slot_overlay slot_worktrees",
    "agent_runtime.turn_context": "surface_prompt_note",
    "agent_runtime.chat_settings": "standing_rule chat_facts",
    "agent_runtime.workspace_checkpoints": "turn_checkpoints",
    "agent_runtime.chat_turn.record": "turn_outcome usage_ledger",
    "agent_runtime.providers": "billed_lane effort",
    "agent_runtime.chats.sessions": "native_persistence",
    "bots": "roster_probe dm_delivery",
    "bots.desktop": "lease runtime sandbox_host",
    "terminal_backends": "streams",
    "hermes_cli": "plugin_session build_info",
    "agent_runtime.tool_guards": "terminal_block_class",
    "tools": "message_agent_tool process_registry_wait_policy",
    "agent_runtime.serve.lifecycle": "account_left",
    "agent_runtime.speech": "spoken_turn spoken_reply",
    "speech.synthesis": "text_normalize",
    "agent_runtime": "skill_review",
    "agent_runtime.skill_review": "review_prompts",
    "agent_runtime.observability": "conversation",
    "gateway.platforms": "docker_media_paths",
}
SMALL_PARTS = tuple(f"{package}.{name}" for package, names in _PARTS.items() for name in names.split())
