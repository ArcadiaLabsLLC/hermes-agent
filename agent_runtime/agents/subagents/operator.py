"""The delegation defaults of a conversation's agent, for whoever may read the conversation."""
from pathlib import Path

from agent_runtime.agents.identity.roster import ensure_persisted_personas
from agent_runtime.chats import OperatorConversationRefused, inspection_identity, operator_session_read
from agent_runtime.install_roots import resolve_persona_profile
from agent_runtime.runtime_config import load_agent_runtime_config
from agent_runtime.subagents import inspect_settings
from agent_runtime.upstream_doors import session_store_path

__layer__ = "lanes"


def _subagent_profile_binding(instance):
    # The instance's persona from this feature's own roster; the console's inspection reads the same
    # roster, and the agent code never reaches up into the console for it.
    persona = next((row for row in ensure_persisted_personas(load_agent_runtime_config())
                    if row.id == instance.persona_id), None)
    if persona is None:
        raise OperatorConversationRefused("agent_unavailable")
    binding = resolve_persona_profile(persona)
    if binding.readiness != "ready":
        raise OperatorConversationRefused("profile_unavailable")
    return binding


def _operator_owner(params, instance, session):
    """(binding, home, identity, owner) of the exact operator conversation."""
    binding = _subagent_profile_binding(instance)
    # An inherited profile is pinned to the conversation's recorded head,
    # not whichever profile a different turn temporarily exports to os.environ.
    home = (binding.profile_home or session.scope.head_home).resolve()
    identity = inspection_identity(params, session.owner)
    owner = (tuple(sorted(identity.items())), str(home), str(Path(session_store_path(session.db)).resolve()))
    return binding, home, identity, owner


def inspect_operator(operation: str, params: dict) -> dict:
    """The delegation defaults of the agent that owns the conversation, read or set."""

    with operator_session_read(params) as (instance, session):
        _binding, home, identity, owner = _operator_owner(params, instance, session)
        return {**identity, **inspect_settings(operation, params, owner=owner, home=home)}
