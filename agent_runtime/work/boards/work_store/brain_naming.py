"""The brain repository's name: the fixed personal name, the workspace-slug name, and the free name an offer or a press would create."""

from __future__ import annotations

import re
import time
from typing import Any

from agent_runtime.install_roots import roots
from agent_runtime.vocabulary import register_process_state
from agent_runtime.work.boards.work_store.board import PERSONAL_BOARD_ID

__layer__ = "stores"
__all__ = [
    "FREE_NAME_TRIES",
    "PERSONAL_REPO_NAME",
    "brain_repo_name",
    "free_brain_repo_name",
    "reset_free_name_cache",
]

#: The personal brain's repository: FIXED, one per account (RT-PERSONAL-BRAIN-PROMOTE, RULED 2026-11-12 under
#: the owner's standing order — predictable, so a second machine can find it; the offer names it before the press).
PERSONAL_REPO_NAME = "eternia-work-personal"


def brain_repo_name(workspace_id: str) -> str:
    """``eternia-work-<workspace slug>`` (else the workspace's path token), lower-case ``[a-z0-9._-]``, ≤ 100 chars;
    the personal board's is ``PERSONAL_REPO_NAME``."""

    from agent_runtime.store import WorkspaceStore

    if workspace_id == PERSONAL_BOARD_ID:
        return PERSONAL_REPO_NAME

    try:
        slug = str(WorkspaceStore().get(workspace_id).slug or "")
    except Exception:  # a workspace with no record still names its brain
        slug = ""
    token = re.sub(r"[^a-z0-9._-]+", "-", (slug or roots.safe_path_token(workspace_id)).lower()).strip("-.")
    return ("eternia-work-" + (token or "workspace"))[:100]


#: How many names the free-name check tries: ``eternia-work-<slug>``, then ``-2`` … ``-9``.
FREE_NAME_TRIES = 9
#: ``(login, workspace) -> (monotonic at, name)``: the offer's free name, memoised like the account probe
#: (``git_host_account.CONNECTED_TTL_S``) — ``capabilities`` reads the offer often and each try is a GitHub read.
_free_names: dict[tuple[str, str], tuple[float, str]] = {}


def reset_free_name_cache() -> None:
    _free_names.clear()


register_process_state(__name__, reset_free_name_cache, holds=("_free_names",))


def free_brain_repo_name(workspace_id: str, account: Any, *, fresh: bool = False) -> str:
    """The repository name a press would create under ``account``: :func:`brain_repo_name` when the login has no
    repository of that name, else the first of ``<name>-2`` … ``<name>-9`` it lacks
    (RT-BRAIN-REMOTE-OFFER-NAMES-A-FREE-REPOSITORY; seen 2026-11-15: the offer named ``eternia-work-default``, which
    the login already had, and the press could only answer ``remote_exists``). A name GitHub cannot answer for is
    offered as it is (the press finds out); with every try taken the last is named and the press refuses it. Never
    an adoption: an existing repository may be another machine's brain. The personal board's name is FIXED
    (``PERSONAL_REPO_NAME``) and never probed. ``fresh`` (the press) skips the memo."""

    from agent_runtime.work.boards.work_store.git_host_account import CONNECTED_TTL_S, repo_exists

    base = brain_repo_name(workspace_id)
    if workspace_id == PERSONAL_BOARD_ID:
        return base
    key = (str(account.login), workspace_id)
    memo = _free_names.get(key)
    if not fresh and memo is not None and time.monotonic() - memo[0] < CONNECTED_TTL_S:
        return memo[1]
    name = base
    for attempt in range(1, FREE_NAME_TRIES + 1):
        suffix = "" if attempt == 1 else f"-{attempt}"
        name = base[: 100 - len(suffix)] + suffix
        # MUTATION: treat every name as free (``if True``) and test_an_offer_skips_a_name_the_login_already_has reddens.
        if repo_exists(account, name) is not True:
            break
    _free_names[key] = (time.monotonic(), name)
    return name
