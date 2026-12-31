"""Says what a caller may do with an agent, and checks it again at the write.

The door of the fork feature ``agent-actions``: upstream code, the serve's RPC methods and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door. A write asks these checks
itself, directly; an offer made earlier never stands in for them. Its modules:

- ``actions``: which actions (open, edit, copy, delete and so on) each agent offers a caller, and the fresh check that
  authorizes one at the write.
- ``placement_check``: may this agent be placed: the place admission, whole, and the review check every edit shares.
- ``profile``: resolves the exact persona or instance an edit names and builds the editor-only view of its definition.
- ``impact``: which realms and shared profiles reference an agent, the evidence an action's offer and refusal read.
- ``agent_delete_plan``: whether an agent copy may be deleted and what goes with it, asked by the offer and by the
  delete.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

# name -> module owning it: the single source of truth for __all__ and __getattr__.
_LAZY_EXPORTS: dict[str, str] = {
    "_delete_plan": "agent_runtime.agent_actions.agent_delete_plan",
    "_realm_hold": "agent_runtime.agent_actions.agent_delete_plan",
    "action_inventory": "agent_runtime.agent_actions.actions",
    "action_target_refusal": "agent_runtime.agent_actions.actions",
    "agent_action_facts": "agent_runtime.agent_actions.actions",
    "AgentDeleteRefused": "agent_runtime.agent_actions.agent_delete_plan",
    "authorize_action_ids": "agent_runtime.agent_actions.actions",
    "authorize_placement": "agent_runtime.agent_actions.placement_check",
    "check_place": "agent_runtime.agent_actions.placement_check",
    "decision": "agent_runtime.agent_actions.placement_check",
    "definition_review": "agent_runtime.agent_actions.profile",
    "DeletePlan": "agent_runtime.agent_actions.agent_delete_plan",
    "enrich_agent_read": "agent_runtime.agent_actions.actions",
    "exact_instance": "agent_runtime.agent_actions.profile",
    "PLACE_PARAMS": "agent_runtime.agent_actions.placement_check",
    "placement_revision": "agent_runtime.agent_actions.placement_check",
    "project_agent_read": "agent_runtime.agent_actions.actions",
    "require_access": "agent_runtime.agent_actions.placement_check",
    "require_subject": "agent_runtime.agent_actions.placement_check",
    "settle_review": "agent_runtime.agent_actions.placement_check",
    "Subject": "agent_runtime.agent_actions.profile",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
