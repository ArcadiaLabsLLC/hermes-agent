"""What a realm's copy may say of the publisher's other realms: nothing (security).

An agent, a persona or a workspace may use a skill of another realm its person is in. The pointer
(``realm/<realm>/<skill>``) names that realm, so it stays on this computer: :func:`without_other_realms` takes it out
of every record a publish ships and of both sides of every compare (an older build may have published one), and
:func:`keep_other_realms_skills` puts it back when a pull writes the realm's list over the person's own.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from agent_runtime.vocabulary import SkillPointerError, parse_skill_pointer

__layer__ = "stores"
__all__ = ["instance_for_realm", "keep_other_realms_skills", "without_other_realms"]


def _other_realm(value: Any, realm_id: str) -> str | None:
    """The realm ``value`` points into when it is a skill pointer of a realm other than ``realm_id``."""

    try:
        named = parse_skill_pointer(value).realm_id if isinstance(value, str) else None
    except SkillPointerError:
        return None
    return named if named != realm_id else None


def without_other_realms(value: Any, realm_id: str) -> Any:
    """``value`` (a record's plain JSON shape) less every skill pointer into another realm, whichever field holds it.
    A field left empty by that goes too, as the projections leave out an empty one."""

    # MUTATION: answer ``value`` at once and test_a_publish_names_no_other_realm_and_the_person_keeps_the_skill reddens.
    if isinstance(value, list):
        return [without_other_realms(item, realm_id) for item in value if _other_realm(item, realm_id) is None]
    if not isinstance(value, dict):
        return value
    kept = {}
    for key, item in value.items():
        shared = without_other_realms(item, realm_id)
        if _other_realm(item, realm_id) is None and (shared or not item):
            kept[key] = shared
    return kept


def instance_for_realm(body: Any, realm_id: str) -> Any:
    """An agent's projected body as ``realm_id``'s copy may hold it: no skill of another realm, and never another realm
    as the agent's own (it may have been made before its workspace moved)."""

    shared = without_other_realms(body, realm_id)
    if isinstance(shared, dict) and "realm_id" in shared:
        # MUTATION: leave it as stored and test_a_publish_names_no_other_realm_and_the_person_keeps_the_skill reddens.
        shared["realm_id"] = realm_id
    return shared


def keep_other_realms_skills(incoming: list[str] | None, mine: Iterable[str] | None, realm_id: str) -> list[str] | None:
    """The realm's skill list as a pull writes it here: ``incoming`` and the pointers of ``mine`` into the other realms
    this computer holds. A pointer into a realm it does not hold came from an older publish and goes."""

    from agent_runtime.store import RealmStore

    others = [(item, _other_realm(item, realm_id)) for item in mine or ()]
    if not any(realm for _item, realm in others):
        return incoming
    held = {realm.id for realm in RealmStore().list_all()}
    kept = [item for item, realm in others if realm in held]
    return [*(incoming or ()), *kept] if kept else incoming
