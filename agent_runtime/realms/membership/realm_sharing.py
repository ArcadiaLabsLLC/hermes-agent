"""Authorize and review what sharing a skill changes on this computer."""
from __future__ import annotations

from agent_runtime.realms.membership.skill_repoint import SkillRepoint, repoint_for_share
from agent_runtime.realms.membership.skill_share import (
    as_published, realm_folder_skills, share_skill_into_realm, skill_share_plan,
)
from agent_runtime.realms.membership.skill_links import (
    folder_difference, keep_own, link_sides, own_link_sides, replace_linked, take_into_own,
)
from agent_runtime.realms.membership.kept_versions import kept_version, put_kept_back
from agent_runtime.vocabulary import SkillPointerError, parse_skill_pointer, skill_pointer_row
from agent_runtime.realm_git import compare, digest, seal, tips, tree_digest
from agent_runtime.realm_sync import transaction
from agent_runtime.realm_kit import RealmSyncError
from agent_runtime.realm_git import sync_repo_path
from agent_runtime.realm_sync import invalid, text
from .realm_selection import require_publish

__layer__ = "lanes"


def _asked_pointer(p):
    try:
        return parse_skill_pointer(text(p, "pointer"))
    except SkillPointerError:
        invalid("pointer")


def sync_link(scope, p, credential):
    """The realm's linked skill is made to hold what the skill ``pointer`` names in the other realm holds, on this
    computer: the realm's own publish sends it. Previewed with the difference, and refused once either side moved."""
    realm = scope.realm
    require_publish(realm, credential)
    sides = link_sides(_asked_pointer(p), realm.id)
    trees = tree_digest(sides.source), tree_digest(sides.target)
    revision = seal("link", scope.key, str(sides.pointer), str(sides.source), str(sides.target), *trees)
    result = scope.result() | {"from": skill_pointer_row(sides.pointer), "to": skill_pointer_row(sides.held),
                               "dry_run": p["dry_run"], **sides.difference(*trees),
                               # MUTATION: answer False and a preview hides what no version of the realm can give back.
                               "unpublished": not as_published(sides.held, sides.target)}
    if p["dry_run"]:
        if "expected_link_revision" in p:
            invalid("expected_link_revision")
        return dict(result, link_revision=revision)
    # MUTATION: skip this and test_a_sync_is_refused_once_either_side_moved writes what nobody was shown.
    compare(p.get("expected_link_revision"), revision, "row_changed")

    replace_linked(sides, _as_shown, *trees)
    return result


def _as_shown(folder, tree):
    if tree_digest(folder) != tree:
        raise RealmSyncError("row_changed", "The skill changed while it was brought in step.")


def settle_own(scope, p):
    """The person's own skill and the realm's copy of it differ: ``choice`` ``realm`` takes the copy's text into the
    person's own, whose old text goes to the archive; ``mine`` leaves both. The realm's copy is never written, so no
    right to publish is asked. Previewed with what taking it would change, and refused once either side moved."""
    sides = own_link_sides(_asked_pointer(p), scope.realm.id)
    trees = tree_digest(sides.source), tree_digest(sides.target)
    revision = seal("own_link", scope.key, str(sides.copy), str(sides.source), str(sides.target), *trees)
    result = scope.result() | {"own": skill_pointer_row(sides.held), "copy": skill_pointer_row(sides.copy),
                               "dry_run": p["dry_run"], **sides.difference(*trees)}
    if p["dry_run"]:
        for key in ("choice", "expected_link_revision"):
            if key in p:
                invalid(key)
        return dict(result, link_revision=revision)
    if p.get("choice") not in ("realm", "mine"):
        invalid("choice")
    # MUTATION: skip this and test_the_realms_changed_copy_is_taken_or_not writes what nobody was shown.
    compare(p.get("expected_link_revision"), revision, "row_changed")
    if p["choice"] == "mine":
        keep_own(sides)
        return dict(result, archived_to=None)
    return dict(result, archived_to=take_into_own(sides, _as_shown, *trees))


def put_back(scope, p):
    """The person's version of a skill that gave way to the realm's (a row of ``kept_skills``, by its ``archived_to``)
    stands where it stood; what stands there now goes to the archive. Previewed, and refused once either moved."""
    kept = kept_version(scope.realm, text(p, "archived_to"))
    trees = tree_digest(kept.folder), tree_digest(kept.target)
    revision = seal("kept", scope.key, kept.archived_to, str(kept.target), *trees)
    result = scope.result() | {"skill": kept.place, "own": kept.own, "dry_run": p["dry_run"],
                               **folder_difference(kept.target, kept.folder, trees[1], trees[0])}
    if p["dry_run"]:
        if "expected_kept_revision" in p:
            invalid("expected_kept_revision")
        return dict(result, kept_revision=revision)
    # MUTATION: skip this and test_a_version_that_gave_way_is_put_back replaces what nobody was shown.
    compare(p.get("expected_kept_revision"), revision, "row_changed")
    return dict(result, archived_to=put_kept_back(kept, _as_shown, *trees))


def skills(name, scope, p, credential):
    from agent_runtime.realm_git import realm_has_clone
    realm = scope.realm
    if name == "skills.list":
        return scope.result() | dict(realm_id=realm.id, cloned=realm_has_clone(realm),
                                     skills=realm_folder_skills(realm.id))
    require_publish(realm, credential)
    pointer = _asked_pointer(p)
    source, destination, new = skill_share_plan(pointer, realm.id)
    # Another realm's pointers stay: its agents may not be this realm's to change.
    points = SkillRepoint() if pointer.realm_id else repoint_for_share(realm.id, pointer, new)
    tree = tree_digest(source)
    revision = seal("share", scope.key, str(pointer), str(source), str(destination), tree,
                    tips(sync_repo_path(realm)), sorted((str(path), digest(path)) for path in points.files))
    result = scope.result("install_references") | dict(old=skill_pointer_row(pointer), new=skill_pointer_row(new),
                                                      dry_run=p["dry_run"], copied=True)
    if p["dry_run"]:
        if "expected_share_revision" in p:
            invalid("expected_share_revision")
        return dict(result, share_revision=revision, agents_affected=points.agents,
                    workspaces_affected=len(points.workspaces))
    compare(p.get("expected_share_revision"), revision, "row_changed")

    def verify(folder):
        if tree_digest(folder) != tree:
            raise RealmSyncError("row_changed", "The skill changed during sharing.")

    with transaction(realm.id, "share", points.files):
        share_skill_into_realm(pointer, realm.id, repoint=points.write, verify=verify)
    return dict(result, agents_repointed=points.agents, workspaces_repointed=len(points.workspaces))
