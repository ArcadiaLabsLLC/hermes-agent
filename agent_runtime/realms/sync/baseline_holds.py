"""The HELD rule of a sync baseline: a row a pull held keeps the baseline entry it had.

A pull that meets an unpublished local edit of a desk or card the team changed or deleted holds it (a conflict
sidecar, the member's to resolve). A publish that then records the store's hashes as the baseline would claim the
member's unchosen copy is what the realm has. The board and office families (``board_sync``, ``office_sync``)
put each held key back as it was; the publish side of the rule is ``realm_sync.publish_keep``
(TASK-REALM-DELETE-MEETS-AN-EDIT).
"""

from __future__ import annotations

from collections.abc import Iterable

__layer__ = "policy"
__all__ = ["held_baseline_entries"]


def held_baseline_entries(keys: Iterable[str], is_held, old: dict[str, str], new: dict[str, str]) -> dict[str, str]:
    """``new`` with each HELD key's entry put back as ``old`` had it (dropped where ``old`` had none).

    ``is_held(key)`` answers for one baseline key. A publish records the store's hashes as the baseline; for a
    held row that would claim the member's unchosen copy is what the realm has, and the next pull would then
    read the team's delete as one the member agreed to. MUTATION: return ``new`` unchanged and
    test_a_held_desk_is_not_published_until_the_member_chooses reddens at its second pull."""

    for key in keys:
        if not is_held(key):
            continue
        if key in old:
            new[key] = old[key]
        else:
            new.pop(key, None)
    return new
