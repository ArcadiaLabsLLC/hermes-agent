"""Belonging to a realm: adopt one, leave it, share into it (skills included), send it reviewed requests.

The door of the fork feature ``realms``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. Its part folder:

- ``membership/``: which realms you belong to, leaving one, and sharing agents and skills into one (creating, archiving
  and the default realm are workspace-admin's).

Re-keying a realm that turned local (``agent_runtime.realm_rekey``), reverting to the realm's version
(``agent_runtime.realm_revert``) and publishing a ready-made folder (``agent_runtime.realm_publishing``) are their
own features, ordered below this one; the verbs here call their doors.

Keeping a realm's clone in step is ``realm-sync`` (``agent_runtime.realm_sync``, the checked request scope included)
and each synced family's projection, pull and baseline is ``realm-families`` (``agent_runtime.realm_families``),
both ordered below this feature.

The surface is served lazily (PEP 562, ``lazy_door``): the modules import upstream code and other features'
doors, so eager submodule imports would close an import cycle; the door loads nothing until a name is read.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "adopt_realms": "agent_runtime.realms.membership.realm_adopt",
    "local_review": "agent_runtime.realms.membership.requests",
    "make_realm_local": "agent_runtime.realms.membership.realm_leave",
    "realm_adopt": "agent_runtime.realms.membership.realm_verbs",
    "realm_agents_show": "agent_runtime.realms.membership.realm_verbs",
    "realm_mark_revoked": "agent_runtime.realms.membership.realm_verbs",
    "REALM_PARAMS": "agent_runtime.realms.membership.realm_params",
    "REALM_REQUIRED_PARAMS": "agent_runtime.realms.membership.realm_params",
    "realm_publishing_push": "agent_runtime.realms.membership.realm_verbs",
    "realm_request": "agent_runtime.realms.membership.requests",
    "realm_sync_publish": "agent_runtime.realms.membership.realm_verbs",
    "realm_sync_pull": "agent_runtime.realms.membership.realm_verbs",
    "realm_sync_revert": "agent_runtime.realms.membership.realm_verbs",
    "realm_sync_status": "agent_runtime.realms.membership.realm_verbs",
    "realm_verbs": "agent_runtime.realms.membership.realm_verbs",
    "linked_skills": "agent_runtime.realms.membership.skill_links",
    "RealmSelectionInvalid": "agent_runtime.realms.membership.realm_verbs",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
