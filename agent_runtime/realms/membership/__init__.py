"""The membership part of the realms feature: which realms you belong to, the default realm, leaving one, archiving one.

- ``realm_membership.py``: the backend-authoritative realm sync membership and credential intake.
- ``realm_adopt.py``: adopts the realms the backend grants you: each realm's record, default workspace and re-key
  owner.
- ``default_realm.py``: the account's default realm, where a workspace created with no realm lands.
- ``realm_leave.py``: a realm whose server you left, or were removed from, becomes a local realm.
- ``realm_manage.py``: putting a realm away and bringing it back, one implementation per verb.
- ``realm_verbs.py``: the eight realm verbs, one implementation behind both the command line and the method lane.
- ``realm_held.py``: who archived each key of a resurrection-guard ledger, this machine or the realm.
- ``realm_scope.py``: checks a realm request's install, realm, workspace and reviewed binding stamp before any realm
  operation runs.
- ``realm_selection.py``: shows and changes which agent definitions a realm shares, refusing a stale review or a
  caller without the publish right.
- ``realm_sharing.py``: lists a realm's skills and shares a local skill into the realm, repointing every agent and
  workspace that used it.
- ``realm_params.py``: the keys each ``runtime.realm.*`` request accepts, the one table the request check and the serve
  manifest read.
- ``requests.py``: the one checked entry for every ``runtime.realm.*`` request (local or served): validates its
  fields and routes it to the realm verb.

Outside code imports ``agent_runtime.realms``, never this folder.
"""

__layer__ = "models"
