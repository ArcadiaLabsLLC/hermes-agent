"""Realm sync's git plumbing: which git answers (``sync_git``), the subprocess under the binary backend, and the
named steps every verb shares (push/pull/merge argv and outcomes, the clone's state, revert's reset and folder
restore).

Realm sync asks git for NAMED STEPS (``git_port.SyncGit``) through ``sync_git(repo)``, which hands back the backend
``sync_git_backend()`` picks for this call. The binary backend (``git_binary``) runs every subprocess through
``_sync_git_stdout`` / ``_git_clone`` here; the credential's config rides git's environment, never a command line
(``vocabulary.git_cmd``), and never leaves this module unscrubbed (``git_redaction``).
"""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Sequence
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from agent_runtime.realms.membership.realm_membership import RealmSyncCredential

from agent_runtime.vocabulary import VERIFY_HEAD, run_git
from agent_runtime.realms.sync.realm_sync.git_port import SyncGit
from agent_runtime.realms.sync.realm_sync.git_redaction import _redact_text, scrub_config_values
from agent_runtime.realms.sync.realm_sync.models import RealmSyncError

__layer__ = "stores"
__all__ = [
    "MERGE_REMOTE_THEIRS_STEP",
    "SYNC_IDENTITY",
    "SyncGitBackend",
    "_credential_git_config",
    "_git_clone",
    "_git_failure",
    "_git_state",
    "_has_remote",
    "_looks_like_remote",
    "_merge_remote",
    "_push_was_rejected",
    "_refresh_remote_tracking",
    "_reset_clone_to_team_copy",
    "_sync_git_stdout",
    "_sync_state",
    "push_step",
    "restore_folder_from_commit",
    "run_sync_git",
    "sync_git",
    "sync_git_backend",
]


class SyncGitBackend(Enum):
    """Which git answers realm sync's steps (``git_port.SyncGit``)."""

    #: The host's git program (``git_binary``): every desktop.
    BINARY = "binary"
    #: The pure-Python git a phone carries (plan phone-realm-sync-dulwich-2026-11-16).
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
        from agent_runtime.realms.sync.realm_sync.git_binary import BinarySyncGit

        return BinarySyncGit(repo)
    if backend is SyncGitBackend.DULWICH:
        try:
            from agent_runtime.realms.sync.realm_sync.git_dulwich import DulwichSyncGit
        except ImportError:  # a build that does not ship it (the desktop profile switches it off)
            raise RealmSyncError(
                "sync_backend_unavailable",
                "Realm sync is configured with a git backend this build does not ship.",
                safe_details={"realm_sync.git_backend": backend.value},
            ) from None

        return DulwichSyncGit(repo)
    raise RealmSyncError("sync_backend_unknown", f"Realm sync has no git backend {backend.value!r} on this device.")


#: Config every realm-sync git call carries. ``core.longpaths``: a realm tree nests
#: ``realms/<realm>/store/boards/<board>/cards/<card>.json`` under the sync repo, and
#: Git for Windows refuses a path past MAX_PATH ("Filename too long") without it --
#: measured 2026-10-02, ``git add`` of a 118-char repo root failed the publish. Other
#: platforms' git ignores the key.
#: ``SYNC_IDENTITY``: the one name every realm-sync commit (and merge) carries, on every machine
#: (RT-REALM-SYNC-COMMIT-LEAKS-MEMBER-EMAIL). It used to be written to the repo's config only when
#: ``git config user.email`` answered nothing -- a lookup that reads the GLOBAL config too -- so on a
#: machine whose user had a git identity the publish carried THAT PERSON'S name and email into a
#: repository other members read and that may go public later. A ``-c`` pair beats every config
#: file, and ``run_sync_git`` drops the ``GIT_AUTHOR_*``/``GIT_COMMITTER_*`` variables that would
#: beat the pair. Who published a change is a commit trailer instead (owner RULED 2026-11-14 on
#: RT-REALM-SYNC-COMMITS-NAME-NOBODY: never an email or a real name).
SYNC_IDENTITY = ("user.name=Hermes Realm Sync", "user.email=realm-sync@localhost")
_REPO_CONFIG = ("core.longpaths=true", *SYNC_IDENTITY)
_NO_HELPER = "credential.helper="
_IDENTITY_ENV = ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL")


def run_sync_git(args: Sequence[str], **run_kwargs: Any) -> subprocess.CompletedProcess[str]:
    """``run_git`` for a realm sync repository: the caller's identity variables never reach git.

    An exported ``GIT_AUTHOR_EMAIL`` outranks ``-c user.email`` and every config file, so the
    ``SYNC_IDENTITY`` pair alone would still let a member's own address into the history."""

    env = dict(run_kwargs.pop("env", None) or os.environ)
    for name in _IDENTITY_ENV:
        env.pop(name, None)
    # A host that refuses the brokered Authorization (401) makes git ask for a username. No one
    # answers a realm sync's prompt: it must fail, so the refusal is reported
    # (``host_refusal``, RT-REALM-SYNC-REPORTS-A-REJECTED-PUSH) instead of hanging on a terminal.
    # Local backups can use a saved credential, but may never wait for a
    # desktop helper or editor prompt. Brokered requests disable helpers too.
    env.update(GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never", GIT_ASKPASS="", SSH_ASKPASS="")
    return run_git(args, env=env, **run_kwargs)


def _sync_git_stdout(repo: Path, *args: str, check: bool = True, extra_config: Sequence[str] | None = None) -> str:
    proc = run_sync_git(args, repo=repo, config=(*_REPO_CONFIG, *(extra_config or ())))
    if check and proc.returncode != 0:
        raise _git_failure(list(args), proc, extra_config)
    return proc.stdout


def _git_failure(git_args: list[str], proc: subprocess.CompletedProcess[str],
                 extra_config: Sequence[str] | None) -> RealmSyncError:
    """The typed refusal for a git step that failed. ``safe_details`` carries the plain subcommand args
    only — the config pairs (which can hold an Authorization header) are never included, and their
    values are scrubbed from stderr before redaction."""

    code = "sync_auth_failed" if "authentication" in (proc.stderr or "").lower() else "sync_remote_unreachable"
    return RealmSyncError(
        code,
        "git command failed for realm sync.",
        retryable=True,
        safe_details={"git_args": git_args, "stderr": _redact_text(scrub_config_values(proc.stderr, extra_config))},
    )


def _git_clone(ref: str, repo: Path, *, extra_config: Sequence[str] | None = None) -> None:
    """Clone, then write the files in a second call: the first carries the credential, and a checkout runs the
    repository's filters, which must not be handed it."""

    proc = run_sync_git(["clone", "--no-checkout", ref, str(repo)], config=(*_REPO_CONFIG, *(extra_config or ())))
    if proc.returncode != 0:
        code = "sync_auth_failed" if "authentication" in (proc.stderr or "").lower() else "sync_remote_unreachable"
        raise RealmSyncError(
            code,
            "Could not clone realm sync repository.",
            retryable=True,
            safe_details={"stderr": _redact_text(scrub_config_values(proc.stderr, extra_config))},
        )
    if run_sync_git(list(VERIFY_HEAD), repo=repo, config=_REPO_CONFIG).returncode == 0:
        _sync_git_stdout(repo, "reset", "-q", "--hard")


#: git's own words for "the remote moved past you" on a rejected push. The push lane
#: classifies by THESE, never by "a push failed": a remote that is gone, an expired
#: credential and a lost race are three different cures for the operator
#: (RT-REALM-PUBLISH-RACE-SAYS-UNREACHABLE). ONE list for both backends: the dulwich push
#: reads the server's per-ref refusal through ``_push_was_rejected`` too, so a wording added
#: here reaches the phone (RT-REALM-PUSH-LOST-RACE-READS-REMOTE-UNREACHABLE: two hand-kept
#: copies let the phone miss one). ``cannot lock ref`` is how GitHub refuses the loser of
#: two pushes landing at the same instant (``! [remote rejected] HEAD -> main (cannot lock
#: ref 'refs/heads/main': is at … but expected …)``, seen 2026-11-19). A bare
#: ``[remote rejected]`` is NOT a tell: a hook or a protected branch refuses that way too.
_PUSH_REJECTED_TELLS = ("[rejected]", "non-fast-forward", "fetch first", "stale info", "cannot lock ref")


def _push_was_rejected(stderr: str) -> bool:
    """True when ``stderr`` is git refusing a push because the remote has moved on."""

    text = (stderr or "").lower()
    return any(tell in text for tell in _PUSH_REJECTED_TELLS)


#: The ``git pull`` a merge that favours the remote is, as both backends name the step it failed at
#: (``git_binary`` runs it as a signed-in fetch, then the merge; ``git_dulwich`` answers it in-process).
MERGE_REMOTE_THEIRS_STEP = ("pull", "--no-rebase", "-X", "theirs")


def push_step(*, set_upstream: bool, branch: str | None) -> tuple[str, ...]:
    """The ``git push`` argv of :meth:`SyncGit.push`: what ``git_binary`` runs and ``git_dulwich`` names."""

    if branch is not None:
        return ("push", "-q", "-u", "origin", f"HEAD:{branch}")
    return ("push", "-u", "origin", "HEAD") if set_upstream else ("push",)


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


def _credential_git_config(credential: RealmSyncCredential | None) -> list[str] | None:
    """Per-invocation git auth config (Decision 4): carried in git's environment, never on a
    command line, never written to ``.git/config`` and never surfaced in safe_details/logs."""
    if credential is None:
        return None
    # GIT_TERMINAL_PROMPT alone still lets a desktop helper open a sign-in
    # window on a 401. Only the broker answers for this invocation.
    return [_NO_HELPER, *credential.git_extra_config()]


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
        sync_git(repo).fetch(credential)
    except RealmSyncError as exc:
        # ``failure``: the refusal itself, so the status read can report a host auth refusal
        # (``host_refusal``) -- never part of an envelope.
        return {"checked": False, "error": exc.code, "failure": exc}
    return {"checked": True, "error": None, "failure": None}


def _looks_like_remote(value: str) -> bool:
    # ``file://`` is a remote too: a backup repository on a disk or share. Read as a
    # path it named a sync repo called "file:" (RT-HARNESS-REALM-SET-BACKUP-REMOTE).
    return value.startswith(("http://", "https://", "ssh://", "git@", "file://"))
