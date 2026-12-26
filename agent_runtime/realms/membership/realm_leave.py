"""A realm whose server you left, or were removed from, becomes a local realm
(RT-LEFT-SERVER-REALM-STAYS-LISTED).

The owner's rule (2026-11-12): "keep it incase you have llocal custom modifications, only it is now a
local realm". ``runtime.realm.revoked`` with a member-access reason (``MEMBER_ACCESS_REASONS``) calls
:func:`make_realm_local`:

* the realm record drops ``server_id`` and ``sync_manifest_ref`` (the team's repository address), so
  no sync verb can reach the team's copy again — a later publish or pull is a local realm's, against
  a fresh clone of its own, never the server's;
* where it came from is kept in the install-local ``shared_from`` record
  (``realm_kit/revocation.py``), which the snapshot's realm row carries as ``shared_from``;
* the realm's own sync clone goes at once — it is
  the publish projection of the team's repository (its address, its fetch log), not the realm's
  data, which lives in the store and is not touched. The realm's skills do live in it: those the member
  changed and never published, and those the member saved last and has nowhere else, move to the shared skills folder's
  archive first, named in the ``shared_from`` record's ``kept_skills``. Whoever pointed at a copy of a skill of the
  member's points at the member's own again;
* each workspace's brain lets go of the team's shared task repository (``work_store.brain_remote.
  detach_left_remote``): its remote and its declared slot ``brain`` go, its history stays, and Work written in
  the local copy is never pushed to the team; nor is it given a repository of its own automatically — it
  stays on this machine until the member promotes it (owner 2026-11-12);
* the chats this machine shared into its workspaces are shared no more (``shared_chats.let_go``): they stay here,
  what was sent stays there, and the ``shared_from`` record's ``chats_unshared`` counts them;
* the revocation mark and the cached sync state are cleared: both describe a bound realm, and the
  ``shared_from`` record is now the history. Kept, the mark would refuse a local realm's own sync
  ``realm_revoked`` and tell the client its access was revoked for a realm it now simply owns.

Nothing is sent anywhere: the team's copy is not changed by a member leaving. Archive then follows
the local rules (``realm_manage.archive_realm``).

The leave also OWES A RE-KEY (``realm_rekey.owe_rekey``; owner 2026-11-12: "it should be rekeyd as
soon as you leave"): the local copy takes a realm id, workspace ids and agents of its own
the first moment nothing is running (``realm_rekey_triggers``; at once when the serve is idle), so
that a re-join can bring the server's realm back FRESH beside it — the team's ids, the team's
agents and their chats — instead of binding this realm again and merging. Nothing done while local
is published by a re-join; the local copy stays the member's, labelled by its ``shared_from`` record.

Pinned by ``tests/agent_runtime/test_realm_leave.py``.
"""
from __future__ import annotations

import logging
from collections.abc import Iterator
from itertools import chain
from pathlib import Path
from typing import Any

from utils import rmtree_readonly as _remove_tree

from agent_runtime.install_roots import roots
from agent_runtime.realm_kit import realm_sync_clone_dir
from agent_runtime.store import workspace_realm_assign_lock
from agent_runtime.realm_rekey import owe_rekey
from agent_runtime.realms.membership.skill_repoint import back_to_own_skills, own_skill_has
from agent_runtime.realm_kit import (
    MEMBER_ACCESS_REASONS,
    RealmRevokedReason,
    RekeyState,
    clear_realm_revocation,
    read_realm_revocation,
    read_realm_shared_from,
    read_rekey_journal,
    rekeyed_from,
    write_realm_shared_from,
)
from agent_runtime.realm_kit import realm_sync_sidecar_path
from agent_runtime.store import RealmStore
from agent_runtime.store import emit_store_event
from agent_runtime.vocabulary import Realm

logger = logging.getLogger(__name__)

__layer__ = "lanes"
__all__ = ["make_marked_realms_local", "make_realm_local"]


def make_realm_local(
    realm_id: str, reason: RealmRevokedReason, *, server_name: str | None = None
) -> tuple[dict[str, Any] | None, bool]:
    """Returns ``(shared_from, changed)``. ``changed`` is False — nothing written, no event — for a
    realm that is already local: a replayed ``realm.revoked`` answers the first record, and a realm
    that never had a server answers ``None``. The write is held under the workspace/realm assign lock, like
    archive, so a move or an archive never sees the realm half converted.

    The boards let go of the shared repository first, and the realm is saved as local after everything it needs was
    read: a call that stops in between leaves a bound realm whose boards push nowhere, and the next one finishes.
    The record is written BEFORE the realm for the same reason. A realm that is local but was given no ids of its own
    yet is finished by the next call too."""
    if reason not in MEMBER_ACCESS_REASONS:
        raise ValueError(f"{reason.value} is the git host's state, not a loss of the member's access")
    realms = RealmStore()
    realm = realms.get(realm_id)
    if not realm.server_id and not _unfinished(realm.id):
        return read_realm_shared_from(realm.id), False
    # Each workspace's brain stops pushing to the team's shared task repository (RT-LEFT-REALM-BRAIN-STILL-PUSHES-
    # TO-THE-TEAM): the copy's Work stays on this machine. Before the re-key, which then commits the copy's own ids
    # into a brain that is this machine's alone (``realm_rekey_git._commit_new_ids``).
    # MUTATION: move this below the write and test_a_leave_keeps_new_work_here_and_a_second_call_finishes_it reddens.
    held = _detach_brains(realm)
    # Before the write too: the realm's skills go with its clone, and a call that stops here is finished by the next.
    # MUTATION: skip this and test_leaving_takes_nothing_of_a_skill_you_shared finds an agent without its skill.
    back_to_own_skills(realm.id)
    changed = bool(realm.server_id) and _save_local(realms, realm_id, reason, server_name, chats=sum(held.values()))
    _retire_slots(list(held), realm.server_id)
    # Owed outside the assign lock (``owe_rekey`` takes it itself). The map is the realm as it is at THIS
    # moment: what the team's copy publishes. What the member adds from here on is theirs alone and keeps
    # its ids. A crash before this line is finished by the next call, or by a re-join
    # (``realm_rekey_triggers.make_way_for_rejoin``).
    owe_rekey(realm.id, reason=reason.value)
    return read_realm_shared_from(realm.id), changed


def _unfinished(realm_id: str) -> bool:
    """A realm that came from a server, still under the id it had there, with no re-key owed or running."""
    journal = read_rekey_journal(realm_id)
    return (read_realm_shared_from(realm_id) is not None and rekeyed_from(realm_id) is None
            and (journal is None or journal.get("state") == RekeyState.DONE.value))


def _save_local(realms: RealmStore, realm_id: str, reason: RealmRevokedReason, server_name: str | None, *,
                chats: int = 0) -> bool:
    """The realm's own record, clone, mark and event; False when another call saved it meanwhile."""
    with workspace_realm_assign_lock():
        realm = realms.get(realm_id)
        if not realm.server_id:
            return False
        server_id = realm.server_id
        clone = realm_sync_clone_dir(realm.id)
        kept, all_kept = _keep_the_members_skills(realm.id, clone)
        write_realm_shared_from(realm.id, server_id=server_id, server_name=server_name, reason=reason,
                                kept_skills=kept, chats_unshared=chats)
        realm.server_id = None
        realm.sync_manifest_ref = None
        realm = realms.save(realm, emit_event=False)
        # The realm's own clone is the team repository's projection too (its ``origin`` is the team's):
        # kept, the local realm's next publish would push the member's local work to the team
        # (RT-REALM-SYNC-ONE-CLONE-PER-REALM). The local realm starts a clone of its own.
        _drop_clone(clone, whole=all_kept)
        realm_sync_sidecar_path(realm.id).unlink(missing_ok=True)
        clear_realm_revocation(realm)
        emit_store_event(
            realms.event_log,
            "realm.updated",
            {"realm_id": realm.id, "change": "became_local", "server_id": server_id},
            domain="store",
        )
    return True


def make_marked_realms_local() -> list[str]:
    """Convert every still-bound realm whose revocation mark is a member-access reason — a mark
    written before this rule existed. Returns the realm ids converted. Run after an adopt, which has
    just lifted the mark of every realm the member still holds."""
    converted = []
    for realm in RealmStore().list_all(include_archived=True):
        mark = read_realm_revocation(realm.id) if realm.server_id else None
        if mark is None or mark["host_state"]:
            continue
        if make_realm_local(realm.id, RealmRevokedReason(mark["reason"]))[1]:
            converted.append(realm.id)
    return converted


def _retire_slots(workspace_ids: list[str], server_id: str | None) -> None:
    """Only now that the realm is local: until then its slot documents are the team's too."""
    from agent_runtime.work import retire_left_slot

    for workspace_id in workspace_ids:
        retire_left_slot(workspace_id, server_id=server_id)


def _detach_brains(realm: Realm) -> dict[str, int]:
    """Every workspace the realm lists or that names it, answered by id with how many chats it shared. One whose
    record cannot be read may name it too: the call then stops, after the known ones let go."""
    from agent_runtime.vocabulary import now_iso
    from agent_runtime.store import WorkspaceStore
    from agent_runtime.shared_chats import let_go_of_the_realm

    store = WorkspaceStore()
    readable, unreadable = store.scan_all()
    held = [item.id for item in readable if item.realm_id == realm.id]
    at = now_iso()
    ids = {workspace_id: len(let_go_of_the_realm(workspace_id, at=at, server_id=realm.server_id).chats)
           for workspace_id in dict.fromkeys([*realm.workspace_ids, *held])}
    if unreadable:
        store.list_all(include_archived=True)  # raises the read's own error
    return ids


def _keep_the_members_skills(realm_id: str, clone: Path) -> tuple[list[dict[str, str]], bool]:
    """Move the skills of ``clone`` the member never published, and those the member saved last and has nowhere else, to
    the skills archive. Answers ``[{skill, archived_to}]``, and False when one could not be moved or the clone does not
    say: the clone then stays."""
    from agent_runtime.realm_kit import RealmSyncError
    from agent_runtime.realm_sync import unpublished_skill_places
    from agent_runtime.skills import keep_skill

    kept: list[dict[str, str]] = []
    if not (clone / ".git").exists():
        return kept, True
    skills = clone / "realms" / roots.safe_path_token(realm_id) / "skills"
    try:
        for place in chain(unpublished_skill_places(realm_id, clone), _only_here(realm_id, skills)):
            kept.append({"skill": place, "archived_to": keep_skill(skills.joinpath(*place.split("/")), place)})
    except (OSError, RealmSyncError):
        logger.warning("realm %s left: not every skill of the member's could be moved; its clone stays", realm_id, exc_info=True)
        return kept, False
    return kept, True


def _only_here(realm_id: str, skills: Path) -> Iterator[str]:
    """The skills that hold what the member saved last and that the member has nowhere else. Asked one by one, once what
    was never published has moved."""
    from agent_runtime.realm_git import skill_folder_content
    from agent_runtime.realm_kit import person_saved
    from agent_runtime.skills import iter_skill_packages

    for place, package in list(iter_skill_packages(skills)):
        content = skill_folder_content(package)
        if person_saved(realm_id, place, content) and not own_skill_has(realm_id, place, content):
            yield place


def _drop_clone(clone: Path, *, whole: bool = True) -> None:
    """Remove a sync clone. Best effort: a clone that cannot be removed whole, or still holds a member's unpublished
    skill (not ``whole``), loses its remotes instead, so no address stays configured in it."""
    if not (clone / ".git").exists():
        return
    if whole:
        try:
            _remove_tree(clone)
            return
        except OSError:
            pass
    from agent_runtime.realm_git import sync_git

    git = sync_git(clone)
    for name in git.remotes():
        git.remote_remove(name, missing_ok=True)
