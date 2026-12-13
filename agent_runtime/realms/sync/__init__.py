"""The sync part of the realms feature: the three-way pull and merge of each synced family, with loud conflicts.

- ``realm_sync/``: the realm git clone, the pull, publish and status verbs, and the drift rows (an inner package with its own map).

Outside code imports ``agent_runtime.realms``, never this folder.
"""

__layer__ = "models"
