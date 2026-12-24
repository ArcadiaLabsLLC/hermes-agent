"""Realm sync's git plumbing: which git answers (``sync_git``) and the named steps every verb shares on top of it
(the merge of the remote, the clone's state, revert's reset and folder restore).

Realm sync asks git for NAMED STEPS (``git_port.SyncGit``) through ``sync_git(repo)``, which hands back the backend
``sync_git_backend()`` picks for this call. The binary backend (``git_binary``) runs every subprocess through
``git_program``; the credential's config rides git's environment, never a command line
(``vocabulary.git_cmd``), and never leaves this module unscrubbed (``git_redaction``).
"""

from __future__ import annotations

import shutil
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from agent_runtime.realm_membership import RealmSyncCredential

from agent_runtime.realm_git.git_port import SyncGit
from agent_runtime.realm_kit import RealmSyncError

__layer__ = "stores"
__all__ = [
    "SyncGitBackend",
    "_git_state",
    "_has_remote",
    "_merge_remote",
    "_refresh_remote_tracking",
    "_reset_clone_to_team_copy",
    "_sync_state",
    "fetch_remote",
    "restore_folder_from_commit",
    "sync_git",
    "sync_git_backend",
]


class SyncGitBackend(Enum):
    """Which git answers realm sync's steps (``git_port.SyncGit``)."""

    #: The host's git program (``git_binary``): every desktop.
    BINARY = "binary"
    #: The pure-Python git a phone carries (01-system-architecture.md § Which git runs a sync).
    DULWICH = "dulwich"


def sync_git_backend() -> SyncGitBackend:
    """The ONE answer to "which git syncs realms here": config ``realm_sync.git_backend``, read per call.

    Never a sniff of the host — not ``shutil.which``, not a failing git, not the phone's loud ``git_cmd``
    stand-in: a desktop whose git is missing keeps failing loudly, and only a profile that says
    ``dulwich`` (the bundled phone's) gets the pure-Python git. Absent, empty or an unreadable config is
    ``binary`` (today's); a value that names no backend refuses ``sync_backend_unknown``, never falls back."""

    from hermes_cli import config as _config

    try:
        value = _config.cfg_get(_config.load_config_readonly(), "realm_sync", "git_backend", default=None)
    except Exception:  # health: allow BLE001 -- an unreadable config is today's backend, as every switch reads it
        return SyncGitBackend.BINARY
    if value is None or str(value).strip() == "":
        return SyncGitBackend.BINARY
    try:
        return SyncGitBackend(str(value).strip().lower())
    except ValueError:
        raise RealmSyncError(
            "sync_backend_unknown",
            "Realm sync is configured with a git backend this version does not know.",
            safe_details={"realm_sync.git_backend": str(value)[:40],
                          "known": [backend.value for backend in SyncGitBackend]},
        ) from None


def sync_git(repo: Path) -> SyncGit:
    """The realm-sync port for the clone at ``repo``, answered by this call's backend."""

    backend = sync_git_backend()
    if backend is SyncGitBackend.BINARY:
        from agent_runtime.realm_git.git_binary import BinarySyncGit

        return BinarySyncGit(repo)
    if backend is SyncGitBackend.DULWICH:
        try:
            from agent_runtime.realm_git.git_dulwich import DulwichSyncGit
        except ImportError:  # a build that does not ship it (the desktop profile switches it off)
            raise RealmSyncError(
                "sync_backend_unavailable",
                "Realm sync is configured with a git backend this build does not ship.",
                safe_details={"realm_sync.git_backend": backend.value},
            ) from None

        return DulwichSyncGit(repo)
    raise RealmSyncError("sync_backend_unknown", f"Realm sync has no git backend {backend.value!r} on this device.")


def _merge_remote(repo: Path, *, credential: RealmSyncCredential | None = None) -> tuple[str, ...]:
    """Merge the upstream commit into our diverged branch, or refuse ``sync_conflict``; answers the paths
    whose local change the team's copy replaced.

    ``-X theirs`` for the documents both sides rewrote, and it is not a policy about whose
    work wins: the sync repo is a TRANSPORT mirror of the member's own store, the pull's
    appliers then reconcile that tree against the store (auto-applying what is safe, holding
    what is not, writing the conflict sidecar) and the next publish rewrites the subtree from
    the store from scratch. Resolving at the git layer instead would stop the pull at a
    manifest every publish rewrites, which is the file this merge collides on first and the
    one nobody can resolve by hand. So a diverged pull lands in exactly the state a pull of a
    merely-behind repo lands in — the design — and the two sides' documents are decided where
    the realm's reconciliation lives (RT-REALM-PUBLISH-RACE-SAYS-UNREACHABLE).

    A file one side deleted while the other edited it is the same clash one level up, and the
    same rule settles it in both backends: the remote's tree wins, and the paths whose local
    edit (or local delete) that dropped are answered, so the pull can say so
    (TASK-REALM-DELETE-MEETS-AN-EDIT, review w1118a.36 D1). Before it, a member whose publish
    lost the race to a teammate's delete was stuck in ``sync_conflict`` with no way out but a
    git program. A conflict neither rule resolves (a file meeting a directory) is left in the
    index: ``sync_conflict``'s ``safe_details.conflicts`` is the operator's list, and every
    later sync verb reads the same state from ``_git_state`` and refuses the same way until
    they have cleared it (Revert all does: ``realm_revert``)."""

    merged = sync_git(repo).merge_remote_theirs(credential)
    if merged.conflicts:
        raise RealmSyncError(
            "sync_conflict",
            "Another member published changes to the same documents; resolve the conflicts in the realm sync repo, then publish again.",
            safe_details={"conflicts": list(merged.conflicts)},
        )
    return merged.dropped


def restore_folder_from_commit(repo: Path, sha: str, rel: str) -> None:
    """Make the clone's folder ``rel`` exactly what commit ``sha`` holds there: its files written back, files
    the commit lacks removed, and the folder gone when the commit has none. How a realm skill reverts to the
    clone's ``HEAD`` or to a published version (RT-PKG-AN-AGENTS-SKILLS-POINT-AT-WHERE-EACH-SKILL-LIVES);
    read through the port's ``read_tree_at``, so both backends answer alike. Writes no index and no ref."""

    import tempfile

    target = repo.joinpath(*rel.split("/"))
    with tempfile.TemporaryDirectory(prefix="realm-folder-") as tmp:
        source = sync_git(repo).read_tree_at(sha, rel, Path(tmp))
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(target)
        elif target.exists() or target.is_symlink():
            target.unlink()
        if source is not None and source.is_dir():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(source, target)


def _git_state(repo: Path) -> dict[str, Any]:
    """``RepoState`` in the envelope's shape. With no upstream but a remote (a clone that followed its realm
    into an EMPTY new repository and pushed nothing, ``_follow_server_repository``) the commits no remote
    holds read ``ahead``, so the next Publish carries them even with no new bytes
    (RT-REALM-SYNC-PULL-PUBLISHES-INTO-A-MOVED-REPO)."""

    return sync_git(repo).state().as_dict()


def _reset_clone_to_team_copy(repo: Path, *, dry_run: bool = False) -> dict[str, Any] | None:
    """Revert all's clone half: a clone holding a merge it never finished, or commits the team never
    took, goes back to the team's last-fetched copy (its upstream tip). Local only — no fetch.

    A clone an older engine left in ``sync_conflict`` (a teammate's delete met an edit we had already
    committed, TASK-REALM-DELETE-MEETS-AN-EDIT) refused every sync verb, and nothing in Eternia cleared it:
    a phone has no git program to do it with. Revert all means "my unpublished state is noise, the team's
    copy is truth", so it drops the unpublished commits and the merge state with them. Answers what it
    reset (``None`` when the clone already sits on its upstream, or has none to go back to)."""

    git = sync_git(repo)
    state = git.state()
    if not (state.conflicts or state.ahead):
        return None
    upstream = git.upstream()
    tip = git.resolve(upstream) if upstream else None
    head = git.resolve("HEAD")
    if tip is None:
        return None
    # MUTATION: skip this reset and
    # test_revert_all_frees_a_clone_stuck_in_a_conflict reddens at ``sync_conflict``.
    if not dry_run:
        git.reset_hard(tip)
    return {"from": head, "to": tip, "unpublished_commits": state.ahead, "conflicts": list(state.conflicts)}


def _sync_state(git: dict[str, Any]) -> str:
    if git["conflicts"]:
        return "conflict"
    if git["behind"]:
        return "behind"
    if git["ahead"] or git["dirty"]:
        return "ahead"
    return "in_sync"


def _has_remote(repo: Path) -> bool:
    return bool(sync_git(repo).remotes())


def fetch_remote(git: SyncGit, credential: RealmSyncCredential | None) -> None:
    """Fetch, and track the remote's branch once there is one: a phone's clone made while the repository was empty,
    or one that followed its realm into an empty repository, tracks none and would never see the team's commits."""

    from agent_runtime.realm_git.git_remote_adopt import _ensure_upstream

    git.fetch(credential)
    branch = git.current_branch()
    if branch and git.resolve(f"refs/remotes/origin/{branch}"):
        # MUTATION: drop this and test_a_team_that_published_first_is_seen_and_pulled[dulwich] reddens.
        _ensure_upstream(git, branch)


def _refresh_remote_tracking(repo: Path, *, credential: RealmSyncCredential | None = None) -> dict[str, Any]:
    """Best-effort ``git fetch`` so ``_git_state``'s ahead/behind answer against
    the remote AS IT IS, not as the last pull/publish left it cached.

    Returns a typed row, never raises: ``checked`` is True only when a remote
    exists and the fetch succeeded; ``error`` carries the ``RealmSyncError``
    code (``sync_auth_failed`` / ``sync_remote_unreachable``) when it did not,
    and stays None for a repo with no remote (nothing to check is not a
    failure). Callers that must hard-fail on remote problems (push) keep their
    own typed errors — this helper exists for the read paths, where an offline
    box still deserves a local answer.
    """

    if not _has_remote(repo):
        return {"checked": False, "error": None, "failure": None}
    try:
        fetch_remote(sync_git(repo), credential)
    except RealmSyncError as exc:
        # ``failure``: the refusal itself, so the status read can report a host auth refusal
        # (``host_refusal``) -- never part of an envelope.
        return {"checked": False, "error": exc.code, "failure": exc}
    return {"checked": True, "error": None, "failure": None}
