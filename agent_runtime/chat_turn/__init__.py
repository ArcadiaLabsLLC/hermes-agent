"""What one reply from an agent is given, allowed and limited to, and what it left behind. Upstream's session owner runs
the reply; it asks here for our rules.

The door of the fork feature ``chat-turn``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. Its part folders:

- ``engine/``: the turn itself: what an agent is given and allowed for one reply (``authority_*``, which upstream's
  session owner asks), its budgets, and its live state.
- ``locations``: Names where a chat keeps its scratch folder under the store root.
- ``record/``: what a turn left behind (cost, outcome, visibility, usage, tool history and patch artifacts).

The surface is served lazily (PEP 562, ``lazy_door``): the modules here import upstream code and other features'
doors, so eager submodule imports would close an import cycle; the door loads nothing until a name is read.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "AuthorityClient": "agent_runtime.chat_turn.engine.authority_client",
    "FILE_TOOL_OPS": "agent_runtime.chat_turn.record.turn_outcome",
    "submit_alone": "agent_runtime.chat_turn.engine.authority_client",
    "arm_summary_usage": "agent_runtime.chat_turn.record.summary_call_usage",
    "chat_folder": "agent_runtime.chat_turn.locations",
    "CHAT_FOLDERS_DIRNAME": "agent_runtime.chat_turn.locations",
    "redact_persona_chat_text": "agent_runtime.chat_turn.engine.chat_text",
    "todo_state_items": "agent_runtime.chat_turn.record.plan_fields",
    "apply_run_context_child_env": "agent_runtime.chat_turn.engine.run_context",
    "armed_budget": "agent_runtime.chat_turn.record.turn_token_budget",
    "armed_turn_budget": "agent_runtime.chat_turn.record.turn_token_budget",
    "attended_override": "agent_runtime.chat_turn.engine.turn_attendance",
    "no_person_sends": "agent_runtime.chat_turn.engine.turn_attendance",
    "turn_starter": "agent_runtime.chat_turn.engine.turn_attendance",
    "keep_answers_where_they_were_given": "agent_runtime.chat_turn.engine.standing_answers",
    "leave_remote_writes_to_the_owners_answer": "agent_runtime.chat_turn.engine.turn_attendance",
    "bind_turn_outcome": "agent_runtime.chat_turn.record.turn_outcome",
    "bind_usage_ledger": "agent_runtime.chat_turn.record.usage_ledger",
    "bound_runtime_root": "agent_runtime.chat_turn.engine.run_context",
    "call_settings": "agent_runtime.chat_turn.engine.voice_call_rules",
    "chat_folder_path_for": "agent_runtime.chat_turn.engine.mission_chat_workdir",
    "chat_goal": "agent_runtime.chat_turn.engine.chat_goal",
    "ChatErrorKind": "agent_runtime.chat_turn.engine.mission_chat_outcome",
    "checkpoint_reserve_seconds": "agent_runtime.chat_turn.engine.turn_budget",
    "CHECKPOINT_TRIGGER_TIMER": "agent_runtime.chat_turn.engine.turn_budget",
    "CHECKPOINT_TRIGGER_TOOL_GATE": "agent_runtime.chat_turn.engine.turn_budget",
    "open_clarify_tickets": "agent_runtime.chat_turn.engine.clarify_waiting",
    "classify_command": "agent_runtime.chat_turn.record.turn_outcome",
    "classify_turn_visibility": "agent_runtime.chat_turn.record.turn_visibility",
    "CommandKind": "agent_runtime.chat_turn.record.turn_outcome",
    "drain_iteration_budget": "agent_runtime.chat_turn.record.turn_token_budget",
    "execute": "agent_runtime.chat_turn.engine.chat_goal",
    "operator_origin": "agent_runtime.chat_turn.engine.admission_sender",
    "ExecutionState": "agent_runtime.chat_turn.engine.mission_chat_outcome",
    "GoalOp": "agent_runtime.chat_turn.engine.chat_goal",
    "interrupt_tool_call": "agent_runtime.chat_turn.engine.live_turns",
    "is_summary_request": "agent_runtime.chat_turn.record.summary_call_usage",
    "lens_turn_scope": "agent_runtime.chat_turn.engine.live_turns",
    "live_turn": "agent_runtime.chat_turn.engine.live_turns",
    "live_turn_view": "agent_runtime.chat_turn.engine.live_turns",
    "live_turns": "agent_runtime.chat_turn.engine.live_turns",
    "load_tool_turn_history": "agent_runtime.chat_turn.record.tool_turn_history",
    "MAX_PASSES": "agent_runtime.chat_turn.engine.chat_goal",
    "mission_chat_workdir": "agent_runtime.chat_turn.engine.mission_chat_workdir",
    "mission_chat_workdir_for_persona": "agent_runtime.chat_turn.engine.mission_chat_workdir",
    "MissionChatWorkdir": "agent_runtime.chat_turn.engine.mission_chat_workdir",
    "normalize_operator_message": "agent_runtime.chat_turn.engine.operator_message",
    "on_post_api_request": "agent_runtime.chat_turn.record.usage_ledger",
    "on_post_tool_call": "agent_runtime.chat_turn.record.turn_outcome_hook",
    "on_provider_call": "agent_runtime.chat_turn.record.turn_token_budget",
    "operator_text_admission": "agent_runtime.chat_turn.engine.operator_message",
    "OperatorMessageInvalid": "agent_runtime.chat_turn.engine.operator_message",
    "persisted_row_is_reply": "agent_runtime.chat_turn.record.turn_visibility",
    "persona_instance_of": "agent_runtime.chat_turn.engine.live_turns",
    "printable_reply_text": "agent_runtime.chat_turn.record.turn_visibility",
    "ProfileRunnerError": "agent_runtime.chat_turn.engine.run_errors",
    "record_usage": "agent_runtime.chat_turn.record.usage_ledger",
    "render_turn_budget_line": "agent_runtime.chat_turn.engine.turn_budget",
    "resolve_mission_chat_workdir": "agent_runtime.chat_turn.engine.mission_chat_workdir",
    "resolve_turn_wall_budget": "agent_runtime.chat_turn.engine.turn_budget",
    "RULE_VECTORS_REVISION": "agent_runtime.chat_turn.engine.voice_call_rules",
    "run_override_refusal": "agent_runtime.chat_turn.engine.mission_chat_workdir",
    "run_runtime_root_scope": "agent_runtime.chat_turn.engine.run_context",
    "turn_authority_scope": "agent_runtime.chat_turn.engine.run_context",
    "turn_submission": "agent_runtime.chat_turn.engine.run_context",
    "turn_requester": "agent_runtime.chat_turn.engine.run_context",
    "TURN_AUTHORITY_ENV": "agent_runtime.chat_turn.engine.run_context",
    "RunBudgetExceeded": "agent_runtime.chat_turn.engine.run_errors",
    "runtime_root_signal": "agent_runtime.chat_turn.engine.run_context",
    "RunWorkdirRefused": "agent_runtime.chat_turn.engine.mission_chat_workdir",
    "safe_plan_progress": "agent_runtime.chat_turn.record.plan_fields",
    "price_turn_usage": "agent_runtime.chat_turn.record.turn_usage",
    "safe_turn_usage": "agent_runtime.chat_turn.record.turn_usage",
    "turn_budget": "agent_runtime.chat_turn.engine.turn_budget",
    "turn_outcome": "agent_runtime.chat_turn.record.turn_outcome",
    "TURN_OUTCOME_MAX_TESTS": "agent_runtime.chat_turn.record.turn_outcome",
    "turn_token_budget": "agent_runtime.chat_turn.record.turn_token_budget",
    "TURN_VISIBILITY_KEY": "agent_runtime.chat_turn.record.turn_visibility",
    "TurnBudgetPhase": "agent_runtime.chat_turn.engine.turn_budget",
    "TurnTokenBudget": "agent_runtime.chat_turn.record.turn_token_budget",
    "TurnVisibility": "agent_runtime.chat_turn.record.turn_visibility",
    "TurnWallBudget": "agent_runtime.chat_turn.engine.turn_budget",
    "usage_from_body": "agent_runtime.chat_turn.record.summary_call_usage",
    "USAGE_LEDGER_MAX_ROWS": "agent_runtime.chat_turn.record.usage_ledger",
    "VERDICT_FAILED": "agent_runtime.chat_turn.record.turn_outcome",
    "VisibilityReason": "agent_runtime.chat_turn.record.turn_visibility",
    "VisibilityState": "agent_runtime.chat_turn.record.turn_visibility",
    "with_run_override": "agent_runtime.chat_turn.engine.mission_chat_workdir",
    "WORKDIR_REASON_MISSING": "agent_runtime.chat_turn.engine.mission_chat_workdir_words",
    "WORKDIR_REASON_NOT_A_DIRECTORY": "agent_runtime.chat_turn.engine.mission_chat_workdir_words",
    "WORKDIR_REASON_NOT_ABSOLUTE": "agent_runtime.chat_turn.engine.mission_chat_workdir_words",
    "WORKDIR_SOURCE_CHAT_FOLDER": "agent_runtime.chat_turn.engine.mission_chat_workdir_words",
    "WORKDIR_SOURCE_PERSONA_REPO_SCOPE": "agent_runtime.chat_turn.engine.mission_chat_workdir_words",
    "WORKDIR_SOURCE_PRIMARY_SLOT": "agent_runtime.chat_turn.engine.mission_chat_workdir_words",
    "WORKDIR_SOURCE_PROCESS_CWD": "agent_runtime.chat_turn.engine.mission_chat_workdir_words",
    "WORKDIR_SOURCE_RUN_OVERRIDE": "agent_runtime.chat_turn.engine.mission_chat_workdir_words",
    "chat_request": "agent_runtime.chat_turn.engine.turn_pipeline.chat_request",
    "emit_persona_verb_payload": "agent_runtime.chat_turn.engine.turn_pipeline.chat_request",
    "DEFAULT_MAX_RELAY_DEPTH": "agent_runtime.chat_turn.engine.relay_policy",
    "DELIVERY_BLOCK_OPENER": "agent_runtime.chat_turn.engine.relay_policy",
    "DELIVERY_ERROR_HEADER": "agent_runtime.chat_turn.engine.relay_policy",
    "DELIVERY_NOTIFY_OPENER": "agent_runtime.chat_turn.engine.relay_policy",
    "DELIVERY_QUESTION_HEADER": "agent_runtime.chat_turn.engine.relay_policy",
    "DELIVERY_REPLY_HEADER": "agent_runtime.chat_turn.engine.relay_policy",
    "evaluate_relay": "agent_runtime.chat_turn.engine.relay_policy",
    "LENT_PREFIX": "agent_runtime.chat_turn.engine.turn_attendance",
    "max_relay_depth": "agent_runtime.chat_turn.engine.relay_policy",
    "MAX_TURNS": "agent_runtime.chat_turn.engine.authority_client",
    "MIN_RELAY_BUDGET_SECONDS": "agent_runtime.chat_turn.engine.relay_policy",
    "NO_WALL_BUDGET_SECONDS": "agent_runtime.chat_turn.engine.run_errors",
    "normalize_chain": "agent_runtime.chat_turn.engine.relay_policy",
    "parse_deadline_epoch": "agent_runtime.chat_turn.engine.relay_policy",
    "parse_harness_delivery_marker": "agent_runtime.chat_turn.engine.relay_policy",
    "parse_relay_sender_marker": "agent_runtime.chat_turn.engine.relay_policy",
    "person_must_answer": "agent_runtime.chat_turn.engine.turn_attendance",
    "principal_caller": "agent_runtime.chat_turn.engine.admission_sender",
    "relay_policy": "agent_runtime.chat_turn.engine.relay_policy",
    "RelaySender": "agent_runtime.chat_turn.engine.relay_policy",
    "remaining_budget_seconds": "agent_runtime.chat_turn.engine.relay_policy",
    "REPLY_LIMIT": "agent_runtime.chat_turn.engine.relay_policy",
    "sent_by_a_person": "agent_runtime.chat_turn.engine.turn_attendance",
    "started_by_itself": "agent_runtime.chat_turn.engine.turn_attendance",
    "stopped_partial_reply": "agent_runtime.chat_turn.engine.chat_text",
    "SUBMISSION_KINDS": "agent_runtime.chat_turn.engine.turn_attendance",
    "todo_items_of": "agent_runtime.chat_turn.engine.live_turns",
    "turn_of_chat": "agent_runtime.chat_turn.engine.live_turns",
    "usage_of_calls": "agent_runtime.chat_turn.record.turn_usage",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
