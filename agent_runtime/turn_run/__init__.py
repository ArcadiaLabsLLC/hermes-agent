"""Runs one agent turn on upstream's engine under Eternia's rules: what it may do, its budgets, its stop and its facts.

The door of the fork feature ``turn-run``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. ``gateway/``
holds what upstream's gateway asks of a turn and ``profile_runner/`` the parts of one run. Its modules:

- ``agent_commit_attribution``: Name the agent and turn on every commit a persona turn makes (RT-AGENT-COMMIT-
  ATTRIBUTION).
- ``authority_policy``: The fork's turn policy around a persona's turn on upstream's session authority, entered by
  the one seam in ``TurnRunner.run_sync``; refuses whatever it cannot govern.
- ``authority_text``: A chat message on the session authority is words for the model, never a gateway command.
- ``authority_turn_facts``: The one facts line a turn on the session authority leaves (run budget, checkpoint,
  sender, notices), sent live as ``turn.facts`` and read back by the ``turn_facts`` RPC.
- ``background_completion``: Background-process completion policy the eternia-harness plugin applies at spawn.
- ``chat_sends``: The three chat sends (message, steer, peer chat) as checked, typed values the turn takes instead of
  raw params.
- ``gateway/``: The turn engine's native-gateway modules, out of upstream's ``tui_gateway/``.
- ``guest_turn``: the turn of somebody who writes to an agent's bot and is not its owner: a talk, with no reach.
- ``kept_facts``: Keeps what a person sets on a chat while upstream writes the model of the ending turn.
- ``local_compression``: Compressing a chat on a saved local model outside its turn (the gateway's pass before a turn,
  ``/compress``), on the model borrowed from the serve.
- ``lost_automation``: An automated message lost with its chat's owner ends without asking a person, wherever an owner
  starts.
- ``mission_chat_clarify``: Non-blocking ``clarify`` bridge for the Mission Control operator/relay lane.
- ``mission_chat_turn_inputs.py``: the typed turn inputs, resolved lane and prompt one chat turn moves through.
- ``operator_agent_build``: The one builder of an operator chat's agent: upstream's ``AIAgent`` under the operator
  lane's construction policy.
- ``operator_turn_agent``: The operator turn's agent: its callbacks, its one construction, the chat's speed and the
  chat-root binding with its compaction threshold.
- ``operator_turn_bounds``: The operator turn's declared bounds before its agent exists: the wall checkpoint and the
  MCP admission.
- ``operator_turn_conversation``: The operator turn's conversation, unbounded or under the wall (timers, person-wait
  credit, budget interrupt).
- ``operator_turn_policy``: The operator chat's turn policy, run by the serve's one turn engine (``tui_gateway``).
- ``operator_turn_runtime``: The operator chat's turn runtime on the gateway engine: what the turn policy
  (``agent_runtime.turn_run.operator_turn_policy``) reads around one turn of a Mission Control chat.
- ``operator_turn_scopes``: The operator turn's whole-run scope stack, the chat root's lock first and the run's MCP
  scope last.
- ``owner_suggestions``: Holds the session owner's own next-message suggestion after a turn to Eternia's setting, and
  answers one a person asks for.
- ``persona_runtime.py``: the persona runtime that runs one chat turn for an agent and settles it.
- ``persona_turn_binding``: The bound persona turn's wire-tool receipt: what its first dispatched request carried.
- ``profile_runner/``: The profile runner — one agent run under a profile's runtime (the package map, rule 16).
- ``ready_agent``: A new chat's agent, built before its first message through the turn's own steps.
- ``refused_call_records``: The calls Hermes refused in a chat, recorded as it refuses them and joined to its rows.
- ``run_budget``: ONE per-run budget authority — "what bounded this turn?", answered once.
- ``side_runs``: Refuses a run upstream starts beside an agent's chat, which none of the agent's rules would hold,
  and a review of a chat that may use some tools only.
- ``story_turn``: Refuses a story's agent the calls that hand words to another chat, a board or a person outside, and puts a person's line before an opening where the model is asked.
- ``submission_lends``: What Eternia lends one message's turn on the session authority, in memory only: the
  composer's skills, an app surface's added text and the course grant.
- ``talk_only``: a turn of a chat on Talk only, without what describes tools, and a chat's memory switch on every level.
- ``title_upgrade_defer``: h-title-defer: a turn's title upgrade starts at its ``request_sent``, never before
  (2026-10-06).
- ``turn_secrets``: Turn-scoped secrets held in the serve process, never in argv (RT-COURSE-TURN-SECRETS).
- ``turn_starter``: Who started a turn, a person, one of their devices or the gateway itself, off the session owner's
  records.
- ``turn_stop``: Stop on a running reply, ONE function for every door and every starter (``RT-STOP-REACHES-EVERY-
  RUNNING-REPLY-THROUGH-ONE-SEAM``).
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

# name -> module owning it: the single source of truth for __all__ and __getattr__.
_LAZY_EXPORTS: dict[str, str] = {
    "add_turn_text": "agent_runtime.turn_run.submission_lends",
    "AgentRunRequest": "agent_runtime.turn_run.profile_runner.models",
    "AnswerReceipts": "agent_runtime.turn_run.gateway.answer_receipts",
    "apply": "agent_runtime.turn_run.gateway.compute_model_selection",
    "attribute_commits": "agent_runtime.turn_run.agent_commit_attribution",
    "authority_turn": "agent_runtime.turn_run.authority_policy",
    "harness_guard_loaded": "agent_runtime.turn_run.authority_policy",
    "build_agent": "agent_runtime.turn_run.operator_agent_build",
    "capture_final_request_tools": "agent_runtime.turn_run.persona_turn_binding",
    "compress_local_chats_on_a_lent_model": "agent_runtime.turn_run.local_compression",
    "keep_facts_while_a_turn_ends": "agent_runtime.turn_run.kept_facts",
    "compute_model_selection": "agent_runtime.turn_run.gateway.compute_model_selection",
    "control": "agent_runtime.turn_run.gateway.compute_model_selection",
    "default_background_notify": "agent_runtime.turn_run.background_completion",
    "far_pictures": "agent_runtime.turn_run.authority_turn_facts",
    "forget_turn_facts": "agent_runtime.turn_run.authority_turn_facts",
    "forward": "agent_runtime.turn_run.gateway.compute_model_selection",
    "helper_ended_by_its_delegation": "agent_runtime.turn_run.turn_stop",
    "hold_title_upgrade": "agent_runtime.turn_run.title_upgrade_defer",
    "keep_cleared_interrupt_reason": "agent_runtime.turn_run.turn_stop",
    "keep_far_pictures": "agent_runtime.turn_run.authority_turn_facts",
    "keep_refused_call": "agent_runtime.turn_run.refused_call_records",
    "refused_call_codes": "agent_runtime.turn_run.refused_call_records",
    "with_refused_calls": "agent_runtime.turn_run.refused_call_records",
    "keep_owner_capture": "agent_runtime.turn_run.owner_suggestions",
    "make_agent_ready": "agent_runtime.turn_run.ready_agent",
    "MAX_CHOICES": "agent_runtime.turn_run.mission_chat_clarify",
    "mission_chat_surface_message": "agent_runtime.turn_run.persona_runtime",
    "MissionChatClarifyCapture": "agent_runtime.turn_run.mission_chat_clarify",
    "leave_question_open": "agent_runtime.turn_run.authority_turn_facts",
    "note_plan_call": "agent_runtime.turn_run.authority_turn_facts",
    "guests_reply": "agent_runtime.turn_run.guest_turn",
    "operator_turn_agent": "agent_runtime.turn_run.operator_turn_agent",
    "operator_turn_conversation": "agent_runtime.turn_run.operator_turn_conversation",
    "operator_turn_runtime": "agent_runtime.turn_run.operator_turn_runtime",
    "OperatorTurn": "agent_runtime.turn_run.operator_turn_policy",
    "OUTCOME_ROUTED": "agent_runtime.turn_run.mission_chat_clarify",
    "PeerChatSend": "agent_runtime.turn_run.chat_sends",
    "persona_runtime": "agent_runtime.turn_run.persona_runtime",
    "profile_persona_request": "agent_runtime.turn_run.persona_runtime",
    "ProfileAgentRunner": "agent_runtime.turn_run.profile_runner.runner",
    "question_asked_back": "agent_runtime.turn_run.authority_turn_facts",
    "read_turn_facts": "agent_runtime.turn_run.authority_turn_facts",
    "record_turn_facts": "agent_runtime.turn_run.authority_turn_facts",
    "refuse_an_unshipped_transport": "agent_runtime.turn_run.operator_agent_build",
    "request_suggestion": "agent_runtime.turn_run.owner_suggestions",
    "RunBudgetEnforcement": "agent_runtime.turn_run.run_budget",
    "RunBudgetKind": "agent_runtime.turn_run.run_budget",
    "RunBudgetLedger": "agent_runtime.turn_run.run_budget",
    "RunBudgetTripReason": "agent_runtime.turn_run.run_budget",
    "RUNTIME_RESOLVE_CACHE_TTL_SECONDS": "agent_runtime.turn_run.operator_turn_runtime",
    "safe_operator_output": "agent_runtime.turn_run.profile_runner.operator_redaction",
    "safe_operator_result": "agent_runtime.turn_run.profile_runner.operator_redaction",
    "session_info_scope": "agent_runtime.turn_run.gateway.session_info_scope",
    "settle_lost_automation": "agent_runtime.turn_run.lost_automation",
    "hold_reviews_to_their_chat": "agent_runtime.turn_run.side_runs",
    "side_run_refusal": "agent_runtime.turn_run.side_runs",
    "STORY_STAYS_HERE": "agent_runtime.turn_run.story_turn",
    "story_call_refusal": "agent_runtime.turn_run.story_turn",
    "put_a_person_first": "agent_runtime.turn_run.story_turn",
    "turn_in_a_story": "agent_runtime.turn_run.story_turn",
    "skip_question": "agent_runtime.turn_run.authority_turn_facts",
    "ssh_remote_cwd": "agent_runtime.turn_run.gateway.ssh_remote_cwd",
    "start_held_title_upgrade": "agent_runtime.turn_run.title_upgrade_defer",
    "stopped_by_the_person": "agent_runtime.turn_run.turn_stop",
    "SubmissionLends": "agent_runtime.turn_run.submission_lends",
    "take_as_words": "agent_runtime.turn_run.authority_text",
    "todo_plan_progress": "agent_runtime.turn_run.profile_runner.tool_payloads",
    "tool_extra": "agent_runtime.turn_run.profile_runner.tool_payloads",
    "TRACED_API_MODE": "agent_runtime.turn_run.title_upgrade_defer",
    "turn_secrets": "agent_runtime.turn_run.turn_secrets",
    "UNIT_CALLS": "agent_runtime.turn_run.run_budget",
    "UNIT_SECONDS": "agent_runtime.turn_run.run_budget",
    "UNIT_TOKENS": "agent_runtime.turn_run.run_budget",
    "WallBudgetCheckpoint": "agent_runtime.turn_run.profile_runner.budget",
    "with_commit_trailers": "agent_runtime.turn_run.agent_commit_attribution",
    "with_only_typed_marks": "agent_runtime.turn_run.authority_text",
    "workdir": "agent_runtime.turn_run.profile_runner.workdir",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
