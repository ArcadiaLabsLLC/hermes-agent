"""Keeps what a person set on one chat: its models, speed, approvals, goal and standing rule, what it begins with, and
the skills waiting for its next turn.

The door of the fork feature ``chat-settings``: upstream code, the serve's RPC methods and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door. Its modules:

- ``agents_own_model``: puts the model and thinking level of a chat's agent copy above its profile's.
- ``approval_summary``: tells in one plain sentence what a step that waits for a person does, by rule.
- ``chat_beginning``: keeps what a chat begins with (story, opening, lore), said once before anybody writes in it, puts
  the opening in the chat and says whether a chat is a story.
- ``chat_facts``: reads, compares, saves and announces any small value kept on a chat with a revision.
- ``chat_goal``: the goal door: upstream's ``GoalManager`` on a persona chat root.
- ``chat_limits``: gives a branch the level and the approvals of the chat it came from.
- ``chat_model_override``: which characters a provider or model name may hold.
- ``persona_chat_session``: chooses a persona chat's model from its row: its override, the effective model, the native
  history tip.
- ``queue_skill``: checks the skills asked for and queues them to load on the chat's next turn only.
- ``scene``: keeps what is around the agent now, a part for each who writes one.
- ``setup``: keeps how the chat remembers and which narrators it has.
- ``session_model_catalog``: lists the provider-owned model choices, and their usage, for native conversation clients.
- ``session_control_store``: stores a conversation's settings apart from the native session metadata.
- ``session_controls``: decides a conversation's approval and speed policy (pending approvals, expiry, speed options)
  and tells its listeners of a raised approval.
- ``standing_rule``: stores a chat's standing rule (owner-written guidance), reads it and binds it onto each turn's
  model requests.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

# name -> module owning it: the single source of truth for __all__ and __getattr__.
_LAZY_EXPORTS: dict[str, str] = {
    "chat_profile_config": "agent_runtime.chat_settings.agents_own_model",
    "unstored_chat_config": "agent_runtime.chat_settings.agents_own_model",
    "reading_chat": "agent_runtime.chat_settings.persona_chat_session",
    "prompt_extra": "agent_runtime.chat_settings.approval_summary",
    "waiting_prompt_extras": "agent_runtime.chat_settings.session_controls",
    "add_approval_raised_listener": "agent_runtime.chat_settings.session_controls",
    "apply_session_speed": "agent_runtime.chat_settings.session_controls",
    "APPROVAL_CHOICES": "agent_runtime.chat_settings.session_controls",
    "approval_row": "agent_runtime.chat_settings.session_controls",
    "begin_chat": "agent_runtime.chat_settings.chat_beginning",
    "bind_standing_rule": "agent_runtime.chat_settings.standing_rule",
    "BRANCH_LEAVES_BEHIND": "agent_runtime.chat_settings.chat_facts",
    "chat_scene": "agent_runtime.chat_settings.scene",
    "chat_setup": "agent_runtime.chat_settings.setup",
    "chat_standing_rule": "agent_runtime.chat_settings.standing_rule",
    "choices": "agent_runtime.chat_settings.session_model_catalog",
    "dispatched_person_wait_seconds": "agent_runtime.chat_settings.session_controls",
    "inventory_provider": "agent_runtime.chat_settings.session_model_catalog",
    "model_key": "agent_runtime.chat_settings.session_model_catalog",
    "pending_session_approvals": "agent_runtime.chat_settings.session_controls",
    "provider_id": "agent_runtime.chat_settings.session_model_catalog",
    "provider_usage": "agent_runtime.chat_settings.session_model_catalog",
    "queue_skill": "agent_runtime.chat_settings.queue_skill",
    "rejected_chat_skills": "agent_runtime.chat_settings.queue_skill",
    "require_loadable_turn_skills": "agent_runtime.chat_settings.queue_skill",
    "resolved_session_controls": "agent_runtime.chat_settings.session_controls",
    "session_approval_scope": "agent_runtime.chat_settings.session_controls",
    "session_controls": "agent_runtime.chat_settings.session_controls",
    "session_model_facts": "agent_runtime.chat_settings.session_model_catalog",
    "SessionControlStore": "agent_runtime.chat_settings.session_control_store",
    "set_chat_scene": "agent_runtime.chat_settings.scene",
    "set_chat_setup": "agent_runtime.chat_settings.setup",
    "set_chat_standing_rule": "agent_runtime.chat_settings.standing_rule",
    "skills_refusal": "agent_runtime.chat_settings.queue_skill",
    "speed_options": "agent_runtime.chat_settings.session_controls",
    "take_limits_along": "agent_runtime.chat_settings.chat_limits",
    "STANDING_RULE_CONFIG_KEY": "agent_runtime.chat_settings.standing_rule",
    "turn_approval_policy": "agent_runtime.chat_settings.session_controls",
    "apply_chat_model_override": "agent_runtime.chat_settings.persona_chat_session",
    "chat_goal": "agent_runtime.chat_settings.chat_goal",
    "CHAT_MODEL_OVERRIDE_CONFIG_KEY": "agent_runtime.chat_settings.persona_chat_session",
    "chat_model_override_from_config": "agent_runtime.chat_settings.persona_chat_session",
    "chat_session_model_config": "agent_runtime.chat_settings.persona_chat_session",
    "execute": "agent_runtime.chat_settings.chat_goal",
    "GoalOp": "agent_runtime.chat_settings.chat_goal",
    "in_a_story": "agent_runtime.chat_settings.chat_beginning",
    "ONLY_AN_OPENING": "agent_runtime.chat_settings.chat_beginning",
    "sends_saved_notes": "agent_runtime.chat_settings.chat_beginning",
    "log_model_selection": "agent_runtime.chat_settings.persona_chat_session",
    "MACHINES_KINDS": "agent_runtime.chat_settings.chat_beginning",
    "MAX_PASSES": "agent_runtime.chat_settings.chat_goal",
    "next_turn_model_selection": "agent_runtime.chat_settings.persona_chat_session",
    "persona_chat_native_history": "agent_runtime.chat_settings.persona_chat_session",
    "persona_chat_session": "agent_runtime.chat_settings.persona_chat_session",
    "safe_chat_model_override_value": "agent_runtime.chat_settings.chat_model_override",
    "stored_reasoning_effort": "agent_runtime.chat_settings.persona_chat_session",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
