"""The team's copy comes into the realm's clone, also when the two never shared a commit.

Two members can set the same realm up while its repository is still empty. The one who publishes second then holds a
clone with no commit, or with a first commit of its own that the realm never took. That commit is dropped: what it held
is still in the store and the skills folder, and the pull goes on as this computer's first.
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from agent_runtime.realm_membership import RealmSyncCredential

from agent_runtime.realm_git import _realm_subtree, fetch_remote, pin, skill_folder_content, sync_git, verify_fetch
from agent_runtime.realm_sync.drift import unpublished_skill_places
from agent_runtime.realm_sync.sync_repo import _pull_remote_into_repo
from agent_runtime.vocabulary import Realm

__layer__ = "stores"
__all__ = ["clear_subtree_but_skills", "pull_team_copy"]


def pull_team_copy(realm: Realm, repo: Path, *, credential: RealmSyncCredential | None, dry_run: bool,
                   published_before: bool) -> tuple[str, ...]:
    """Bring the team's commits into ``repo``; answers the repository paths whose local change gave way to the team's.
    ``published_before``: the realm took a publish of this clone, so a history it does not share is no first pull and
    git refuses it."""

    git = sync_git(repo)
    if not _shares_history(git):
        fetch_remote(git, credential)
        verify_fetch(git)
        if not git.has_remote_refs():
            return ()  # nothing is published yet
        upstream = git.upstream()
        tip = git.resolve(upstream) if upstream else None
        if tip and (git.resolve("HEAD") is None or not (published_before or _shares_history(git))):
            replaced = _make_room(realm, repo, tip, dry_run=dry_run)
            with pin((None, tip)):  # exactly what was compared above
                _pull_remote_into_repo(repo, credential=credential)
            return replaced
    return _pull_remote_into_repo(repo, credential=credential)


def _shares_history(git) -> bool:
    upstream = git.upstream()
    return bool(upstream and git.resolve("HEAD") and git.merge_base("HEAD", upstream))


def _make_room(realm: Realm, repo: Path, tip: str, *, dry_run: bool) -> tuple[str, ...]:
    """Git writes no file over one it does not track, so whatever is here of the team's names gives way first. A skill
    the team has with other words goes to the skills archive (not in a ``dry_run``'s copy); one it lacks stays."""

    git, subtree = sync_git(repo), _realm_subtree(repo, realm.id)
    if git.resolve("HEAD"):
        # MUTATION: keep the commit and test_a_second_first_publish_comes_free_by_a_pull reddens.
        git.uncommit(None)
        (repo / ".git" / "index").unlink(missing_ok=True)
        clear_subtree_but_skills(subtree)
    skills = subtree / "skills"
    rel, replaced = skills.relative_to(repo).as_posix(), []
    with tempfile.TemporaryDirectory(prefix="realm-first-pull-") as tmp:
        team = git.read_tree_at(tip, rel, Path(tmp))
        for place in unpublished_skill_places(realm.id, repo) if team else ():
            if (team / place).exists() and _give_way(skills / place, team / place, place, dry_run=dry_run):
                replaced.append(f"{rel}/{place}")
    return tuple(replaced)


def _give_way(mine: Path, theirs: Path, place: str, *, dry_run: bool) -> bool:
    """Whether what is here had other words than the team's; the files both have alike just go."""

    from agent_runtime.skills import keep_skill

    # MUTATION: call them equal and test_a_second_first_publish_comes_free_by_a_pull finds no archived skill.
    if _content(mine) == _content(theirs) is not None:
        for file in [theirs, *theirs.rglob("*")]:
            if file.is_file() or file.is_symlink():
                (mine / file.relative_to(theirs)).unlink(missing_ok=True)
        return False
    if not dry_run:
        keep_skill(mine, place)
    elif mine.is_dir():
        shutil.rmtree(mine)
    else:
        mine.unlink()
    return True


def _content(place: Path) -> str | bytes | None:
    return place.read_bytes() if place.is_file() else skill_folder_content(place)


def clear_subtree_but_skills(subtree: Path) -> None:
    """Remove everything a publish writes from the store out of the realm subtree, leaving its skills folder in place."""

    if not subtree.exists():
        return
    for child in subtree.iterdir():
        if child.name == "skills":
            continue
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink()
