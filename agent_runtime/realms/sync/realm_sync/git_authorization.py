"""Who may sync a realm: ``_authorize`` decides a realm + action, ``may_publish`` names its publish question."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from agent_runtime.realms.membership.realm_membership import RealmSyncCredential

from agent_runtime.vocabulary import Realm
from agent_runtime.realms.sync.realm_sync.models import RealmMembershipProvider, RealmSyncError
from agent_runtime.realms.sync.realm_sync.git_plumbing import _looks_like_remote

__layer__ = "stores"
__all__ = ["_authorize", "may_publish"]


def _authorize(realm: Realm, action: str, membership: RealmMembershipProvider | None, credential: RealmSyncCredential | None = None, *, preview=False) -> None:
    """Raise the typed refusal when this realm+action is not permitted.

    Unchanged for the two WRITE verbs: ``publish_realm_sync`` and
    ``pull_realm_sync`` call it first and let it refuse them WHOLE, because
    every byte they touch is a realm-wide assertion and there is no half of
    either that a denied member is entitled to run.

    ``realm_sync_status`` is the exception, and it is not a weakening of this
    gate: it CATCHES the refusal and applies it to the remote half only (the
    clone, the fetch, and therefore the freshness of ahead/behind), answering
    the credential-free local half with ``remote_checked: false`` and this
    error's code. See that function for the floor — no local repo, no degrade.
    """

    from agent_runtime.realms.sync.realm_sync.revocation import refuse_if_revoked

    if credential is not None:
        from agent_runtime.realms.membership.realm_membership import require_credential_admits

        require_credential_admits(realm, credential)
    refuse_if_revoked(realm, credential_admitted=credential is not None, preview=preview)
    if membership is None:
        if not _looks_like_remote(str(realm.sync_manifest_ref or "")):
            membership = RealmMembershipProvider()
        else:
            # Stage 43 fail-closed selection: remote server-bound realms require the
            # backend-authoritative provider (credential-backed); server-less and
            # local-path realms keep the local allow stub unchanged.
            from agent_runtime.realms.membership.realm_membership import select_membership_provider

            membership = select_membership_provider(realm, credential)
    decision = membership.authorize(realm, action)
    if not decision.allowed:
        raise RealmSyncError(decision.code or "membership_denied", decision.message or "Realm membership does not allow this sync action.")


def may_publish(realm: Realm, credential: RealmSyncCredential | None = None, *,
                membership: RealmMembershipProvider | None = None) -> None:
    """Whether the caller may PUBLISH ``realm``: returns when it may, raises the typed refusal
    (``RealmSyncError``: ``sync_auth_failed``, ``role_insufficient`` / ``membership_denied``,
    ``realm_revoked``) when it may not.

    The realms door's answer for every other feature that writes a realm-synced artifact (slot
    declarations, workspace categories, a workspace's skills, a move out of a shared realm).
    :func:`_authorize` stays the one owner of the decision; this only names its publish question."""

    # MUTATION: return without asking and test_declare_is_gated_on_the_realm_publish_right and
    # test_a_realm_workspace_skill_change_needs_the_publish_right redden.
    _authorize(realm, "publish", membership, credential)
