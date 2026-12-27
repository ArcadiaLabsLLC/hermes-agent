"""``publish_realm_sync``: write the realm subtree, push, then record every family's baseline."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Collection, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

if TYPE_CHECKING:
    from agent_runtime.realm_membership import RealmSyncCredential

from agent_runtime.install_roots import roots
from agent_runtime.store import realm_path
from agent_runtime.vocabulary import Realm
from agent_runtime.store import RealmStore, realm_write_lock
from .preview import preview_checkout
from agent_runtime.realm_kit import RealmMembershipProvider, RealmSyncArtifact, RealmSyncError
from agent_runtime.vocabulary import canonicalize_text_bytes
from agent_runtime.realm_membership import host_refusal_reported
from agent_runtime.realm_membership import _authorize
from agent_runtime.realm_git import _git_state, _has_remote, _refresh_remote_tracking, sync_git
from agent_runtime.realm_sync.sync_repo import _ensure_sync_repo
from agent_runtime.realm_git import LookedFiles, _realm_subtree, team_marks, tell_the_team
from agent_runtime.realm_git import PushOutcome
from agent_runtime.realm_sync.persona_artifacts import (
    _assert_no_raw_profile_config,
    _assert_portable_artifacts,
    _flow_graph_row,
    _persona_instance_row,
    _persona_projection_row,
    _profile_files_row,
    _published_profile_file_hashes,
)
from agent_runtime.realm_kit import SyncFamily, is_realm_bookkeeping_path
from agent_runtime.realm_sync.artifacts import (
    _ResolvedPublish,
    _resolve_artifacts_with_projection,
    _workspaces_for_realm,
    artifact_kind_counts,
    skill_folder_artifacts,
)
from agent_runtime.realm_sync.agent_skills import (
    changed_places, refuse_changed_meanwhile, skills_to_ask_about, skills_with_content,
)
from agent_runtime.realm_sync.drift import skill_store_drift_items, store_drift_items
from agent_runtime.realm_sync.sidecar import (
    _append_realm_sync_event,
    _sync_result,
    _write_sync_metadata,
    _write_sync_sidecar,
    _write_timestamp,
)
from agent_runtime.realm_sync.pull_overwrite import _pulled_artifact_bytes
from agent_runtime.realm_sync.pull_receipt import last_pull_at
from agent_runtime.realm_sync.secret_scan import _assert_no_secret_artifacts, new_to_the_team
from agent_runtime.realm_sync.record_merge import STAMP_FIELDS
from agent_runtime.realm_sync.unsent import joined_unsent
from agent_runtime.realm_sync.held_documents import keep_held_documents, keep_held_profile_files, waiting_profile_paths
from agent_runtime.realm_sync.first_pull import clear_subtree_but_skills
from agent_runtime.realm_sync.workspace_changes import realm_published_in_clone

logger = logging.getLogger(__name__)

__layer__ = "lanes"
__all__ = [
    "BASELINE_FAMILIES",
    "PUBLISHER_TRAILER",
    "_notify_publish",
    "_publish_accounting",
    "_published_row",
    "_record_flow_graph_baseline",
    "_record_level_baseline",
    "_record_map_baseline",
    "_record_office_baseline",
    "_record_persona_config_baseline",
    "_record_persona_instance_baseline",
    "_record_profile_files_baseline",
    "_record_publish_baselines",
    "_stage_commit_and_push",
    "publish_realm_sync",
    "publish_set_changes",
]

#: The trailer naming who published a realm-sync commit: the member's Eternia public id.
PUBLISHER_TRAILER = "Eternia-Member"


@realm_write_lock()
def publish_realm_sync(
    realm_id: str,
    *,
    dry_run: bool = False,
    membership: RealmMembershipProvider | None = None,
    credential: RealmSyncCredential | None = None,
    agent_skills: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Publish this realm: stage the subtree, commit and push, record every
    family's baseline, account. A changed shared skill that is not known to be the person's
    stays here, named in ``held_agent_skills``, unless ``agent_skills`` (``{skill: content}``) says they were shown it
    as it is now. Each phase is its own function below. A push
    or fetch the git host refuses for its authorization is reported to the
    backend first (``host_refusal``, RT-REALM-SYNC-REPORTS-A-REJECTED-PUSH)."""

    realm = RealmStore().get(realm_id)
    if dry_run:
        _authorize(realm, "publish", membership, credential, preview=True)
        with preview_checkout(realm, credential) as repo:
            return _publish_realm_sync(realm, repo, dry_run=True, credential=credential, agent_skills=agent_skills)
    with host_refusal_reported(realm, credential):
        _authorize(realm, "publish", membership, credential)
        repo = _ensure_sync_repo(realm, credential=credential)
        return _publish_realm_sync(realm, repo, dry_run=False, credential=credential, agent_skills=agent_skills)


def _publish_realm_sync(realm, repo: Path, *, dry_run: bool, credential, agent_skills: Mapping[str, str] | None) -> dict[str, Any]:
    # Same fetch-first discipline as the status path: the ``sync_behind``
    # refusal below is only honest against a refreshed ``@{u}``. Without it a
    # remote-side change surfaced here as a failed push (mislabeled
    # ``sync_remote_unreachable``) instead of the typed pull-first refusal.
    # Best-effort — an unreachable remote falls through to the push's own error.
    _refresh_remote_tracking(repo, credential=credential)
    from agent_runtime.realm_git import verify_fetch
    verify_fetch(sync_git(repo))
    git = _git_state(repo)
    if git["conflicts"]:
        raise RealmSyncError("sync_conflict", "Realm sync repo has unresolved git conflicts.", safe_details={"conflicts": git["conflicts"]})
    if git["behind"] > 0:
        raise RealmSyncError("sync_behind", "Realm sync repo is behind its upstream; pull before publishing.", retryable=True, safe_details={"behind": git["behind"]})
    from agent_runtime.realm_sync.adoption import store_adopted

    if not store_adopted(repo, realm.id):
        # The clone holds a commit the store has not adopted (a pull that did not finish, or a clone
        # a read made before any pull): exporting the store now would write its older documents over
        # the team's (RT-REALM-STATUS-READS-AN-UNADOPTED-PULL-AS-UNPUBLISHED). A pull adopts it.
        raise RealmSyncError("sync_not_adopted", "This machine has fetched realm changes it has not applied yet; pull before publishing.", retryable=True, safe_details={})
    with joined_unsent(repo) as joined:
        result = _checked_publish(realm, repo, git, dry_run=dry_run, credential=credential, agent_skills=agent_skills)
    if joined:
        # Commits the realm never got became one, because one of them held a key: said, for its versions are gone here.
        result["unsent_commits_joined"] = joined
    return result


def _checked_publish(realm, repo: Path, git: dict[str, Any], *, dry_run: bool, credential,
                     agent_skills: Mapping[str, str] | None) -> dict[str, Any]:
    """The publish itself, over a clone that is up to date: checked, committed, pushed, accounted."""

    resolved = _resolve_artifacts_with_projection(realm.id)
    artifacts = resolved.artifacts
    subtree = _realm_subtree(repo, realm.id)
    # Before the scans below: the drift read gives a skill that an interrupted sync took away its folder back.
    contents = skills_with_content(realm.id, repo, skill_store_drift_items(realm.id))
    # Asked of what git has not committed, not only of what differs from the folder: a publish that broke off wrote there.
    uncommitted = _uncommitted_files(repo, subtree.relative_to(repo).as_posix())
    # MUTATION: leave ``uncommitted`` out and test_a_key_a_broken_off_publish_left_in_the_folder_stays_here reddens.
    looked = LookedFiles(realm.id, subtree=subtree)
    _assert_no_secret_artifacts(artifacts, leaving=new_to_the_team(artifacts, subtree) | uncommitted, looked=looked)
    _assert_no_raw_profile_config(artifacts)
    _assert_portable_artifacts(artifacts)
    # The realm's skills are not artifacts: they live in its skills folder and are committed in place
    # (RT-PKG-AN-AGENTS-SKILLS-POINT-AT-WHERE-EACH-SKILL-LIVES). The scan every artifact passes still covers
    # them, so a skill file holding a secret refuses the publish before anything is committed.
    # MUTATION: drop this scan and test_publish_secret_candidate_hard_fails reddens.
    # MUTATION: ask for every file and test_a_file_the_team_already_has_stops_nobody reddens.
    _assert_no_secret_artifacts(skill_folder_artifacts(subtree), leaving=uncommitted, looked=looked)
    # MUTATION: answer [] here and test_a_change_nobody_is_known_for_waits reddens.
    held = skills_to_ask_about(realm.id, contents, agent_skills or {})
    if dry_run:
        from agent_runtime.realm_git import sync_repo_path
        result = _sync_result(realm, "publish", "dry_run", artifacts, repo=sync_repo_path(realm), git=git, changed=False)
        result.update(_publish_accounting(resolved), held_agent_skills=held)
        return result

    # An office document the member did not change, or one a pull HELD for them to choose, is written
    # as the team copy has it (``publish_keep``; RT-REALM-PUBLISH-RESTAMPS-UNCHANGED-FILES and
    # TASK-REALM-DELETE-MEETS-AN-EDIT). The baselines below still read the store.
    from agent_runtime.realm_sync.publish_keep import keep_team_copies, keep_what_did_not_come_here

    resolved, held_files = keep_held_profile_files(realm.id, subtree, resolved)
    written = [*keep_held_documents(realm.id, subtree, resolved), *held_files]
    written = keep_team_copies(realm.id, _workspaces_for_realm(realm), subtree, written, visibility=resolved.visibility)
    # A workspace or realm field a pull HELD ships as the team has it until the member resolves it.
    from agent_runtime.realm_sync.record_merge import keep_team_fields, record_baselines_after_publish

    written = keep_what_did_not_come_here(realm, subtree, keep_team_fields(realm.id, written))
    changed, changed_paths = _stage_commit_and_push(
        realm, repo=repo, subtree=subtree, artifacts=written, credential=credential,
        held=held, contents=contents, looked=looked.used,
    )
    # A commit with no remote is no publish to tell of; a pull still asks for it (``published_before``).
    _write_timestamp(repo, "last_publish.txt" if _has_remote(repo) else "last_local_publish.txt")
    receipts = _record_publish_baselines(realm, resolved)
    record_baselines_after_publish(realm.id, written)
    warnings = _notify_publish(realm, repo=repo, artifacts=artifacts, credential=credential) if changed else []
    git_after = _git_state(repo)
    result = _sync_result(realm, "publish", "published", artifacts, repo=repo, git=git_after, changed=changed)
    pushed = _has_remote(repo) and (changed or git["ahead"] > git_after["ahead"])
    result["publication"] = "pushed" if pushed else ("committed_local" if changed else "unchanged")
    result["commit_sha"] = sync_git(repo).resolve("HEAD") if changed or pushed else None
    result.update(
        _publish_accounting(
            resolved,
            office_baseline=receipts.get(SyncFamily.OFFICE) or {"recorded": [], "refused": []},
        )
    )
    # H2 (additive): WHICH published paths moved, and the local drift the baselines
    # did not absorb — so "Published" can never read as "nothing left to publish"
    # while a row the operator edited is still drifted.
    result["changed_paths"] = changed_paths
    result["held_agent_skills"] = held
    result["changed_count"] = len(changed_paths)
    result["residual_drift"] = _residual_drift(realm, resolved, receipts)
    if warnings:
        result["warnings"] = warnings
    _write_sync_sidecar(realm, repo=repo, git=git_after, artifacts=artifacts, agent_state=resolved.agent_state,
                        workspace_statuses=result["workspace_statuses"], last_pull=last_pull_at(realm))
    _append_realm_sync_event(
        "realm.sync.published",
        realm,
        changed=changed,
        artifacts=len(artifacts),
    )
    return result


def _stage_commit_and_push(
    realm: Realm,
    *,
    repo: Path,
    subtree: Path,
    artifacts: list[RealmSyncArtifact],
    credential: RealmSyncCredential | None,
    held: list[str],
    contents: Mapping[str, str | None],
    looked: Collection[str] = (),
) -> tuple[bool, list[str]]:
    """Rewrite the realm subtree when its canonical bytes changed, then commit and
    push. Returns whether a commit was made, and the subtree-relative paths whose
    published bytes changed (added, changed or removed; ``manifest.json`` never).

    The skills folder (``<subtree>/skills``) is never rewritten: it is where the realm's skills live, edited
    in place, so what changed there is git's own answer (:func:`_skill_folder_changes`) and the commit
    carries it, a deleted skill folder included (RT-PKG-AN-AGENTS-SKILLS-POINT-AT-WHERE-EACH-SKILL-LIVES). The
    skills in ``held`` are left as they are: the commit names every other changed place of the subtree. ``looked``: the
    marks of the files sent on a member's word, added to the realm's own list."""

    subtree_rel = f"realms/{roots.safe_path_token(realm.id)}"
    desired = _desired_bytes(artifacts)
    # Content-aware change detection: only (re)write the subtree when the
    # canonical artifact bytes actually differ from what is already published.
    # manifest.json is excluded from this comparison because it carries a
    # volatile generated_at — a timestamp-only rewrite is never a real change.
    # What an earlier publish wrote here and never committed is a change too, though the bytes are the same by now.
    # MUTATION: leave ``left`` out and test_what_the_commit_held_beside_the_key_still_arrives reddens.
    left = {path for path in _uncommitted_files(repo, subtree_rel) if not path.startswith("skills/") and path != "manifest.json"}
    artifact_changes = left.union(_published_artifact_changes(subtree, desired))
    content_changed = bool(artifact_changes)
    # MUTATION: answer [] here and test_a_skill_edited_in_the_realm_folder_is_committed_by_the_next_publish reddens.
    skill_changes = [path for path in _skill_folder_changes(repo, realm)
                     if not any(path.startswith(f"skills/{skill}/") for skill in held)]
    changed_paths = sorted({*artifact_changes, *skill_changes})
    # The repo-root .gitattributes is materialized at the ensure chokepoint; make
    # sure a newly-introduced one still rides this publish even when no artifact
    # changed. It is never an artifact, so it skips the manifest + secret scan.
    # Only stage .gitattributes when it actually exists — its write is
    # best-effort, and ``git add`` errors on a pathspec that matches nothing.
    add_paths = [subtree_rel]
    if (repo / ".gitattributes").exists():
        add_paths.append(".gitattributes")
    git = sync_git(repo)
    gitattributes_pending = ".gitattributes" in add_paths and bool(git.changed([".gitattributes"]))
    listed = team_marks(subtree).union(looked)
    if content_changed:
        clear_subtree_but_skills(subtree)
        for artifact in artifacts:
            target = subtree / artifact.relative_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(desired[artifact.relative_path.replace("\\", "/")])
        _write_sync_metadata(subtree, realm=realm, artifacts=artifacts)
    told = tell_the_team(subtree, listed)
    if not (content_changed or skill_changes or gitattributes_pending or told):
        # Nothing new to commit is not "nothing to push": the loser of a publish race keeps its
        # own commit, and its pull merges it (RT-REALM-PUBLISH-RACE-SAYS-UNREACHABLE) — the store
        # then matches the subtree, so the next publish has no new bytes, and before this push it
        # answered "published" while the remote never got the member's work (seen live
        # 2026-11-13, w1113-publishrace: the clone stayed `ahead 2`).
        # MUTATION: drop this push and
        # test_the_publish_after_the_pull_carries_the_losers_own_commit_upstream reddens.
        if _has_remote(repo) and _git_state(repo)["ahead"]:
            _push_upstream(repo, credential=credential)
        return False, []
    # Looked up after the rewrite above. Named in the commit too: an earlier publish that broke off may have staged a
    # held skill.
    add_paths = [*changed_places(realm.id, repo, contents, held), *([".gitattributes"] if gitattributes_pending else [])]
    if not add_paths:
        return False, []
    git.add(add_paths)
    changed = bool(git.changed(add_paths))
    if changed:
        # Who published: the member's Eternia public id as a trailer, never a name or an address
        # (owner RULED 2026-11-14, RT-REALM-SYNC-COMMITS-NAME-NOBODY); the author stays the robot.
        member = credential.member_public_id if credential is not None else ""
        trailer = (f"{PUBLISHER_TRAILER}: {member}",) if member else ()
        before = git.resolve("HEAD")
        git.commit(f"Publish realm sync {realm.id}", trailer, paths=add_paths)
        try:
            # MUTATION: drop this check and test_a_skill_changed_while_it_is_committed_is_not_sent reddens.
            refuse_changed_meanwhile(realm.id, repo, contents, held)
        except RealmSyncError:
            git.uncommit(before)
            raise
        # The commit's subtree is the store's export: adopted by construction (``adoption``), and
        # recorded before the push, so a push that fails leaves the member's own commit adopted.
        from agent_runtime.realm_sync.adoption import record_adopted_head

        record_adopted_head(repo)
        if not realm.server_id and not _has_remote(repo):
            # A local realm whose sync repository has no remote (one that never had a personal repository, or
            # a server's realm you left: ``make_realm_local`` dropped its address): the commit IS the publish.
            # It used to raise ``sync_remote_unreachable`` after committing (RT-LOCAL-REALM-PUBLISH-SAYS-REMOTE-
            # UNREACHABLE). A server realm with no remote is still refused below: its copy is the team's.
            # MUTATION: drop this return and test_a_local_realm_with_no_remote_publishes_into_its_own_history reddens.
            return changed, changed_paths
        _push_upstream(repo, credential=credential)
    return changed, changed_paths if changed else []


def _uncommitted_files(repo: Path, subtree_rel: str) -> set[str]:
    return {change.path.removeprefix(f"{subtree_rel}/") for change in sync_git(repo).changed([subtree_rel], untracked_all=True)}


def _skill_folder_changes(repo: Path, realm: Realm) -> list[str]:
    """The subtree-relative paths git reports changed in the realm's skills folder: edited, added
    (untracked, listed file by file) or deleted since the clone's ``HEAD``."""

    subtree_rel = f"realms/{roots.safe_path_token(realm.id)}"
    changes = sync_git(repo).changed([f"{subtree_rel}/skills"], untracked_all=True)
    return sorted({change.path.removeprefix(f"{subtree_rel}/") for change in changes})


def _push_upstream(repo: Path, *, credential: RealmSyncCredential | None = None) -> None:
    """Push the sync repo's branch, telling a lost race apart from an unreachable remote."""

    git = sync_git(repo)
    try:
        # No upstream yet (a personal repo adopted empty, p10-work §2.6): set it.
        report = git.push(credential, set_upstream=git.upstream() is None)
    except RealmSyncError as exc:
        raise RealmSyncError("sync_remote_unreachable", "Realm sync publish committed locally but could not push upstream.", retryable=True, safe_details=exc.safe_details) from exc
    if report.outcome is PushOutcome.REJECTED:
        # A REJECTED push is not an unreachable remote: another member published into this
        # realm between our fetch and our push, and the cure is to pull, not to go looking
        # at the network (RT-REALM-PUBLISH-RACE-SAYS-UNREACHABLE — the mislabel sent the
        # loser of every race to the wrong layer; the fetch-first discipline at the top of
        # ``publish_realm_sync`` NARROWS that window, it never closed it). The commit stands
        # either way: the pull merges it and the next publish carries it.
        # MUTATION: drop this branch and
        # test_the_loser_of_a_publish_race_is_told_to_pull_and_its_pull_reconciles reddens
        # at ``sync_push_rejected``.
        raise RealmSyncError(
            "sync_push_rejected",
            "Another member published to this realm first; pull before publishing again.",
            retryable=True,
            safe_details=dict(report.safe_details),
        )


def _publish_accounting(resolved: _ResolvedPublish, *, office_baseline: dict[str, Any] | None = None) -> dict[str, Any]:
    """The publish envelope's family rows. ``office_baseline`` is ``None`` on a
    dry run, and that is the only difference between the two shapes: a dry run
    records no baseline and publishes nothing, so it carries neither the office
    ``baseline`` receipt nor the level/map ``published`` lists."""

    published = office_baseline is not None
    rows: dict[str, Any] = {
        "persona_projection": _persona_projection_row(resolved.projection, resolved.bound_profiles),
        "profile_files": _profile_files_row(resolved.artifacts, resolved.profile_files_withheld),
    }
    # Additive publish accounting for the office family: which workspaces did
    # not travel at all and why, and which of the ones that did got their
    # baseline recorded. A workspace that publishes nothing because a file would
    # not decode is a fact the operator must be able to READ — the alternative,
    # a quiet partial publish, is what turns one quarantined file here into desk
    # removals on every peer.
    rows["office_sync"] = {"refused": list(resolved.office_refused or [])}
    if published:
        rows["office_sync"]["baseline"] = office_baseline
    # Additive, and emitted whether or not this realm publishes a level (or a
    # map): an omitted key cannot tell "this realm ships no level" apart from
    # "this ack came from a hermes that has no level family", and the
    # launcher's skew rule needs both — the same argument the two projections
    # below already carry.
    rows["level_sync"] = _published_row(resolved.level_hashes, resolved.level_refused, published=published)
    rows["map_sync"] = _published_row(resolved.map_hashes, resolved.map_refused, published=published)
    rows["prefab_sync"] = _published_row(resolved.prefab_hashes, resolved.prefab_refused, published=published)
    rows["lens_recipe_sync"] = _published_row(
        resolved.lens_recipe_hashes, resolved.lens_recipe_refused, published=published
    )
    if resolved.instance_projection is not None:
        rows["persona_instance_projection"] = _persona_instance_row(
            resolved.instance_projection, resolved.instance_rows_unreadable
        )
    if resolved.flow_graph_projection is not None:
        rows["flow_graph_projection"] = _flow_graph_row(resolved.flow_graph_projection)
    return rows


def _published_row(hashes: Any, refused: Any, *, published: bool) -> dict[str, Any]:
    row: dict[str, Any] = {"published": sorted(hashes or {})} if published else {}
    row["refused"] = list(refused or [])
    return row


# ── the per-family baseline records, and the table that runs them ─────────────
#
# Every family records what it just shipped as its never-synced baseline, so my
# own publish never comes back as a pull conflict (a HOLD on bytes I shipped).
# Each record is best-effort: a baseline is a receipt and never fails a publish,
# and ``_record_publish_baselines`` is the one place that says so.


def _record_office_baseline(realm: Realm, resolved: _ResolvedPublish) -> dict[str, Any] | None:
    # Per workspace (tokens resolved from the local office dirs that contributed
    # artifacts). Its receipt is the only one the publish envelope carries.
    from agent_runtime.realm_families import OfficeBaselineSummary, record_office_hashes

    published_office_workspaces = sorted({
        artifact.source.parent.parent.name if artifact.kind == SyncFamily.OFFICE_ACTOR else artifact.source.parent.name
        for artifact in resolved.artifacts
        if artifact.kind in (SyncFamily.OFFICE, SyncFamily.OFFICE_ACTOR)
    })
    if not published_office_workspaces:
        return None
    summary = OfficeBaselineSummary(recorded=published_office_workspaces, refused=[])
    return record_office_hashes(realm.id, resolved.office_hashes, summary, resolved.visibility).as_dict()


def _record_persona_config_baseline(realm: Realm, resolved: _ResolvedPublish) -> None:
    from agent_runtime.realm_families import update_persona_config_baseline_after_publish

    update_persona_config_baseline_after_publish(realm.id, resolved.projection)


def _record_profile_files_baseline(realm: Realm, resolved: _ResolvedPublish) -> None:
    # MEMORY.md / core context / persona prompts: my own publish never comes back
    # as a pull hold.
    from agent_runtime.realm_families import update_profile_artifact_baseline_after_publish

    update_profile_artifact_baseline_after_publish(realm.id, _published_profile_file_hashes(resolved.artifacts))


def _record_persona_instance_baseline(realm: Realm, resolved: _ResolvedPublish) -> None:
    # Without it a publisher who then pulls sees every row they just shipped as
    # locally-edited-and-remotely-changed, i.e. a HOLD on their own publish.
    from agent_runtime.realm_families import update_persona_instance_baseline_after_publish

    if resolved.instance_projection is not None:
        update_persona_instance_baseline_after_publish(realm.id, resolved.instance_projection)


def _record_flow_graph_baseline(realm: Realm, resolved: _ResolvedPublish) -> None:
    # It matters more for the CANVAS: a held record is an absence; a held DRAWING
    # is a conflict sidecar over content nobody disagreed about.
    from agent_runtime.realm_families import update_flow_graph_baseline_after_publish

    if resolved.flow_graph_projection is not None:
        update_flow_graph_baseline_after_publish(realm.id, resolved.flow_graph_projection)


def _record_level_baseline(realm: Realm, resolved: _ResolvedPublish) -> None:
    # A level merges at WHOLE-DOCUMENT granularity, so a two-sided divergence is
    # a HOLD with a conflict sidecar — without this the publisher's very next
    # pull hands them a held environment over the bytes they just shipped.
    from agent_runtime.realm_families import update_level_baseline_after_publish

    if resolved.level_hashes:
        update_level_baseline_after_publish(realm.id, dict(resolved.level_hashes))


def _record_map_baseline(realm: Realm, resolved: _ResolvedPublish) -> None:
    # The level family's discipline for the level family's reason: a held
    # catalogue over the bytes the publisher just shipped.
    from agent_runtime.realm_families import update_map_baseline_after_publish

    if resolved.map_hashes:
        update_map_baseline_after_publish(realm.id, dict(resolved.map_hashes))


def _record_prefab_baseline(realm: Realm, resolved: _ResolvedPublish) -> None:
    # Also when nothing is shared any more: what was taken back has left the realm now.
    from agent_runtime.office import update_prefab_baseline_after_publish

    update_prefab_baseline_after_publish(realm.id, dict(resolved.prefab_hashes))


def _record_lens_recipe_baseline(realm: Realm, resolved: _ResolvedPublish) -> None:
    # The prefab family's discipline: a held recipe over the bytes just shipped.
    from agent_runtime.lens import update_lens_recipe_baseline_after_publish

    if resolved.lens_recipe_hashes:
        update_lens_recipe_baseline_after_publish(realm.id, dict(resolved.lens_recipe_hashes))


#: Every family whose baseline a publish records, in the order they are
#: recorded. ``_record_publish_baselines`` iterates this and nothing else. The
#: skill family keeps no baseline: git's ``HEAD`` of the skills folder is its baseline.
BASELINE_FAMILIES: Final[tuple[tuple[SyncFamily, Callable[[Realm, _ResolvedPublish], Any]], ...]] = (
    (SyncFamily.OFFICE, _record_office_baseline),
    (SyncFamily.PERSONA_CONFIG, _record_persona_config_baseline),
    (SyncFamily.PROFILE_FILE, _record_profile_files_baseline),
    (SyncFamily.PERSONA_INSTANCE, _record_persona_instance_baseline),
    (SyncFamily.FLOW_GRAPH, _record_flow_graph_baseline),
    (SyncFamily.LEVEL, _record_level_baseline),
    (SyncFamily.MAP, _record_map_baseline),
    (SyncFamily.PREFAB, _record_prefab_baseline),
    (SyncFamily.LENS_RECIPE, _record_lens_recipe_baseline),
)


def _record_publish_baselines(realm: Realm, resolved: _ResolvedPublish) -> dict[SyncFamily, Any]:
    """Run every family's baseline record: ``{family: receipt}``, ``None`` for a
    family whose record raised."""

    receipts: dict[SyncFamily, Any] = {}
    for family, record in BASELINE_FAMILIES:
        try:
            receipts[family] = record(realm, resolved)
        except Exception:  # baseline is best-effort; never fail publish
            receipts[family] = None
    return receipts


def _notify_publish(realm: Realm, *, repo: Path, artifacts: list[RealmSyncArtifact], credential: RealmSyncCredential | None) -> list[dict[str, Any]]:
    """Best-effort counts-only publish notification (Stage 43 C4).

    A notify failure is downgraded to a ``warnings[]`` entry on the success
    envelope — the publish itself already landed and must not be failed.
    """
    if credential is None or not credential.has_backend_realm:
        # A local realm's credential (``local:<id>``) has no backend realm row,
        # so there is no notify route and no ``realm:`` channel to fan out on.
        return []
    commit = sync_git(repo).resolve("HEAD") or ""
    counts = artifact_kind_counts(artifacts)
    from agent_runtime.realm_membership import notify_realm_published

    try:
        notify_realm_published(credential, realm.id, commit=commit, artifact_counts=counts)
    except RealmSyncError as exc:
        return [
            {
                "code": "sync_notify_failed",
                "message": "Publish succeeded but the backend publish notification failed; members will not receive a realtime update signal.",
                "retryable": bool(exc.retryable),
            }
        ]
    return []


def _desired_bytes(artifacts: list[RealmSyncArtifact]) -> dict[str, bytes]:
    """What the publish writes, by subtree-relative path.

    Canonicalized to LF at this single write/copy chokepoint (binary assets pass
    through untouched — see ``canonicalize_text_bytes``). The store lane writes
    CRLF on Windows while the pull lane writes LF; copying those raw bytes made
    every publish a whole-file EOL churn and reported changed=true on no-op runs."""

    return {
        artifact.relative_path.replace("\\", "/"): canonicalize_text_bytes(artifact.read_bytes())
        for artifact in artifacts
    }


def publish_set_changes(
    realm: Realm,
    repo: Path,
    artifacts: list[RealmSyncArtifact],
    *,
    counted_elsewhere: frozenset[str] = frozenset(),
) -> list[str]:
    """The subtree paths this machine's next publish would add, rewrite or remove,
    by the publish's OWN compare (:func:`_published_artifact_changes` over
    :func:`_desired_bytes`) — the answer to "is anything waiting to publish" that
    cannot forget a family, because it is the set the publish writes.

    ``realm sync status`` asks this for ``unpublished_changes``: the status used to
    OR a hand-kept list of families, so a family publish writes and that list
    forgot (the workspace slot documents, RT-REALM-SLOTS-ADDED-WAIT-UNSEEN-UNTIL-
    A-HAND-PUBLISH; the workspace leave before it) stayed invisible to the sheet,
    its prompt and auto-publish. ``[]`` for a realm this clone never published
    (``realm_published_in_clone``): a device-only realm has no team copy to differ
    from and must not read "unpublished".

    A byte compare is right only where the bytes are the change. Four answers
    are narrower, each because a MEMBER who changed nothing differs in bytes
    (RT-REALM-MEMBER-TOLD-UNPUBLISHED-OVER-A-WORKSPACE-NEVER-SHARED):

    * a path whose family is in ``counted_elsewhere`` is left to that family's own
      compare — the status's rows, which compare content, where a pulled
      office row differs in bytes only by ``updated_by: realm_sync``. A family no
      caller names is counted here, so the next family a publish learns still is;
    * the realm record counts only when pulling the team's copy would not leave
      this machine's record as it is (:func:`_realm_record_waits`): the pull keeps
      the authority fields, ``sync_manifest_ref`` and ``archived`` local and
      unions the ledgers, so those never wait;
    * a slot document that differs only in a machine's ``machines.<id>`` report
      does not count (owner RULED 2026-11-16,
      ``workspace_slots_sync.without_machine_reports``); the publish itself still
      copies it verbatim;
    * a shipped agent's profile file the team copy holds and this publish does not
      send (an older build's upload, ``bundled_agents.realm.is_shipped_profile_path``)
      does not count; the next real publish removes it.
    """

    if not realm_published_in_clone(repo, realm.id):
        return []
    from agent_runtime.realm_families import PUBLISHED_ROOT as SLOTS_ROOT, without_machine_reports
    from agent_runtime.agents import is_shipped_profile_path

    subtree = _realm_subtree(repo, realm.id)
    desired = _desired_bytes(artifacts)
    kinds = {artifact.relative_path.replace("\\", "/"): str(artifact.kind) for artifact in artifacts}
    kind_of_root = {_path_root(rel): kind for rel, kind in kinds.items()}
    # The skills folder is no artifact: its paths are git's answer, and their family is the skill family.
    kind_of_root["skills"] = SyncFamily.SKILL
    realm_rel = f"store/realms/{roots.safe_path_token(realm.id)}.json"

    from agent_runtime.realm_sync.publish_keep import keep_what_did_not_come_here

    stays = {artifact.relative_path for artifact in keep_what_did_not_come_here(realm, subtree, artifacts)} - desired.keys()
    stays |= waiting_profile_paths(realm.id, subtree)

    def _counts(rel: str) -> bool:
        if rel in stays:
            return False  # not this computer's, and left to the realm by a publish
        kind = kinds.get(rel) or kind_of_root.get(_path_root(rel))
        # MUTATION: drop this test and
        # test_a_member_reads_nothing_waiting_while_the_owner_lists_a_workspace_it_deleted reddens.
        if kind in counted_elsewhere:
            return False
        # A shipped agent's SOUL or memory an older build published: no publish sends one, so it is
        # not this member's change; the next real publish drops it from the team copy
        # (RT-SHIPPED-NEKO-FILES-LISTED-AS-CHANGES-TO-PUSH). MUTATION: drop this test and
        # test_a_shipped_agents_older_files_in_the_team_copy_are_not_changes_to_push reddens.
        if rel not in desired and is_shipped_profile_path(rel):
            return False
        if rel == realm_rel:
            return _realm_record_waits(realm, subtree / rel, desired.get(rel))
        if not rel.startswith(f"{SLOTS_ROOT}/"):
            return True
        # A slot document whose only difference is a machine's report waits for the next real
        # publish (owner RULED 2026-11-16).
        published = subtree / rel
        return without_machine_reports(desired.get(rel)) != without_machine_reports(
            published.read_bytes() if published.is_file() else None)

    changes = {*_published_artifact_changes(subtree, desired), *_skill_folder_changes(repo, realm)}
    return [rel for rel in sorted(changes) if _counts(rel)]


def _path_root(rel: str) -> str:
    """A subtree path's family root: ``store/<family>`` under ``store/``, else its first segment
    (``skills``). How a path the clone holds and this machine no longer ships finds its family."""

    parts = rel.split("/")
    return "/".join(parts[:2]) if parts[0] == "store" else parts[0]


def _realm_record_waits(realm: Realm, published: Path, desired: bytes | None) -> bool:
    """Whether this machine's realm record carries something the team's copy does not: the record
    the pull would make of the team's copy (``pull_overwrite._pulled_artifact_bytes``, which keeps this
    machine's authority fields, ``sync_manifest_ref`` and ``archived`` and unions the ledgers) is not
    the record this machine would publish. ``archived`` never travels, so it is not compared."""

    if desired is None or not published.is_file():
        return True
    artifact = RealmSyncArtifact(
        kind=SyncFamily.REALM, source=published, relative_path=published.name, destination=realm_path(realm.id)
    )
    try:
        pulled = json.loads(_pulled_artifact_bytes(artifact, realm=realm))
        mine = json.loads(desired)
    except (OSError, ValueError):
        return True
    if not isinstance(pulled, dict) or not isinstance(mine, dict):
        return pulled != mine
    pulled.pop("archived", None)
    mine.pop("archived", None)
    # A stamp is never a member's edit (``record_merge``'s rule): a record whose only difference is its
    # ``updated_at`` (a workspace that only passed through re-stamped it,
    # MC-REALM-A-WORKSPACE-THAT-ONLY-PASSED-THROUGH-ASKS-TO-BE-PUBLISHED) has nothing for the team.
    # MUTATION: drop this loop and test_a_workspace_that_only_passed_through_leaves_the_realm_in_sync reddens.
    for stamp in STAMP_FIELDS:
        pulled.pop(stamp, None)
        mine.pop(stamp, None)
    # MUTATION: compare the bytes instead and
    # test_a_member_reads_nothing_waiting_while_the_owner_lists_a_workspace_it_deleted reddens.
    return pulled != mine


def _published_artifact_changes(subtree: Path, desired: dict[str, bytes]) -> list[str]:
    """The subtree-relative paths whose canonical published bytes differ from what
    is already in the realm subtree — added, changed or removed — sorted, ignoring
    manifest.json (its ``generated_at`` is volatile).

    ``desired`` is canonical (LF); the on-disk bytes are compared RAW, so a legacy
    CRLF subtree triggers a one-time LF migration on the next publish while an
    already-canonical subtree is a true no-op (no rewrite, no commit)."""
    existing: dict[str, bytes] = {}
    if subtree.exists():
        for path in subtree.rglob("*"):
            rel = path.relative_to(subtree).as_posix()
            # The skills folder is never an artifact (``_skill_folder_changes`` reads it from git).
            if path.is_file() and not is_realm_bookkeeping_path(rel) and not rel.startswith("skills/"):
                existing[rel] = path.read_bytes()
    return sorted(rel for rel in existing.keys() | desired.keys() if existing.get(rel) != desired.get(rel))


#: Store-drift family -> the ``BASELINE_FAMILIES`` row whose record absorbs it.
_BASELINE_FAMILY_OF_DRIFT: Final[dict[str, SyncFamily]] = {
    SyncFamily.OFFICE_SURFACE: SyncFamily.OFFICE,
    SyncFamily.OFFICE_ACTOR: SyncFamily.OFFICE,
    SyncFamily.PERSONA_DEFINITION: SyncFamily.PERSONA_CONFIG,
    SyncFamily.PERSONA_INSTANCE: SyncFamily.PERSONA_INSTANCE,
    SyncFamily.FLOW_GRAPH: SyncFamily.FLOW_GRAPH,
}


def _residual_drift(realm: Realm, resolved: _ResolvedPublish, receipts: dict[SyncFamily, Any]) -> list[dict[str, str]]:
    """The store-drift rows still present after this publish recorded its baselines,
    each with WHY: ``baseline_write_failed`` (its family's record raised),
    ``baseline_refused`` (its container was refused by the scan or the record), or
    ``not_in_publish_set`` (the publish did not ship it). Best-effort: a walk that
    fails reports nothing rather than failing a publish that already landed."""

    refused: dict[SyncFamily, set[str]] = {
        SyncFamily.OFFICE: {
            str(row.get("workspace_id") or "")
            for row in [*(resolved.office_refused or ()), *((receipts.get(SyncFamily.OFFICE) or {}).get("refused") or ())]
            if isinstance(row, dict)
        },
    }
    try:
        items = store_drift_items(realm.id, _workspaces_for_realm(realm))
    except Exception:  # accounting never fails a landed publish
        logger.exception("residual drift walk failed after publish for realm %s", realm.id)
        return []
    rows = []
    for item in items:
        family = _BASELINE_FAMILY_OF_DRIFT.get(item.family)
        if family is not None and family in receipts and receipts[family] is None:
            reason = "baseline_write_failed"
        elif family is not None and item.container and item.container in refused.get(family, set()):
            reason = "baseline_refused"
        else:
            reason = "not_in_publish_set"
        rows.append({**item.as_dict(), "reason": reason})
    return rows
