"""S48 — characterization of the five CLI entity-row projections, across the
deliberate output change that consolidated them onto the snapshot builders.

Ledger item 4 (`docs/agent-runtime-harness/archive/2026-08-22-pre-consolidation/19-deferred-debt-ledger.md`) was an
operator ruling, not a cleanup: `hermes harness` rendered entity rows through
five hand-written projections that BYPASSED `agent_runtime/snapshot.py`'s
builders, so the CLI printed values the wire masks and lists the wire bounds.
Two halves of that class had already shipped as live defects and been fixed
narrowly (`a21ab1a2a`): the workspace-show `tasks` NameError and the realm-row
`"in_sync"` lie. This is the structural retirement.

The five, as re-derived from the tree (NOT from the audit's line numbers — the
files moved under S46/S47 and `e887cdf26`):

======================= ============================== ========================
CLI projection          verbs                          builder it now re-keys
======================= ============================== ========================
harness `_workspace_row`  workspace list/show/create/     `workspace_summary`
                          rename/bind-realm/set-active/
                          delete --dry-run/archive
harness `_realm_row`      realm list/show/create/         `realm_summary`
                          bind-server/rename/adopt
office `_office_actor_row` office actor upsert/remove/    `office_actor_row`
                          restore/resolve-conflict
======================= ============================== ========================

`_office_surface_row` (office show / set-folders) went with the set as the
container that held the uncapped actor list, and `_office_item_row` was deleted
outright — it re-declared, key for key, the scene-item block the actor builder
already projects.

WHAT CHANGED, exactly — everything else is byte-identical:

* `office show --full` bounds `actor_defs` at `MAX_OFFICE_ACTORS_PROJECTED`
  (200) and accounts the remainder in `actors_truncated`.
* workspace, realm and office-actor rows are UNCHANGED in value — those two
  projections leaked nothing; what they carried was duplication, and duplication
  is what shipped both prior defects.

Nothing was added to hide output from an operator: no field is removed, no
unmask flag was invented, and every non-secret value stays fully readable.
"""

from __future__ import annotations

import pytest


from agent_runtime.office import office_conflict_path, office_conflicts_dir
from agent_runtime.office import OfficeStore
from agent_runtime.store import RealmStore, WorkspaceStore
from hermes_cli.harness_parts import office as office_commands


#: A secret assignment embedded in ordinary prose. The masked rendering must
#: keep BOTH sides of it — that is the difference between masking and blanking.
SECRET_TITLE = "Rotate api_key: sk-live-DEADBEEF0123456789 before Friday"
MASKED_TITLE = "Rotate api_key: [redacted] before Friday"

SECRET_DESC_HEAD = "step 1 password: hunter2hunter2hunter2 then restart; keep notes "
MASKED_DESC_HEAD = "step 1 password: [redacted] then restart; keep notes "

SECRET_CHECKLIST_TEXT = "rotate token: abc123456789 now"
MASKED_CHECKLIST_TEXT = "rotate token: [redacted] now"


@pytest.fixture
def fixture_store():
    """One realm / workspace / office actor."""

    realm = RealmStore().create(name="s48-realm", server_id="srv_s48")
    workspace = WorkspaceStore().create(name="s48-ws", realm_id=realm.id)

    office = OfficeStore()
    office.ensure_surface(workspace.id)
    actor = office.upsert_actor(
        workspace.id,
        {
            "persona_id": "neko",
            "backing_profile": "alice",
            "items": [
                {
                    "item_id": "it_1",
                    "kind": "agent",
                    "position": [1, 2],
                    "folder": "root",
                    "display_name": "Neko",
                }
            ],
        },
    )
    return {
        "realm": realm,
        "workspace": workspace,
        "office": office,
        "actor": actor,
    }


# ── (1) masked IN PLACE, surrounding text intact ────────────────────────────
#
# The coordinator constraint this file exists to hold: masking is value-level.
# A field must never render empty, and must never disappear, because it held a
# secret.


# ── (2) caps are ACCOUNTED, never silent ────────────────────────────────────


def test_office_full_row_accounts_its_actor_bound(fixture_store, monkeypatch):
    """Kills: project_office counting the cut list as the actor count (the cut reads as a smaller office)."""
    from agent_runtime.office import projection

    monkeypatch.setattr(projection, "MAX_OFFICE_ACTORS_PROJECTED", 1)
    office, workspace = fixture_store["office"], fixture_store["workspace"]
    for name in ("bob", "carol"):
        office.upsert_actor(
            workspace.id,
            {"persona_id": name, "items": [{"item_id": f"it_{name}", "kind": "agent", "position": [0, 0]}]},
        )

    row = office_commands._office_surface_row(office, workspace.id, full=True)
    assert len(row["actor_defs"]) == 1
    assert row["actors_truncated"] == 2
    assert row["actors"] == 3


# ── (3) non-secret content is byte-identical to the pre-consolidation row ────


def test_office_surface_row_marks_which_conflict_keys_are_filename_guesses(fixture_store):
    """RD-5, at the tier that actually prints tokens.

    ``--full`` is the only office surface that hands an operator conflict KEYS
    to type, and a key the scan guessed from a filename is
    ``actor_file_token(actor_key)`` — sanitised, truncated at 64 with a hash
    suffix — so for a long key ``office resolve-conflict --actor <it>`` finds
    nothing. The row now says which ones those are, from the SAME
    ``scan_conflicts`` that produced the key list.

    *Mutation:* drop the ``conflict_guessed_keys`` line from the ``full`` block
    (or call ``scan_conflicts`` a second time for it). The keys print exactly as
    before, indistinguishable, which is the defect.
    """


    workspace = fixture_store["workspace"]
    office_conflicts_dir(workspace.id).mkdir(parents=True, exist_ok=True)
    office_conflict_path(workspace.id, "neko").write_text(
        '{"actor_key": "neko"}', encoding="utf-8"
    )
    (office_conflicts_dir(workspace.id) / "broken.json").write_text(
        "{not json", encoding="utf-8"
    )

    office = fixture_store["office"]
    skinny = office_commands._office_surface_row(office, workspace.id)
    full = office_commands._office_surface_row(office, workspace.id, full=True)

    # The skinny row is a COUNT and no tokens, so it cannot mislead — and it
    # counts both, because both are conflicts.
    assert skinny["conflicts"] == 2
    assert "conflict_guessed_keys" not in skinny
    assert full["conflict_actor_keys"] == ["broken", "neko"]
    assert full["conflict_guessed_keys"] == ["broken"]


# ── The consolidation itself: each row is a re-key of the builder's row ──────
