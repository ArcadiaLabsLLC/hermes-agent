"""Keeps a realm's shared copy in step across your machines: membership, pulling and merging each kind of thing, reverting, re-keying a realm that went local, and publishing.

The door of the fork feature ``realms``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. Its part folders:

- ``membership/``: which realms you belong to, the default realm, leaving one, archiving one.
- ``publishing/``: puts a realm's ready-made folder on the web (``realm_publishing/``).
- ``rekey/``: gives a realm that turned local its own new keys, agents and commit.
- ``revert/``: puts unpublished changes back to the realm's version, per item or to a commit.

The surface is served lazily (PEP 562, ``lazy_door``): the modules import upstream code and other features'
doors, so eager submodule imports would close an import cycle; the door loads nothing until a name is read.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "_FAMILY_ARMS": "agent_runtime.realms.revert.realm_revert",
    "_PROCESS_ORDER": "agent_runtime.realms.revert.realm_revert",
    "_rekey_lens": "agent_runtime.realms.rekey.realm_rekey_outside",
    "_step_content": "agent_runtime.realms.rekey.realm_rekey",
    "_step_rename": "agent_runtime.realms.rekey.realm_rekey",
    "adopt_realms": "agent_runtime.realms.membership.realm_membership",
    "archive_realm": "agent_runtime.realms.membership.realm_manage",
    "BackendRealmMembershipProvider": "agent_runtime.realms.membership.realm_membership",
    "classify_revert": "agent_runtime.realms.revert.realm_revert",
    "classify_version_restore": "agent_runtime.realms.revert.realm_revert_version",
    "CREDENTIAL_ENV_VAR": "agent_runtime.realms.membership.realm_membership",
    "CREDENTIAL_SCHEMA_VERSION": "agent_runtime.realms.membership.realm_membership",
    "CredentialSubject": "agent_runtime.realms.membership.realm_membership",
    "default_realm_id": "agent_runtime.realms.membership.default_realm",
    "default_realm_row": "agent_runtime.realms.membership.default_realm",
    "DefaultRealmRefused": "agent_runtime.realms.membership.default_realm",
    "FAMILIES": "agent_runtime.realms.revert.realm_revert",
    "leftover_ids": "agent_runtime.realms.rekey.realm_rekey",
    "load_realm_sync_credential": "agent_runtime.realms.membership.realm_membership",
    "make_realm_local": "agent_runtime.realms.membership.realm_leave",
    "notify_realm_published": "agent_runtime.realms.membership.realm_membership",
    "OUTCOME_ALREADY_AT_VERSION": "agent_runtime.realms.revert.realm_revert_version",
    "OUTCOME_ARCHIVED_LOCAL_ONLY": "agent_runtime.realms.revert.realm_revert",
    "OUTCOME_BASELINE_DROPPED": "agent_runtime.realms.revert.realm_revert",
    "OUTCOME_KEPT_CREATED_AFTER": "agent_runtime.realms.revert.realm_revert_version",
    "OUTCOME_RESTORED": "agent_runtime.realms.revert.realm_revert",
    "OUTCOME_REVERTED": "agent_runtime.realms.revert.realm_revert",
    "owe_rekey": "agent_runtime.realms.rekey.realm_rekey",
    "OWED_HANDLERS": "agent_runtime.realms.rekey.realm_rekey",
    "parked_agents_dir": "agent_runtime.realms.rekey.realm_rekey_agents",
    "parse_item_spec": "agent_runtime.realms.revert.realm_revert",
    "place_class": "agent_runtime.realms.rekey.realm_rekey",
    "PlaceClass": "agent_runtime.realms.rekey.realm_rekey",
    "publish_folder": "agent_runtime.realms.publishing.realm_publishing.push",
    "push": "agent_runtime.realms.publishing.realm_publishing.push",
    "read_rekey_journal": "agent_runtime.realms.rekey.realm_rekey_journal",
    "realm_adopt": "agent_runtime.realms.membership.realm_verbs",
    "realm_agents_set": "agent_runtime.realms.membership.realm_verbs",
    "realm_agents_show": "agent_runtime.realms.membership.realm_verbs",
    "realm_held": "agent_runtime.realms.membership.realm_held",
    "realm_leave": "agent_runtime.realms.membership.realm_leave",
    "realm_manage": "agent_runtime.realms.membership.realm_manage",
    "realm_mark_revoked": "agent_runtime.realms.membership.realm_verbs",
    "realm_membership": "agent_runtime.realms.membership.realm_membership",
    "realm_publishing_push": "agent_runtime.realms.membership.realm_verbs",
    "realm_rekey": "agent_runtime.realms.rekey.realm_rekey",
    "realm_rekey_agents": "agent_runtime.realms.rekey.realm_rekey_agents",
    "realm_rekey_git": "agent_runtime.realms.rekey.realm_rekey_git",
    "realm_rekey_outside": "agent_runtime.realms.rekey.realm_rekey_outside",
    "realm_rekey_triggers": "agent_runtime.realms.rekey.realm_rekey_triggers",
    "realm_revert": "agent_runtime.realms.revert.realm_revert",
    "realm_sync_publish": "agent_runtime.realms.membership.realm_verbs",
    "realm_sync_pull": "agent_runtime.realms.membership.realm_verbs",
    "realm_sync_resolve": "agent_runtime.realms.membership.realm_verbs",
    "realm_sync_revert": "agent_runtime.realms.membership.realm_verbs",
    "realm_sync_status": "agent_runtime.realms.membership.realm_verbs",
    "realm_verbs": "agent_runtime.realms.membership.realm_verbs",
    "RealmManageRefused": "agent_runtime.realms.membership.realm_manage",
    "RealmSelectionInvalid": "agent_runtime.realms.membership.realm_verbs",
    "RealmSyncCredential": "agent_runtime.realms.membership.realm_membership",
    "REFUSED_ADMISSION": "agent_runtime.realms.revert.realm_revert",
    "REFUSED_NO_UPSTREAM": "agent_runtime.realms.revert.realm_revert",
    "REFUSED_UNKNOWN_ITEM": "agent_runtime.realms.revert.realm_revert",
    "REFUSED_UNREADABLE_UPSTREAM": "agent_runtime.realms.revert.realm_revert",
    "rekey_realm": "agent_runtime.realms.rekey.realm_rekey",
    "RekeyBusy": "agent_runtime.realms.rekey.realm_rekey_triggers",
    "rekeyed_from": "agent_runtime.realms.rekey.realm_rekey_journal",
    "RekeyMap": "agent_runtime.realms.rekey.realm_rekey",
    "RekeyState": "agent_runtime.realms.rekey.realm_rekey_journal",
    "RekeyTrigger": "agent_runtime.realms.rekey.realm_rekey_triggers",
    "restore_parked_agents": "agent_runtime.realms.rekey.realm_rekey_agents",
    "REVERT_ACTOR_REF": "agent_runtime.realms.revert.realm_revert_writes",
    "revert_realm_sync": "agent_runtime.realms.revert.realm_revert",
    "revert_realm_sync_to_version": "agent_runtime.realms.revert.realm_revert_version",
    "RevertAction": "agent_runtime.realms.revert.realm_revert",
    "run_owed_rekeys": "agent_runtime.realms.rekey.realm_rekey_triggers",
    "select_membership_provider": "agent_runtime.realms.membership.realm_membership",
    "start_rekey_ticker": "agent_runtime.realms.rekey.realm_rekey_triggers",
    "unarchive_realm": "agent_runtime.realms.membership.realm_manage",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
