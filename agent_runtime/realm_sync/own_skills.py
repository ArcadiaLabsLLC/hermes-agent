"""A skill this person and the team both changed: the team's version stands, the person's own goes to the skills archive.

The realm's skills folder is the only home of its skills, so git would refuse to write over a change nobody published,
at every pull, and drop one that a refused publish had committed without a word. Edits of different lines that are both
committed still join, as git joins them. What was archived is noted for :data:`_TOLD_FOR`, so a pull nobody watched
still tells it (``kept_skills`` of a pull and of a status read).
"""

from __future__ import annotations

import json
import shutil
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from hermes_time import now
from utils import atomic_json_write

from agent_runtime.install_roots import get_shared_skills_dir, roots
from agent_runtime.realm_git import Favour, merge_lines, skill_folder_content, state_path, sync_git
from agent_runtime.realm_sync.drift import unpublished_skill_places
from agent_runtime.realm_sync.skill_swap import swap_skill_folder
from agent_runtime.vocabulary import Realm

__layer__ = "stores"
__all__ = ["forget_kept", "give_way", "kept_skills", "make_way", "tell_kept"]

_TOLD_FOR = timedelta(days=14)


def make_way(realm: Realm, repo: Path, tip: str, *, dry_run: bool) -> tuple[str, ...]:
    """Before the clone goes to the team's commit ``tip``: every skill both sides changed is out of git's way, and where
    words of the person's give way, the whole folder is in the archive. Answers those skills' repository paths. A
    ``dry_run`` works in a copy of the clone and archives nothing."""

    git, rel = sync_git(repo), f"realms/{roots.safe_path_token(realm.id)}/skills"
    base = git.merge_base("HEAD", tip) or ""
    team_changed = git.changed_between(base, tip, rel)
    both = [place for place in unpublished_skill_places(realm.id, repo) if _touched(team_changed, f"{rel}/{place}")]
    if not both:
        return ()
    waiting = [change.path for change in git.changed([rel], untracked_all=True)]
    replaced = []
    with tempfile.TemporaryDirectory(prefix="realm-own-skills-") as tmp:
        base_dir, head, team = (_skills_at(git, sha, rel, Path(tmp, name))
                                for name, sha in (("base", base), ("head", "HEAD"), ("team", tip)))
        for place in both:
            mine, theirs = repo / rel / place, team / place
            if not _touched(waiting, f"{rel}/{place}"):
                # MUTATION: answer False and test_a_skill_both_changed_never_blocks_a_pull finds the committed one nowhere.
                gone = _words_give_way(base_dir / place, head / place, theirs)
                if gone and not dry_run:
                    _archive_copy(realm, mine, place)
            elif not (head / place).exists():
                gone = give_way(realm, mine, theirs, place, dry_run=dry_run)
            else:
                gone = _put_back(realm, mine, theirs, head / place, place, dry_run=dry_run)
            if gone:
                replaced.append(f"{rel}/{place}")
    return tuple(replaced)


def give_way(realm: Realm, mine: Path, theirs: Path, place: str, *, dry_run: bool) -> bool:
    """A skill git does not track leaves the folder. Answers whether it had other words than the team's, which are then
    in the archive; the files both have alike just go."""

    # MUTATION: call them equal and test_a_second_first_publish_comes_free_by_a_pull finds no archived skill.
    if _content(mine) == _content(theirs) is not None:
        for file in [theirs, *theirs.rglob("*")]:
            if file.is_file() or file.is_symlink():
                (mine / file.relative_to(theirs)).unlink(missing_ok=True)
        return False
    if not dry_run:
        _to_archive(realm, mine, place)
    elif mine.is_dir():
        shutil.rmtree(mine)
    else:
        mine.unlink()
    return True


def _put_back(realm: Realm, mine: Path, theirs: Path, committed: Path, place: str, *, dry_run: bool) -> bool:
    """The last committed version stands in the folder again, in one swap. One's own is judged and moved to the archive
    once nobody writes to it any more, so what an agent wrote until then is in it and no try leaves a second copy. A
    kill in between leaves it in the scratch folder, which puts it back, or in the archive."""

    gone = []

    def archive(folder: Path) -> None:
        if (content := _content(folder)) is None or content != _content(theirs):  # None: a file in it does not read
            gone.append(place)
            if not dry_run:
                _to_archive(realm, folder, place)

    if committed.is_dir():
        skills = mine.parents[place.count("/")]
        swap_skill_folder(skills, place, committed, verify_new=lambda _folder: None, verify_old=archive)
    else:
        archive(mine)
        mine.write_bytes(committed.read_bytes())
    return bool(gone)


def _archive_copy(realm: Realm, mine: Path, place: str) -> None:
    with tempfile.TemporaryDirectory(prefix="realm-own-skill-") as tmp:
        copy = Path(tmp, "skill")
        try:
            shutil.copytree(mine, copy, symlinks=True) if mine.is_dir() else shutil.copy2(mine, copy)
        except shutil.Error:
            pass  # an ignored file that does not read; what was committed is copied
        _to_archive(realm, copy, place)


def _words_give_way(base: Path, mine: Path, theirs: Path) -> bool:
    """Whether git's join of two committed versions drops a line of ``mine``: both changed the same lines, or the team
    deleted a file changed here."""

    for file in (path for path in mine.rglob("*") if path.is_file()) if mine.is_dir() else (mine,):
        rel = file.relative_to(mine)
        old, own, team = _bytes(base / rel), file.read_bytes(), _bytes(theirs / rel)
        if own in (old, team) or team == old:
            continue
        if team is None or b"\0" in own + team:
            return True
        sides = [text.splitlines(keepends=True) for text in (old or b"", own, team)]
        if merge_lines(*sides, Favour.OURS) != merge_lines(*sides, Favour.THEIRS):
            return True
    return False


def _touched(paths, place: str) -> bool:
    return any(path == place or path.startswith(f"{place}/") for path in paths)


def _skills_at(git, sha: str, rel: str, folder: Path) -> Path:
    folder.mkdir()
    return git.read_tree_at(sha, rel, folder) or folder / "none"


def _bytes(file: Path) -> bytes | None:
    return file.read_bytes() if file.is_file() else None


def _content(place: Path) -> str | bytes | None:
    return place.read_bytes() if place.is_file() else skill_folder_content(place)


def kept_skills(realm_id: str) -> list[dict[str, str]]:
    """``[{skill, archived_to, at, own?}]``, the oldest first: what pulls of the last days moved to the archive and is
    there still, and with ``own`` what the realm's text replaced in the person's own skill."""

    try:
        rows = json.loads(state_path(realm_id, "kept_skills").read_text(encoding="utf-8"))["kept"]
        return [row for row in rows if now() - datetime.fromisoformat(row["at"]) < _TOLD_FOR
                and (get_shared_skills_dir() / row["archived_to"]).exists()]
    except (OSError, ValueError, TypeError, KeyError):
        return []


def forget_kept(realm_id: str, archived_to: str) -> None:
    """That version was put back: it is told of no more. Its folder stays in the archive."""
    _tell(realm_id, [row for row in kept_skills(realm_id) if row["archived_to"] != archived_to])


def tell_kept(realm_id: str, skill: str, archived_to: str, **more: bool) -> None:
    _tell(realm_id, [*kept_skills(realm_id), {"skill": skill, "archived_to": archived_to, "at": now().isoformat(), **more}])


def _tell(realm_id: str, rows: list[dict]) -> None:
    path = state_path(realm_id, "kept_skills")
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_json_write(path, {"kept": rows})


def _to_archive(realm: Realm, folder: Path, place: str) -> None:
    from agent_runtime.skills import keep_skill

    tell_kept(realm.id, place, keep_skill(folder, place))
