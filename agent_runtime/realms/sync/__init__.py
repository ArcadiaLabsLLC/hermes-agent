"""The sync part of the realms feature: the three-way pull and merge of each synced family, with loud conflicts.

- ``realm_sync/``: the realm git clone, the pull, publish and status verbs, and the drift rows (an inner package with its own map).
- ``persona_instance_sync/``: the portable persona-instance projection a realm carries, its pull and its sidecars (an inner package).
- ``sync_admission.py``: the one per-entity admission guard for realm-sync pull appliers.
- ``baseline_holds.py``: the held rule of a sync baseline: a row a pull held keeps the baseline entry it had.
- ``board_sync.py``: the Mission Board family, per-card last-writer-wins with loud conflicts.
- ``office_sync.py``: the Mission Office family, a per-actor three-way baseline merge with loud conflicts.
- ``level_sync.py``: a workspace's level as a synced family.
- ``map_sync.py``: the map catalogue as a synced family.
- ``flow_graph_sync.py``: the operator's canvas as a synced projection.
- ``persona_config_projection.py``: the portable persona-definition projection a publish ships.
- ``persona_config_local.py``: this machine's persona config reads (the raw ``config.yaml`` overrides, the resolved records).
- ``persona_config_pull.py``: the persona-definition pull, its adopt door and its never-synced baseline.
- ``profile_artifact_sync.py``: merge-on-pull for the per-profile file artifacts a persona carries.
- ``workspace_slots_sync.py``: the workspace slot document, merged key by key at three depths.

Outside code imports ``agent_runtime.realms``, never this folder.
"""

__layer__ = "models"
