"""The revert part of the realms feature: puts unpublished changes back to the realm's version, per item or to a commit.

- ``realm_revert.py``: the per-item revert-to-upstream for realm store drift, its decisions and its accounting.
- ``realm_revert_level.py``: the workspace level family's revert arm.
- ``realm_revert_version.py``: restores the local store to one published version of the realm.
- ``realm_revert_writes.py``: the store writes one decided realm revert makes, and the hash it realigns to.

Outside code imports ``agent_runtime.realms``, never this folder.
"""

__layer__ = "models"
