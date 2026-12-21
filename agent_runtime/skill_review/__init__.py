"""Who may change a skill, and the background review's prompts: each skill is ``auto`` (an agent may update it) or
``manual`` (only the person edits it).

The door of the fork feature ``skill-review``: upstream code, the serve's RPC methods, the plugin and every other fork
feature import only the names in ``__all__``; the modules here import one another, never this door. Its modules:

- ``review_prompts.py``: the harness agents' background skill-review prompts.
- ``skill_modes.py``: each skill's edit mode, the refusal of an agent's write to a manual skill, and the mode's writer.
- ``review_words.py``: the words they share: the namespace's profile homes, the mode refusals, the writes a
  ``skill_manage`` call makes.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

_LAZY_EXPORTS: dict[str, str] = {
    "agent_skill_write_refusal": "agent_runtime.skill_review.skill_modes",
    "arm_review_prompts": "agent_runtime.skill_review.review_prompts",
    "fold_review_timing": "agent_runtime.skill_review.review_prompts:on_post_tool_call",
    "set_skill_mode": "agent_runtime.skill_review.skill_modes",
    "SkillModeError": "agent_runtime.skill_review.review_words",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
