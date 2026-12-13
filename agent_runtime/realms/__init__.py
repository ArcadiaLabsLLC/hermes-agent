"""Keeps a realm's shared copy in step across your machines: membership, pulling and merging each kind of thing, reverting, re-keying a realm that went local, and publishing.

The door of the fork feature ``realms``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. Its part folders:

- ``membership/``: which realms you belong to, the default realm, leaving one, archiving one.
- ``publishing/``: puts a realm's ready-made folder on the web (``realm_publishing/``).

The surface is served lazily (PEP 562, ``lazy_door``): the modules import upstream code and other features'
doors, so eager submodule imports would close an import cycle; the door loads nothing until a name is read.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "adopt_realms": "agent_runtime.realms.membership.realm_membership",
    "archive_realm": "agent_runtime.realms.membership.realm_manage",
    "BackendRealmMembershipProvider": "agent_runtime.realms.membership.realm_membership",
    "CREDENTIAL_ENV_VAR": "agent_runtime.realms.membership.realm_membership",
    "CREDENTIAL_SCHEMA_VERSION": "agent_runtime.realms.membership.realm_membership",
    "CredentialSubject": "agent_runtime.realms.membership.realm_membership",
    "default_realm_id": "agent_runtime.realms.membership.default_realm",
    "default_realm_row": "agent_runtime.realms.membership.default_realm",
    "DefaultRealmRefused": "agent_runtime.realms.membership.default_realm",
    "load_realm_sync_credential": "agent_runtime.realms.membership.realm_membership",
    "make_realm_local": "agent_runtime.realms.membership.realm_leave",
    "notify_realm_published": "agent_runtime.realms.membership.realm_membership",
    "publish_folder": "agent_runtime.realms.publishing.realm_publishing.push",
    "push": "agent_runtime.realms.publishing.realm_publishing.push",
    "realm_adopt": "agent_runtime.realms.membership.realm_verbs",
    "realm_agents_set": "agent_runtime.realms.membership.realm_verbs",
    "realm_agents_show": "agent_runtime.realms.membership.realm_verbs",
    "realm_held": "agent_runtime.realms.membership.realm_held",
    "realm_leave": "agent_runtime.realms.membership.realm_leave",
    "realm_manage": "agent_runtime.realms.membership.realm_manage",
    "realm_mark_revoked": "agent_runtime.realms.membership.realm_verbs",
    "realm_membership": "agent_runtime.realms.membership.realm_membership",
    "realm_publishing_push": "agent_runtime.realms.membership.realm_verbs",
    "realm_sync_publish": "agent_runtime.realms.membership.realm_verbs",
    "realm_sync_pull": "agent_runtime.realms.membership.realm_verbs",
    "realm_sync_resolve": "agent_runtime.realms.membership.realm_verbs",
    "realm_sync_revert": "agent_runtime.realms.membership.realm_verbs",
    "realm_sync_status": "agent_runtime.realms.membership.realm_verbs",
    "realm_verbs": "agent_runtime.realms.membership.realm_verbs",
    "RealmManageRefused": "agent_runtime.realms.membership.realm_manage",
    "RealmSelectionInvalid": "agent_runtime.realms.membership.realm_verbs",
    "RealmSyncCredential": "agent_runtime.realms.membership.realm_membership",
    "select_membership_provider": "agent_runtime.realms.membership.realm_membership",
    "unarchive_realm": "agent_runtime.realms.membership.realm_manage",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
