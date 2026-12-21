"""Your realms as things you act on: adopt, leave, share (skills included), requests, re-key, revert and publishing.

The door of the fork feature ``realms``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. Its part folders:

- ``membership/``: which realms you belong to, leaving one, and sharing agents and skills into one (creating, archiving
  and the default realm are workspace-admin's).
- ``publishing/``: puts a realm's ready-made folder on the web (``realm_publishing/``).
- ``rekey/``: gives a realm that turned local its own new keys, agents and commit.
- ``revert/``: puts unpublished changes back to the realm's version, per item or to a commit.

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
    "AgentRekey": "agent_runtime.realms.rekey.realm_rekey_journal",
    "classify_revert": "agent_runtime.realms.revert.realm_revert_families",
    "classify_version_restore": "agent_runtime.realms.revert.realm_revert_version",
    "FAMILIES": "agent_runtime.realms.revert.realm_revert_families",
    "leftover_ids": "agent_runtime.realms.rekey.realm_rekey",
    "local_review": "agent_runtime.realms.membership.requests",
    "make_realm_local": "agent_runtime.realms.membership.realm_leave",
    "OUTCOME_ALREADY_AT_VERSION": "agent_runtime.realms.revert.realm_revert_version",
    "OUTCOME_ARCHIVED_LOCAL_ONLY": "agent_runtime.realms.revert.realm_revert_decision",
    "OUTCOME_BASELINE_DROPPED": "agent_runtime.realms.revert.realm_revert_decision",
    "OUTCOME_KEPT_CREATED_AFTER": "agent_runtime.realms.revert.realm_revert_version",
    "OUTCOME_RESTORED": "agent_runtime.realms.revert.realm_revert_decision",
    "OUTCOME_REVERTED": "agent_runtime.realms.revert.realm_revert_decision",
    "owe_rekey": "agent_runtime.realms.rekey.realm_rekey",
    "OWED_HANDLERS": "agent_runtime.realms.rekey.realm_rekey",
    "parse_item_spec": "agent_runtime.realms.revert.realm_revert_families",
    "place_class": "agent_runtime.realms.rekey.realm_rekey",
    "PlaceClass": "agent_runtime.realms.rekey.realm_rekey",
    "publish_folder": "agent_runtime.realms.publishing.realm_publishing.push",
    "realm_adopt": "agent_runtime.realms.membership.realm_verbs",
    "realm_agents_show": "agent_runtime.realms.membership.realm_verbs",
    "realm_mark_revoked": "agent_runtime.realms.membership.realm_verbs",
    "REALM_PARAMS": "agent_runtime.realms.membership.realm_params",
    "realm_publishing_push": "agent_runtime.realms.membership.realm_verbs",
    "realm_request": "agent_runtime.realms.membership.requests",
    "realm_sync_publish": "agent_runtime.realms.membership.realm_verbs",
    "realm_sync_pull": "agent_runtime.realms.membership.realm_verbs",
    "realm_sync_revert": "agent_runtime.realms.membership.realm_verbs",
    "realm_sync_status": "agent_runtime.realms.membership.realm_verbs",
    "realm_verbs": "agent_runtime.realms.membership.realm_verbs",
    "RealmSelectionInvalid": "agent_runtime.realms.membership.realm_verbs",
    "REFUSED_ADMISSION": "agent_runtime.realms.revert.realm_revert_decision",
    "REFUSED_NO_UPSTREAM": "agent_runtime.realms.revert.realm_revert_decision",
    "REFUSED_UNKNOWN_ITEM": "agent_runtime.realms.revert.realm_revert_decision",
    "REFUSED_UNREADABLE_UPSTREAM": "agent_runtime.realms.revert.realm_revert_decision",
    "rekey_realm": "agent_runtime.realms.rekey.realm_rekey",
    "RekeyBusy": "agent_runtime.realms.rekey.realm_rekey_triggers",
    "RekeyMap": "agent_runtime.realms.rekey.realm_rekey",
    "RekeyOutcome": "agent_runtime.realms.rekey.realm_rekey_journal",
    "RekeyOwner": "agent_runtime.realms.rekey.realm_rekey_journal",
    "RekeyTrigger": "agent_runtime.realms.rekey.realm_rekey_triggers",
    "resolve_agent_rekeys": "agent_runtime.realms.rekey.realm_rekey_journal",
    "REVERT_ACTOR_REF": "agent_runtime.realms.revert.realm_revert_writes",
    "revert_realm_sync": "agent_runtime.realms.revert.realm_revert",
    "revert_realm_sync_to_version": "agent_runtime.realms.revert.realm_revert_version",
    "RevertAction": "agent_runtime.realms.revert.realm_revert_decision",
    "run_owed_rekeys": "agent_runtime.realms.rekey.realm_rekey_triggers",
    "set_serve_liveness": "agent_runtime.realms.rekey.realm_rekey_triggers",
    "listen_for_idle_rekeys": "agent_runtime.realms.rekey.realm_rekey_triggers",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
