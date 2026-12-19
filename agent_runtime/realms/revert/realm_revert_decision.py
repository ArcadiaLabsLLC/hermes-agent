"""The revert's words and its per-row record: the outcomes a realm revert reports, the actions it takes, and the families' table-shaping sets."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

from agent_runtime.realms.sync.realm_sync import (
    DRIFT_FAMILY_BOARD,
    DRIFT_FAMILY_BOARD_CARD,
    DRIFT_FAMILY_OFFICE_ACTOR,
    DRIFT_FAMILY_OFFICE_SURFACE,
    DRIFT_FAMILY_PERSONA_DEFINITION,
)
from agent_runtime.realms.sync.realm_sync.families import SyncFamily

__layer__ = "lanes"

__all__ = [
    "APPLIED_OUTCOMES",
    "CONTAINER_FAMILIES",
    "DELETED_BY_THE_TEAM_FAMILIES",
    "NO_LOCAL_ARCHIVE_FAMILIES",
    "OUTCOME_ARCHIVED_LOCAL_ONLY",
    "OUTCOME_BASELINE_DROPPED",
    "OUTCOME_RESTORED",
    "OUTCOME_REVERTED",
    "REFUSED_ADMISSION",
    "REFUSED_NO_UPSTREAM",
    "REFUSED_STORE_ERROR",
    "REFUSED_UNKNOWN_ITEM",
    "REFUSED_UNREADABLE_UPSTREAM",
    "REVERT_EVENT_TYPE",
    "RevertAction",
    "RevertDecision",
    "RevertRow",
    "SkillAtCommit",
]

#: The event a completed revert appends. It advances the EventLog watermark the
#: same way ``realm.sync.pulled`` / ``realm.sync.published`` do, because a
#: revert rewrites store state through the same door and a live office
#: subscriber that never heard would render rows the store no longer has.
REVERT_EVENT_TYPE = "realm.sync.reverted"


# --- outcomes (the typed vocabulary the launcher renders per row) ----------

#: A baseline row that was archived/absent locally is live again, from the
#: subtree artifact.
OUTCOME_RESTORED = "restored_from_upstream"
#: A locally-edited row's content was overwritten with the subtree artifact's.
OUTCOME_REVERTED = "reverted_to_upstream"
#: A local-only row was archived through the ``record_tombstone=False`` lane.
OUTCOME_ARCHIVED_LOCAL_ONLY = "archived_local_only"
#: The baseline claimed an artifact the subtree does not have. Accounted, never
#: silent: the stale entry is dropped so the item stops counting.
OUTCOME_BASELINE_DROPPED = "baseline_entry_dropped"
#: There is no upstream copy to revert TO and this family has no local-only
#: archive lane (a board def / office surface cannot be "archived locally").
REFUSED_NO_UPSTREAM = "refused_no_upstream"
#: The requested item is not in this realm's current drift set — a typo, or an
#: item some earlier pass already resolved.
REFUSED_UNKNOWN_ITEM = "refused_unknown_item"
#: The subtree artifact exists and would not decode. Never treated as absence:
#: absence is what drives the baseline-drop and archive arms, so a parse error
#: read as absence is a delete-shaped decision taken on a read failure.
REFUSED_UNREADABLE_UPSTREAM = "refused_unreadable_upstream"
#: The subtree payload would not pass ``sync_admission`` — the same door the
#: pull holds against secret-shaped and machine-shaped content.
REFUSED_ADMISSION = "refused_admission"
#: The store refused the write. The item is untouched and the pass continues.
REFUSED_STORE_ERROR = "refused_store_error"

APPLIED_OUTCOMES = frozenset(
    {OUTCOME_RESTORED, OUTCOME_REVERTED, OUTCOME_ARCHIVED_LOCAL_ONLY, OUTCOME_BASELINE_DROPPED}
)

#: Families whose row IS the container definition. They have no local-only
#: archive lane, which is the one place their transition table differs.
CONTAINER_FAMILIES = frozenset({DRIFT_FAMILY_BOARD, DRIFT_FAMILY_OFFICE_SURFACE})
#: Families with no local-only archive lane: the containers above, plus the
#: persona DEFINITION — a persona is referenced by placements, instances and
#: assignments, and a revert never deletes one (the pull's ``retained`` rule).
#: The shared Lens RECIPE too: a share the realm never carried is undone by
#: ``runtime.lens.recipe.withdraw``, not archived (``realm_sync.lens_recipe_drift``).
NO_LOCAL_ARCHIVE_FAMILIES = CONTAINER_FAMILIES | frozenset({DRIFT_FAMILY_PERSONA_DEFINITION, SyncFamily.LENS_RECIPE})
#: The rows whose ``changed`` copy, gone from the team's, is archived by a revert rather than kept with its
#: baseline dropped: a desk and a card, the two a pull archives when a teammate removes them.
DELETED_BY_THE_TEAM_FAMILIES = frozenset({DRIFT_FAMILY_OFFICE_ACTOR, DRIFT_FAMILY_BOARD_CARD})
class RevertAction(str, Enum):
    RESTORE = "restore"  # baseline row, gone locally → live again from upstream
    ADOPT = "adopt"  # local row overwritten with the upstream artifact
    ARCHIVE_LOCAL = "archive_local"  # local-only row → archived, NO tombstone
    DROP_BASELINE = "drop_baseline"  # stale baseline entry with no artifact behind it
    REFUSE = "refuse"  # nothing to revert to, and nothing safe to do


@dataclass(frozen=True, slots=True)
class RevertDecision:
    action: RevertAction
    outcome: str


@dataclass(slots=True)
class RevertRow:
    """One item's result. ``detail`` names the exception CLASS or the admission
    code — never a message, the same disclosure rule the rest of this runtime's
    receipts follow."""

    family: str
    container: str
    item_key: str
    kind: str | None
    outcome: str
    detail: str | None = None

    @property
    def applied(self) -> bool:
        return self.outcome in APPLIED_OUTCOMES

    def as_dict(self) -> dict[str, Any]:
        return {
            "family": self.family,
            "container": self.container,
            "item_key": self.item_key,
            "kind": self.kind,
            "outcome": self.outcome,
            "detail": self.detail,
        }


@dataclass(frozen=True, slots=True)
class SkillAtCommit:
    """A realm skill's folder as one commit holds it: ``rel`` (repo-relative) at ``sha`` in ``repo``. The
    skill family's upstream entity; its write is ``realm_sync.git_plumbing.restore_folder_from_commit``."""

    repo: Path
    sha: str
    rel: str
