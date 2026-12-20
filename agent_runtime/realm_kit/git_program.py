"""The git program under realm sync, and the step words both backends share: the identity every realm-sync commit
carries, the runner that keeps the caller's identity and prompts away from git, clone, the typed refusal for a
failed step, the push argv and the "remote moved on" tells, the credential's per-call config and what reads as a
remote URL.

The lowest git module: it imports no backend and no backend picker, so ``git_binary``, ``git_dulwich*`` and
``git_plumbing`` all build on it and the git modules import one way.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from agent_runtime.realm_kit.realm_membership import RealmSyncCredential

from agent_runtime.vocabulary import VERIFY_HEAD, run_git
from agent_runtime.realm_kit.git_redaction import _redact_text, scrub_config_values
from agent_runtime.realm_kit.models import RealmSyncError

__layer__ = "stores"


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


def _credential_git_config(credential: RealmSyncCredential | None) -> list[str] | None:
    """Per-invocation git auth config (Decision 4): carried in git's environment, never on a
    command line, never written to ``.git/config`` and never surfaced in safe_details/logs."""
    if credential is None:
        return None
    # GIT_TERMINAL_PROMPT alone still lets a desktop helper open a sign-in
    # window on a 401. Only the broker answers for this invocation.
    return [_NO_HELPER, *credential.git_extra_config()]


def _looks_like_remote(value: str) -> bool:
    # ``file://`` is a remote too: a backup repository on a disk or share. Read as a
    # path it named a sync repo called "file:" (RT-HARNESS-REALM-SET-BACKUP-REMOTE).
    return value.startswith(("http://", "https://", "ssh://", "git@", "file://"))
