"""Test-only mint for ``mode="free_floating"`` persona instances.

WHY THIS LIVES IN ``tests/``. ``PersonaInstanceStore.create_free_floating`` was
production-callerless — the free-floating queue verb chain that used to call it
was retired with the mission lane, and the only remaining callers were the
flow-graph / checkpoint / state-patch suites that need a pair of cheap instance
rows to point edges at. A production method whose sole callers are tests is a
method nothing proves; the mint moved here and the store method was deleted
(``docs/agent-runtime-harness/archive/duplicate-implementation-retirement.md``
Stage 4; the tombstone row lives in ``test_tombstone_registry.py``).

The fixture preserves the deleted method's contracts: same id
derivation (``persona_instance_id_for``), same identity resolution for the
canonical ``"profile_<x>"`` spelling, same idempotent adopt-or-create, same
``persona_instance.created`` event with ``{"mode": "free_floating"}``, same
"return the row read back off disk" contract.

IT REACHES STORE INTERNALS ON PURPOSE. ``PersonaInstance`` rows in
``mode="free_floating"`` have no public creation path — ``ensure_for_persona``
mints ``mode=None`` rows and ``add_instance``/``create_operator_chat`` mint
placements and operator chats. Reproducing the mode through a public API would
change what the suites are pinning, so the helper keeps the private
``_write``/``_event`` access the method had, in test code where it is honest
about being a fixture rather than a runtime capability.
"""

from __future__ import annotations

from hermes_time import now

from agent_runtime.install_roots import paths
from agent_runtime.vocabulary import AgentPersona, PersonaInstance
from agent_runtime.agents import PersonaInstanceStore, _display_name_for_template, persona_instance_id_for
from agent_runtime.vocabulary import safe_assignment_token
from agent_runtime.vocabulary import WorkerSessionState


def free_floating_identity(
    persona_or_template: AgentPersona | str,
) -> tuple[str, str, str, str | None]:
    """(persona_id, role, display_name, profile_id) for a persona or template.

    Kept in tests after the production mint lost its last caller.
    """

    if isinstance(persona_or_template, AgentPersona):
        return (
            persona_or_template.id,
            str(persona_or_template.role),
            persona_or_template.display_name,
            persona_or_template.hermes_profile,
        )
    raw = str(persona_or_template or "").strip()
    if raw.lower().startswith("profile_"):
        profile = safe_assignment_token(raw[len("profile_"):])
        persona_id = f"profile_{profile}" if profile else "profile_persona"
        return (persona_id, "profile", _display_name_for_template(profile), profile or None)
    persona_id = safe_assignment_token(raw) or "persona"
    return (persona_id, persona_id, persona_id, None)


def mint_free_floating(
    persona_or_template: AgentPersona | str,
    *,
    store: PersonaInstanceStore | None = None,
) -> PersonaInstance:
    """Create (or adopt) the canonical free-floating instance for a persona.

    Idempotent: a second call for the same persona reuses the canonical
    ``persona_instance_id_for(persona_id)`` row and only rewrites it when one of
    the identity fields actually drifted — the property
    ``test_persona_assignments.py`` pins.
    """

    store = store or PersonaInstanceStore()
    persona_id, role, display_name, profile_id = free_floating_identity(persona_or_template)
    instance_id = persona_instance_id_for(persona_id)
    try:
        instance = store.get(instance_id)
    except Exception:
        instance = PersonaInstance(
            id=instance_id,
            persona_id=persona_id,
            role=role,
            display_name=display_name,
            profile_id=profile_id,
            runtime_root=str(paths.store_root()),
            state=WorkerSessionState.IDLE,
            mode="free_floating",
            updated_at=now(),
        )
        store._write(instance)
        store._event("persona_instance.created", instance, {"mode": "free_floating"})
        return store.get(instance_id)
    changed = False
    for attr, value in {
        "persona_id": persona_id,
        "role": role,
        "display_name": display_name,
        "profile_id": profile_id,
        "runtime_root": str(paths.store_root()),
        "mode": "free_floating",
    }.items():
        if getattr(instance, attr) != value:
            setattr(instance, attr, value)
            changed = True
    if changed:
        instance.updated_at = now()
        store._write(instance)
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
        profile_id=None,
        runtime_root=str(paths.store_root()),
        state=WorkerSessionState.IDLE,
        mode="configured",
        workspace_id=workspace_id,
        updated_at=now(),
    )
    store._write(instance)
    return store.get(instance.id)


def mint_hidden_copy(
    persona: AgentPersona, *, store: PersonaInstanceStore | None = None, held: bool = True, **fields
) -> PersonaInstance:
    """An agent's OLD hidden copy ``personainst_<persona>``, as ``ensure_for_persona`` minted it.

    RT-HERMES-STOPS-MAKING-A-HIDDEN-COPY-OF-EVERY-AGENT deleted that mint: nothing in production makes this
    row any more. Tests that need "an existing instance of this persona" (or the legacy row a namespace
    made before the change) seed it here. By default it is HELD as the migration leaves such a row
    (stamped ``adopted_from_global``, in no workspace: machine-local, never advertised), the state every
    surviving hidden copy is in after a serve boot; ``held=False`` seeds the unstamped pre-migration row
    the migration (``persona_instance_adoption``) settles.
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
        profile_id=persona.hermes_profile,
        runtime_root=str(paths.store_root()),
        state=WorkerSessionState.IDLE,
        updated_at=now(),
        **({"adopted_from_global": "2026-11-21"} if held else {}),
        **fields,
    )
    store._write(instance)
    store._event("persona_instance.created", instance, {})
    return store.get(instance_id)
