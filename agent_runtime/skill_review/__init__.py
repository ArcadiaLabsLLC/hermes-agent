"""Skill changes waiting for approval: a background review's shared-skill write is held until the owner approves
it, and each review change keeps the chat and turn it came from.

The door of the fork feature ``skill-review``: upstream code, the serve's RPC methods, the plugin and every other fork
feature import only the names in ``__all__``; the modules here import one another, never this door. Its modules:

- ``review_prompts.py``: the harness agents' background skill-review prompts.
- ``review_gate.py``: the background review never writes a shared skill directly.
- ``review_pending.py``: the owner's door onto staged skill writes across the namespace's profiles.
- ``review_words.py``: the words the review modules share: the namespace's profile homes, the staged-write refusals,
  the writes a ``skill_manage`` call makes.
- ``review_changes.py``: which chat and turn a background-review skill change came from, and a skill's history.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

_LAZY_EXPORTS: dict[str, str] = {
    "approve_staged": "agent_runtime.skill_review.review_pending",
    "arm_review_prompts": "agent_runtime.skill_review.review_prompts",
    "fold_review_timing": "agent_runtime.skill_review.review_prompts:on_post_tool_call",
    "list_changes": "agent_runtime.skill_review.review_changes",
    "list_staged": "agent_runtime.skill_review.review_pending",
    "record_review_skill_change": "agent_runtime.skill_review.review_changes:on_post_tool_call",
    "reject_staged": "agent_runtime.skill_review.review_pending",
    "review_shared_skill_write": "agent_runtime.skill_review.review_gate",
    "SkillPendingError": "agent_runtime.skill_review.review_words",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
