"""The realm's sync repository on this machine: where it is, how it is made and kept, and its skills folder.

``_ensure_sync_repo`` clones or inits the realm's own clone (``sync_repo_path``), follows a server realm's
moved repository, adopts a personal realm's backup remote, and keeps the LF pin and the skills-folder excludes
in it. ``_pull_remote_into_repo`` brings the team's copy in past the pin hermes itself writes.
"""

from __future__ import annotations

from collections.abc import Sequence
from contextvars import ContextVar
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from agent_runtime.realms.membership.realm_membership import RealmSyncCredential

from agent_runtime.install_roots import roots
from agent_runtime.realms.locations import realm_sync_clone_dir
from agent_runtime.vocabulary import Realm
from agent_runtime.realms.sync.realm_sync.git_plumbing import _credential_git_config, _git_state, _merge_remote, sync_git
from agent_runtime.realms.sync.realm_sync.git_redaction import _redact_text, scrub_config_values
from agent_runtime.realms.sync.realm_sync.models import (
    RealmSyncError,
    _REALM_SYNC_GITATTRIBUTES,
    _REALM_SYNC_GITATTRIBUTES_MARKER,
)

__layer__ = "stores"
__all__ = [
    "_adopt_credential_remote",
    "_adopt_local_remote",
    "_ensure_repo_gitattributes",
    "_ensure_skill_folder_excludes",
    "_ensure_sync_repo",
    "_looks_like_remote",
    "_pull_remote_into_repo",
    "_realm_subtree",
    "is_skill_folder_junk",
    "realm_has_clone",
    "realm_skills_dir",
    "sync_repo_path",
]


def _ensure_sync_repo(realm: Realm, *, credential: RealmSyncCredential | None = None) -> Path:
    _take_server_credential_url(realm, credential)
    return prepare_repo(realm, sync_repo_path(realm), credential)


def prepare_repo(realm, repo: Path, credential) -> Path:
    """Prepare only the caller's designated checkout, which can be disposable."""
    if not (repo.exists() and (repo / ".git").exists()):
        if _looks_like_remote(str(realm.sync_manifest_ref or "")):
            repo.parent.mkdir(parents=True, exist_ok=True)
            sync_git(repo).clone(str(realm.sync_manifest_ref), credential)
        else:
            repo.mkdir(parents=True, exist_ok=True)
            sync_git(repo).init()
    _adopt_credential_remote(realm, repo, credential)
    _follow_server_repository(realm, repo, credential)
    _ensure_repo_gitattributes(repo)
    # MUTATION: drop this call and test_junk_in_a_realm_skills_folder_is_never_published_nor_drift reddens.
    _ensure_skill_folder_excludes(repo)
    return repo


def _take_server_credential_url(realm: Realm, credential: RealmSyncCredential | None, *, persist=True) -> None:
    """A server realm's brokered credential names the repository it syncs with today: its ``git_url`` becomes
    the realm's ``sync_manifest_ref`` (a re-adopt writes the same). The ref of a remote is not the clone's
    key (``sync_repo_path`` keys it by the realm's id), so the clone stays where it is and follows
    (``_follow_server_repository``). A pinned local-path ref is the member's own and is left alone."""

    if not realm.server_id or credential is None or not credential.admits_realm(realm):
        return
    url, ref = credential.git_url, str(realm.sync_manifest_ref or "")
    if not _looks_like_remote(url) or ref == url or (ref and not _looks_like_remote(ref)):
        return
    realm.sync_manifest_ref = url
    from agent_runtime.store import RealmStore

    if persist:
        RealmStore().save(realm, emit_event=False)


def _follow_server_repository(realm: Realm, repo: Path, credential: RealmSyncCredential | None) -> None:
    """A server realm whose repository moved: its clone follows to the new one, keeping unpublished work.

    The clone is made once, from the ``git_url`` of the day, and its ``origin`` was never looked at again: a
    server that connected another repository (``subject_git_host`` connect/disconnect announce nothing) kept
    every member publishing into, and pulling from, the old one (backend REALM-OWN-REPO-CHANGE-NOT-ANNOUNCED,
    its hermes half). A clone whose ``origin`` names another repository than the realm's ref (which
    ``_take_server_credential_url`` has already moved) is re-pointed through ``git_remote_adopt.adopt_remote``:
    an empty new repository takes the clone's history (unpublished commits included), a new repository that
    shares it is simply tracked, an unrelated one is merged only when the two touch no common path, and
    otherwise the verb refuses ``sync_remote_diverged`` with nothing lost (the old ``origin`` is put back, so
    the next verb tries again). Branches and the working tree are never reset; only ``origin`` and its
    tracking refs are replaced.

    It never PUSHES (RT-REALM-SYNC-PULL-PUBLISHES-INTO-A-MOVED-REPO, seen live 2026-11-14): every verb runs it
    — a status read ("Check now"), a dry-run Pull and a Pull, each authorised as that verb, never as publish —
    and an empty new repository used to be seeded here with the member's unpublished commits, under "Ask me
    first" too. The clone now only tracks the new ``origin``; its commits read ``ahead`` (``_git_state``) and
    reach the new repository through the member's own Publish, an empty new repository included (owner RULED
    2026-11-14: a Pull, a status read and a dry run never push; following a move only re-points and fetches)."""

    if not realm.server_id:
        return
    url = str(realm.sync_manifest_ref or "")
    if not _looks_like_remote(url):
        return
    git = sync_git(repo)
    origin = git.remote_url("origin")
    if not origin:
        return  # never a server clone (a pinned or re-keyed repo): not this function's to give a remote
    if origin == url:
        return
    branch = git.current_branch() or _LOCAL_REALM_BRANCH
    # ``remote_remove`` drops the OLD repository's tracking refs with it: a stale ``origin/<branch>`` left
    # behind would read as the new repository's tip.
    git.remote_remove("origin")
    from agent_runtime.workspaces import AdoptRefused, adopt_remote

    config = _credential_git_config(credential)
    try:
        adopt_remote(repo, url, branch=branch, merge_unrelated_if_disjoint=True, push_into_empty=False,
                     git=git, auth=credential)
    except AdoptRefused as exc:
        # Put the old ``origin`` back, so the next verb sees the move again and retries it.
        git.remote_remove("origin", missing_ok=True)
        try:
            git.remote_add("origin", origin)
        except RealmSyncError:
            pass
        detail = _redact_text(scrub_config_values(exc.detail, config))
        code = _ADOPT_REFUSAL_CODES.get(exc.reason, "sync_remote_unreachable")
        if code == "sync_remote_unreachable" and "authentication" in detail.lower():
            code = "sync_auth_failed"
        raise RealmSyncError(
            code,
            "The realm's repository moved, and this machine's copy could not follow it yet.",
            retryable=exc.reason in {"fetch_failed", "push_failed"},
            safe_details={"adopt_reason": exc.reason, "detail": detail, "stderr": detail},
        ) from exc


#: The personal repo's one branch: every machine of the player meets on it.
_LOCAL_REALM_BRANCH = "main"

#: ``AdoptRefused.reason`` -> the ``RealmSyncError`` code a sync verb answers with.
_ADOPT_REFUSAL_CODES = {
    "remote_diverged": "sync_remote_diverged",
    "url_mismatch": "sync_remote_mismatch",
    "fetch_failed": "sync_remote_unreachable",
    "push_failed": "sync_remote_unreachable",
    "not_a_repo": "sync_remote_unreachable",
}


def _adopt_credential_remote(realm: Realm, repo: Path, credential: RealmSyncCredential | None) -> None:
    """A ``local:`` credential's ``git_url`` becomes the realm's ``sync_manifest_ref``
    and the realm's own sync repo's ``origin`` (p10-work §2.6, ``REALM-LOCAL-REMOTE-FROM-CREDENTIAL``).

    The mirror of ``realm_membership.adopt_realms`` for a server-less realm, plus the
    ``git remote add`` a clone never needed: through ``git_remote_adopt.adopt_remote``,
    which leaves an empty personal repo empty for Publish to fill, takes the remote into an empty local
    one, and merges another machine's unrelated history only when the two touch no common
    path (owner RULED 2026-10-19). Server realms and course credentials never enter (the
    subject check). The ref is moved only when that does not move the repo
    (``sync_repo_path`` keys an empty or remote ref by the realm's id; a pinned local-path ref
    keeps its repo and still gains the remote)."""

    from agent_runtime.realms.membership.realm_membership import CredentialSubject

    if credential is None or credential.subject is not CredentialSubject.LOCAL_REALM:
        return
    if not credential.admits_realm(realm):
        return
    _adopt_local_remote(realm, repo, credential.git_url, credential=credential)


def _adopt_local_remote(realm: Realm, repo: Path, url: str, *, credential: RealmSyncCredential | None = None) -> None:
    """``url`` becomes a server-less realm's ``sync_manifest_ref`` and ``repo``'s ``origin``.

    The ONE adoption path: a ``local:`` credential's ``git_url`` and ``harness realm sync
    remote set`` (``remote.set_realm_backup_remote``) both come through here.

    It never PUSHES (RT-LOCAL-REALM-STATUS-READ-PUSHES-INTO-AN-EMPTY-BACKUP-REPO; owner RULED 2026-11-14,
    superseding the 2026-10-19 seeding allowance): every verb runs it — a status read ("Check now"), a dry-run
    Pull, a Pull, a remote set — and an EMPTY backup repo is filled only by the member's own Publish. The
    clone's unpushed commits read ``ahead`` (``_git_state``'s no-upstream arm) until then."""

    if str(realm.sync_manifest_ref or "") != url:
        previous = realm.sync_manifest_ref
        realm.sync_manifest_ref = url
        if sync_repo_path(realm) == repo:
            from agent_runtime.store import RealmStore

            RealmStore().save(realm, emit_event=False)
        else:
            realm.sync_manifest_ref = previous
    from agent_runtime.workspaces import AdoptRefused, adopt_remote

    _align_branch(repo, _LOCAL_REALM_BRANCH)
    config = _credential_git_config(credential)
    try:
        adopt_remote(repo, url, branch=_LOCAL_REALM_BRANCH, merge_unrelated_if_disjoint=True, push_into_empty=False,
                     git=sync_git(repo), auth=credential)
    except AdoptRefused as exc:
        detail = _redact_text(scrub_config_values(exc.detail, config))
        code = _ADOPT_REFUSAL_CODES.get(exc.reason, "sync_remote_unreachable")
        if code == "sync_remote_unreachable" and "authentication" in detail.lower():
            code = "sync_auth_failed"
        raise RealmSyncError(
            code,
            "Could not adopt the realm's personal sync repository as origin.",
            retryable=exc.reason in {"fetch_failed", "push_failed"},
            safe_details={"adopt_reason": exc.reason, "detail": detail},
        ) from exc


def _align_branch(repo: Path, branch: str) -> None:
    """Name the local branch ``branch`` so ``push``/``@{u}`` match it under
    ``push.default=simple`` (a plain ``git init`` may have named it ``master``)."""

    git = sync_git(repo)
    current = git.current_branch()
    if not current or current == branch:
        return
    git.rename_branch(branch)


def _ensure_repo_gitattributes(repo: Path) -> None:
    """Materialize the LF line-ending pin at the realm sync repo root.

    Idempotent: rewrites only the file we manage (identified by our marker) and
    respects any foreign ``.gitattributes`` a repo already carries. It is written
    here but committed by ``publish_realm_sync`` (it rides the same publish lane
    as the realm subtree). Best-effort — a write failure never fails the sync
    verb (the publisher still canonicalizes bytes to LF regardless)."""
    path = repo / ".gitattributes"
    desired = _REALM_SYNC_GITATTRIBUTES.encode("utf-8")
    try:
        if path.exists():
            existing = path.read_bytes()
            if existing == desired:
                return
            if _REALM_SYNC_GITATTRIBUTES_MARKER not in existing:
                return  # respect a foreign .gitattributes; only manage our own
        path.write_bytes(desired)
    except OSError:
        return


def _pull_remote_into_repo(repo: Path, *, credential: RealmSyncCredential | None = None) -> tuple[str, ...]:
    """``git pull``, past the one untracked file hermes itself writes.

    Fast-forward while the local branch only TRAILS the remote — the ordinary case. A branch
    that has DIVERGED (a publish of ours the remote never took, because another member won
    the race) is merged instead: ``--ff-only`` aborts there, and that abort is what left the
    loser of a publish race stuck, since the one verb that could get it unstuck answered
    ``sync_remote_unreachable`` and the reconciliation every pull applier already runs — the
    inbox/HOLD and the conflict sidecar — was never reached
    (RT-REALM-PUBLISH-RACE-SAYS-UNREACHABLE; owner RULED 2026-11-13). No lock, no retry loop
    and no new reconciliation layer: documents that do not collide merge, and a collision on
    one document is git's conflict, answered with the ``sync_conflict`` the sync verbs
    already carry for exactly that state instead of the network's code.

    ``_ensure_repo_gitattributes`` writes the pin UNTRACKED into a clone made while the remote held
    none (it is committed only by a publish). Once another member publishes theirs, git refuses the
    fast-forward — "untracked working tree files would be overwritten by merge: .gitattributes" —
    and every later pull and publish of that clone fails (RT-REALM-PULL-FAILS-ON-CLONE-MADE-BEFORE-
    FIRST-PUBLISH). The untracked copy is ours to drop when it carries our marker: the incoming
    commit brings the tracked one, and the pin is re-materialized after (a remote that tracks none
    gets the untracked copy back). A foreign untracked ``.gitattributes`` is left for git to refuse.

    Answers the repository paths whose local change a diverged merge dropped for the team's copy
    (``_merge_remote``); ``()`` for a fast-forward.
    """
    path = repo / ".gitattributes"
    try:
        ours = path.is_file() and _REALM_SYNC_GITATTRIBUTES_MARKER in path.read_bytes()
    except OSError:
        ours = False
    git = sync_git(repo)
    if ours and not git.is_tracked(".gitattributes"):
        try:
            path.unlink()
        except OSError:
            pass
    try:
        if _git_state(repo)["ahead"]:
            return _merge_remote(repo, credential=credential)
        git.pull_fast_forward(credential)
        return ()
    finally:
        _ensure_repo_gitattributes(repo)


_review_checkout = ContextVar("realm_review_checkout", default=None)


def sync_repo_path(realm: Realm) -> Path:
    """The realm's OWN clone (RT-REALM-SYNC-ONE-CLONE-PER-REALM), or the member's pinned local-path repo. A read:
    it moves nothing. A clone left at the retired shared location (``realm_sync/<server or "local">``) is not
    looked at: the realm clones fresh."""

    review = _review_checkout.get()
    if review and review[0] == realm.id:
        return review[1]
    ref = str(realm.sync_manifest_ref or "").strip()
    if ref and not _looks_like_remote(ref):
        return Path(ref).expanduser()
    return realm_sync_clone_dir(realm.id)


def _realm_subtree(repo: Path, realm_id: str) -> Path:
    return repo / "realms" / roots.safe_path_token(realm_id)


def realm_skills_dir(realm: Realm) -> Path:
    """The realm's skills folder on this machine, inside its synced clone (``<subtree>/skills``): a
    ``realm/<realm>/<skill>`` pointer resolves here (RT-PKG-AN-AGENTS-SKILLS-POINT-AT-WHERE-EACH-SKILL-LIVES).
    A read: it finds the clone through :func:`sync_repo_path` and moves nothing."""

    return _realm_subtree(sync_repo_path(realm), realm.id) / "skills"


def realm_has_clone(realm: Realm) -> bool:
    """Does this machine hold the realm's synced clone (the repository its skills folder lives in)? A read: it
    finds the clone through :func:`sync_repo_path` and moves nothing."""

    return (sync_repo_path(realm) / ".git").exists()


def is_skill_folder_junk(rel_parts: Sequence[str]) -> bool:
    """Is a path in a realm's skills folder (its parts below ``skills/``) junk that never publishes: a dot-prefixed
    part or one of ``agent.skill_utils.EXCLUDED_SKILL_DIRS`` (``__pycache__``, ``node_modules``, ``.venv`` …),
    the same names a skill package's hash and listings leave out."""

    from agent.skill_utils import EXCLUDED_SKILL_DIRS

    return any(part.startswith(".") or part in EXCLUDED_SKILL_DIRS for part in rel_parts)


#: The managed block of the clone's ``.git/info/exclude`` (its first line is the marker).
_SKILL_EXCLUDES_BEGIN = "# >>> hermes realm sync: what a realm's skills folder never publishes"
_SKILL_EXCLUDES_END = "# <<< hermes realm sync"


def _skill_folder_exclude_block() -> str:
    from agent.skill_utils import EXCLUDED_SKILL_DIRS

    names = [".*", *sorted(name for name in EXCLUDED_SKILL_DIRS if not name.startswith("."))]
    return "\n".join([_SKILL_EXCLUDES_BEGIN, *(f"realms/*/skills/**/{name}" for name in names), _SKILL_EXCLUDES_END])


def _ensure_skill_folder_excludes(repo: Path) -> None:
    """Keep :func:`is_skill_folder_junk`'s names out of git in every realm's skills folder, through the clone's
    own ``.git/info/exclude``: the publish's ``git add`` of the subtree skips them, and git's status (the skill
    drift, the publish's change list) never reports them. Never a committed ``.gitignore``: an untracked one
    meeting a member's committed copy would refuse the pull's merge, and this file never travels. Idempotent;
    best-effort, like the ``.gitattributes`` pin."""

    path = repo / ".git" / "info" / "exclude"
    block = _skill_folder_exclude_block()
    try:
        existing = path.read_text(encoding="utf-8") if path.exists() else ""
        if block in existing:
            return
        kept = existing
        if _SKILL_EXCLUDES_BEGIN in kept and _SKILL_EXCLUDES_END in kept:
            head, rest = kept.split(_SKILL_EXCLUDES_BEGIN, 1)
            kept = head + rest.split(_SKILL_EXCLUDES_END, 1)[1].lstrip("\n")
        if kept and not kept.endswith("\n"):
            kept += "\n"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{kept}{block}\n", encoding="utf-8")
    except OSError:
        return


def _looks_like_remote(value: str) -> bool:
    # ``file://`` is a remote too: a backup repository on a disk or share. Read as a
    # path it named a sync repo called "file:" (RT-HARNESS-REALM-SET-BACKUP-REMOTE).
    return value.startswith(("http://", "https://", "ssh://", "git@", "file://"))
