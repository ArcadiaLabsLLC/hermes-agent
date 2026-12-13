"""The membership part of the realms feature: which realms you belong to, the default realm, leaving one, archiving one.

- ``realm_membership.py``: the backend-authoritative realm sync membership and credential intake.
- ``default_realm.py``: the account's default realm, where a workspace created with no realm lands.
- ``realm_leave.py``: a realm whose server you left, or were removed from, becomes a local realm.
- ``realm_manage.py``: putting a realm away and bringing it back, one implementation per verb.
- ``realm_verbs.py``: the eight realm verbs, one implementation behind both the command line and the method lane.
- ``realm_held.py``: who archived each key of a resurrection-guard ledger, this machine or the realm.

Outside code imports ``agent_runtime.realms``, never this folder.
"""

__layer__ = "models"
