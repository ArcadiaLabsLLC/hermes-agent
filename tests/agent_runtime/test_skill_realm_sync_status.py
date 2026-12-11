"""The per-realm sync status a shared skill's catalog row carries.

``prompt_observability.skills_context._skill_realm_sync`` is what ``_skill_row``
attaches as ``realm_sync`` for every skill resolved from the shared root. The reach
census found it live and untested (dead-code queue, second instalment); this pins
its status ladder, one realm per rung.
"""

from __future__ import annotations

from agent_runtime.prompt_observability.skills_context import _skill_realm_sync


def _realm(realm_id: str, **fields) -> dict:
    return {"realm_id": realm_id, "name": realm_id.title(), **fields}


def test_each_realm_reports_where_the_skill_stands_in_it():
    realms = [
        _realm("r-synced", sync_state="in_sync"),
        _realm("r-drift", sync_state="in_sync", skills_drift=["alpha"]),
        _realm("r-never-synced"),
        _realm("r-behind", sync_state="behind"),
    ]

    rows = _skill_realm_sync("alpha", realms)

    assert [(row["realm_id"], row["status"]) for row in rows] == [
        ("r-synced", "in_sync"),
        ("r-drift", "drifted"),
        ("r-never-synced", "unknown"),
        ("r-behind", "unknown"),
    ]
    assert rows[0]["name"] == "R-Synced"
