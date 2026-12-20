"""Test-only mints for persona-instance rows the suites point edges, claims and patches at.

They reach store internals on purpose (``_write``/``_event``): the public creation paths
(``add_instance``, ``create_operator_chat``) carry placement and chat side effects these suites do not
pin. ``mint_instance`` stands in for the retired ``free_floating`` mint (the mode is legacy and gone):
a profile persona gets its own channel, any other agent a placed instance.
"""

from __future__ import annotations

from hermes_time import now

from agent_runtime.install_roots import roots
from agent_runtime.vocabulary import AgentPersona, PersonaInstance, PROFILE_PERSONA_PREFIX, is_profile_persona
from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.vocabulary import display_name_for_profile, persona_instance_id_for
from agent_runtime.vocabulary import safe_assignment_token
from agent_runtime.vocabulary import WorkerSessionState


def _identity(persona_or_template: AgentPersona | str) -> tuple[str, str, str]:
    """(persona_id, role, display_name) for a persona or a raw persona id."""

    if isinstance(persona_or_template, AgentPersona):
        return persona_or_template.id, str(persona_or_template.role), persona_or_template.display_name
    persona_id = safe_assignment_token(str(persona_or_template or "").strip()) or "persona"
    if is_profile_persona(persona_id):
        return persona_id, "profile", display_name_for_profile(persona_id.removeprefix(PROFILE_PERSONA_PREFIX))
    return persona_id, persona_id, persona_id


def mint_instance(
    persona_or_template: AgentPersona | str,
    *,
    store: PersonaInstanceStore | None = None,
) -> PersonaInstance:
    """Get or create a live instance of an agent: a profile persona's own channel
    ``personainst_profile_<name>``, any other agent its placed instance ``personainst_<agent>_agent_1``
    (runtime-global, in no workspace)."""

    store = store or PersonaInstanceStore()
    persona_id, role, display_name = _identity(persona_or_template)
    channel = persona_instance_id_for(persona_id)
    instance_id = channel if is_profile_persona(persona_id) else f"{channel}_agent_1"
    try:
        return store.get(instance_id)
    except Exception:
        pass
    instance = PersonaInstance(
        id=instance_id,
        persona_id=persona_id,
        role=role,
        display_name=display_name,
        runtime_root=str(roots.store_root()),
        state=WorkerSessionState.IDLE,
        updated_at=now(),
    )
    store.write(instance)
    store.event("persona_instance.created", instance, {})
    return store.get(instance_id)


def mint_placed_instance(
    persona_id: str,
    *,
    placement: str = "agent_2",
    display_name: str | None = None,
    workspace_id: str | None = None,
    store: PersonaInstanceStore | None = None,
) -> PersonaInstance:
    """A placed (non-canonical) instance ``personainst_<persona>_<placement>`` for send tests.

    Since RT-A-SEND-TO-AN-AGENT-WITH-NO-INSTANCE-IN-REACH-IS-PLACED-OR-REFUSED a bare persona send no
    longer lands on the hidden copy ``personainst_<persona>``: it needs an instance in reach. With no
    ``workspace_id`` the row is a runtime-global placement, in reach from every scope.
    """

    store = store or PersonaInstanceStore()
    instance = PersonaInstance(
        id=f"{persona_instance_id_for(persona_id)}_{placement}",
        persona_id=persona_id,
        role=persona_id,
        display_name=display_name or persona_id,
        runtime_root=str(roots.store_root()),
        state=WorkerSessionState.IDLE,
        mode="configured",
        workspace_id=workspace_id,
        updated_at=now(),
    )
    store.write(instance)
    return store.get(instance.id)


def mint_hidden_copy(
    persona: AgentPersona, *, store: PersonaInstanceStore | None = None, held: bool = True, **fields
) -> PersonaInstance:
    """An agent's OLD hidden copy ``personainst_<persona>``, as ``ensure_for_persona`` minted it.

    A reserved channel is private even when the optional local stamp is absent.
    """

    store = store or PersonaInstanceStore()
    instance_id = persona_instance_id_for(persona.id)
    try:
        return store.get(instance_id)
    except Exception:
        pass
    instance = PersonaInstance(
        id=instance_id,
        persona_id=persona.id,
        role=str(persona.role),
        display_name=persona.display_name,
        runtime_root=str(roots.store_root()),
        state=WorkerSessionState.IDLE,
        updated_at=now(),
        **({"adopted_from_global": "2026-11-21"} if held else {}),
        **fields,
    )
    store.write(instance)
    store.event("persona_instance.created", instance, {})
    return store.get(instance_id)
