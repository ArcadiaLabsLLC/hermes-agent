"""The phone git's shared words: the ref prefixes, utf-8 bytes both ways, git's refusal for a failed step, the sync identity, a config read."""

from __future__ import annotations

from collections.abc import Sequence

from agent_runtime.realms.sync.realm_sync.models import RealmSyncError

__layer__ = "stores"
__all__ = ["HEADS", "REMOTES", "b", "failure", "get", "identity", "s"]

REMOTES = b"refs/remotes/"
HEADS = b"refs/heads/"


def b(text: str) -> bytes:
    return text.encode("utf-8")


def s(raw: bytes) -> str:
    return raw.decode("utf-8", "replace")


def failure(git_args: Sequence[str], detail: str) -> RealmSyncError:
    """The refusal ``git_plumbing._git_failure`` gives for a failed step, for a step dulwich could not take."""

    return RealmSyncError("sync_remote_unreachable", "git command failed for realm sync.", retryable=True,
                          safe_details={"git_args": list(git_args), "stderr": detail[-800:]})


def identity() -> tuple[str, str]:
    from agent_runtime.realms.sync.realm_sync.git_plumbing import SYNC_IDENTITY

    pairs = dict(pair.split("=", 1) for pair in SYNC_IDENTITY)
    return pairs["user.name"], pairs["user.email"]


def get(config, section: tuple[bytes, ...], name: bytes) -> bytes | None:
    try:
        return config.get(section, name)
    except KeyError:
        return None
