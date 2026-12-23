"""The realm membership credential and each backend ask: who may sync or publish a realm, and the report of a
git call the host refused (the fork feature ``realm-membership``, in realm-kit's slot above realm-git).

Modules, lowest first:

- ``realm_membership``: the backend-authoritative realm sync membership and credential intake: the credential, the
  membership provider and each backend ask (permission, grants, publish notice, host refusal).
- ``git_authorization``: decides who may sync or publish a realm, asked by every feature that writes realm-synced
  data.
- ``known_rights``: what this computer's Eternia last said its account may publish, kept in memory only.
- ``host_refusal``: reports a git call the host refused for authorization to the backend, once per verb.

The surface is served lazily (PEP 562, ``lazy_door``), so reading one name loads only its module.
"""

from __future__ import annotations

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

_LAZY_EXPORTS: dict[str, str] = {
    "CREDENTIAL_ENV_VAR": "agent_runtime.realm_membership.realm_membership",
    "CREDENTIAL_SCHEMA_VERSION": "agent_runtime.realm_membership.realm_membership",
    "CredentialSubject": "agent_runtime.realm_membership.realm_membership",
    "RealmSyncCredential": "agent_runtime.realm_membership.realm_membership",
    "_authorize": "agent_runtime.realm_membership.git_authorization",
    "ask_backend_permission": "agent_runtime.realm_membership.realm_membership",
    "fetch_realm_grants": "agent_runtime.realm_membership.realm_membership",
    "host_refusal": "agent_runtime.realm_membership.host_refusal",
    "host_refusal_reported": "agent_runtime.realm_membership.host_refusal",
    "ask_who_was_told": "agent_runtime.realm_membership.known_rights",
    "told_only_read": "agent_runtime.realm_membership.known_rights",
    "known_account": "agent_runtime.realm_membership.known_rights",
    "known_publish_right": "agent_runtime.realm_membership.known_rights",
    "load_realm_sync_credential": "agent_runtime.realm_membership.realm_membership",
    "may_publish": "agent_runtime.realm_membership.git_authorization",
    "notify_realm_published": "agent_runtime.realm_membership.realm_membership",
    "realm_membership": "agent_runtime.realm_membership.realm_membership",
    "remember_publish_rights": "agent_runtime.realm_membership.known_rights",
    "report_host_refusal": "agent_runtime.realm_membership.host_refusal",
    "select_membership_provider": "agent_runtime.realm_membership.realm_membership",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
