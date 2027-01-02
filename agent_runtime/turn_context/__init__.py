"""Builds what the model is told for one turn: prompts, skills, folder and the Runtime Situation.

The door of the fork feature ``turn-context``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. ``hud/`` is the Runtime Situation
block. Its modules:

- ``authority_given``: What an agent is given beside the message on upstream's session authority: its instructions,
  folder, skills and Runtime Situation, composed by the one turn-context builder.
- ``hud/``: the Mission Control runtime strip (the situational HUD, capability and ambient blocks).
- ``mission_chat_prompts``: The Mission Control chat lane's system-prompt text.
- ``mission_chat_skill_preload``: The turn's skill preload: consume the queued skills, load the required and queued
  ones, wrap them in their envelope.
- ``mission_chat_slots``: The composer of a turn's context resolvers the CLI binds, one per process.
- ``mission_chat_turn_context``: Everything one mission-chat turn must KNOW, assembled in one testable place.
- ``mission_chat_turn_resolvers``: The impure seams one mission-chat turn's context is assembled through, each bound
  to its ONE authority.
- ``mission_chat_workspace_context``: The turn's workspace facts: the slots or ``--agents-file`` alias, the categories,
  the receipt and the workdir.
- ``prompt_guidance``: Stable downstream tool guidance, independent of upstream prompt layout.
- ``recalled``: The lines of past chats in a turn's requests, in a chat set to remember that way, and where the stored
  message says they came from.
- ``repo_context``: Repo labels and the repo workdir alias a turn's repo context uses.
- ``scene``: The chat's scene, a block of its own in the note, sent when it changed.
- ``surface_prompt_note``: A changed surface prompt reaches the model on its own turn (RT-SURFACE-INSTRUCTIONS-FROZEN-
  AT-A-CHATS-FIRST-TURN).
- ``turn_pieces``: The pieces a turn's note is made of, in order: the one place to add another; and what stood in a
  stored one.
- ``tool_guidance``: The harness's two system-prompt sections: a line for each tool a session has, and the Windows hint.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

# name -> module owning it: the single source of truth for __all__ and __getattr__.
_LAZY_EXPORTS: dict[str, str] = {
    "PAST_CHATS": "agent_runtime.turn_context.recalled",
    "REMEMBERED_FROM": "agent_runtime.turn_context.recalled",
    "remembered": "agent_runtime.turn_context.recalled",
    "ambient": "agent_runtime.turn_context.hud.ambient",
    "bind_turn_resolvers": "agent_runtime.turn_context.mission_chat_slots",
    "bound_turn_resolvers": "agent_runtime.turn_context.mission_chat_slots",
    "build_mission_chat_turn_context": "agent_runtime.turn_context.mission_chat_turn_context",
    "CAPABILITY_HUD_KEY": "agent_runtime.turn_context.hud.fields",
    "carry_turn_note": "agent_runtime.turn_context.authority_given",
    "CLARIFY_CHOICES_GUIDANCE": "agent_runtime.turn_context.prompt_guidance",
    "DELEGATION_HANDOFF_GUIDANCE": "agent_runtime.turn_context.prompt_guidance",
    "DELEGATION_HANDOFF_WORK_CLAUSE": "agent_runtime.turn_context.prompt_guidance",
    "drop_turn_note": "agent_runtime.turn_context.authority_given",
    "given_to_turn": "agent_runtime.turn_context.authority_given",
    "HUD_FIELDS": "agent_runtime.turn_context.hud.fields",
    "lane_workspace_for_instance": "agent_runtime.turn_context.hud.ambient",
    "LEAN_OPERATIVE_RULES": "agent_runtime.turn_context.mission_chat_prompts",
    "mission_chat_identity_prompt": "agent_runtime.turn_context.mission_chat_prompts",
    "mission_chat_operative_rules": "agent_runtime.turn_context.mission_chat_prompts",
    "mission_chat_prompts": "agent_runtime.turn_context.mission_chat_prompts",
    "mission_chat_skill_preload": "agent_runtime.turn_context.mission_chat_skill_preload",
    "mission_chat_slots": "agent_runtime.turn_context.mission_chat_slots",
    "mission_chat_soul_overlay": "agent_runtime.turn_context.mission_chat_prompts",
    "MISSION_CHAT_WORKSPACE_AGENTS_PREAMBLE": "agent_runtime.turn_context.mission_chat_prompts",
    "MissionChatTurnResolvers": "agent_runtime.turn_context.mission_chat_turn_resolvers",
    "note_in": "agent_runtime.turn_context.turn_pieces",
    "notices_of_this_turn": "agent_runtime.turn_context.authority_given",
    "own_character": "agent_runtime.turn_context.authority_given",
    "prompt_guidance": "agent_runtime.turn_context.prompt_guidance",
    "prompt_in_force": "agent_runtime.turn_context.surface_prompt_note",
    "refresh_changed_instructions": "agent_runtime.turn_context.authority_given",
    "render_capability_block": "agent_runtime.turn_context.hud.capability",
    "render_situational_hud_block": "agent_runtime.turn_context.hud.hud",
    "render_tool_guidance": "agent_runtime.turn_context.tool_guidance",
    "render_windows_tooling": "agent_runtime.turn_context.tool_guidance",
    "repo_context": "agent_runtime.turn_context.repo_context",
    "resolve_affected_repo_workdir": "agent_runtime.turn_context.repo_context",
    "resolve_situational_hud": "agent_runtime.turn_context.hud.hud",
    "rewrite_request_safety_sentence": "agent_runtime.turn_context.prompt_guidance",
    "safe_affected_repo_labels": "agent_runtime.turn_context.repo_context",
    "SAFETY_SENTENCE": "agent_runtime.turn_context.prompt_guidance",
    "SHELL_TOOL_PREFERENCE_GUIDANCE": "agent_runtime.turn_context.prompt_guidance",
    "SITUATIONAL_HUD_CAPABILITY_CAP": "agent_runtime.turn_context.hud.fields",
    "situational_hud_for_instance": "agent_runtime.turn_context.hud.ambient",
    "situational_hud_revision": "agent_runtime.turn_context.hud.fields",
    "SITUATIONAL_HUD_ROSTER_CAP": "agent_runtime.turn_context.hud.fields",
    "SKILL_MANAGE_CONFIRM_GUIDANCE": "agent_runtime.turn_context.prompt_guidance",
    "stable_hud_fields": "agent_runtime.turn_context.hud.fields",
    "TOOL_DESCRIBE_GUIDANCE": "agent_runtime.turn_context.prompt_guidance",
    "TurnGiven": "agent_runtime.turn_context.authority_given",
    "UPSTREAM_SAFETY_SENTENCE": "agent_runtime.turn_context.prompt_guidance",
    "WINDOWS_NATIVE_TOOLING_HINT": "agent_runtime.turn_context.prompt_guidance",
    "WORK_SUBMIT_TOOLS": "agent_runtime.turn_context.prompt_guidance",
    "without_tool_rules": "agent_runtime.turn_context.mission_chat_prompts",
    "workspace_content": "agent_runtime.turn_context.mission_chat_workspace_context",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
