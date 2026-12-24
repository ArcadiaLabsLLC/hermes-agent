"""The membership part of the realms feature: which realms you belong to, leaving one, and sharing agents and skills
into one (creating, archiving and the default realm are workspace-admin's).

- ``realm_adopt.py``: adopts the realms the backend grants you (asked through realm-kit): each realm's record,
  default workspace and re-key owner.
- ``realm_leave.py``: a realm whose server you left, or were removed from, becomes a local realm.
- ``realm_verbs.py``: the eight realm verbs, one implementation behind both the command line and the method lane.
- ``realm_selection.py``: shows and changes which agent definitions a realm shares, refusing a stale review or a
  caller without the publish right.
- ``realm_sharing.py``: lists a realm's skills and shares a skill into the realm: a local one moves and every agent and
  workspace that used it follows, another realm's is copied.
- ``skill_share.py``: a realm's folder skills, and sharing a skill into a realm (a local folder moves and every
  pointer follows; another realm's is copied and stays).
- ``skill_links.py``: the skills a realm holds as copies of another realm's, and how far each moved from its origin.
- ``skill_repoint.py``: when a skill moves, repoints every persona skill list and instance skill override that held
  the old pointer.
- ``realm_params.py``: the keys each ``runtime.realm.*`` request accepts, the one table the request check and the serve
  manifest read.
- ``requests.py``: the one checked entry for every ``runtime.realm.*`` request (local or served): validates its
  fields and routes it to the realm verb.

Outside code imports ``agent_runtime.realms``, never this folder.
"""

__layer__ = "models"
