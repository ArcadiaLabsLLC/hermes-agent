"""One skill's folder in a realm's clone is replaced by another, and a kill halfway loses neither.

The new folder and the old one wait in a scratch folder beside the skills, whose name says which skill it holds. Between
the two renames the skill has no folder; :func:`put_back_interrupted` gives it its old one again before anything reads
that as a deletion.
"""

from __future__ import annotations

import logging
import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path
from urllib.parse import quote, unquote

__layer__ = "stores"
__all__ = ["put_back_interrupted", "swap_skill_folder"]

#: Dot-prefixed, so it never publishes (``realm_git.is_skill_folder_junk``): ``.syncing-<skill, quoted>.<random>``.
_SCRATCH = ".syncing-"
_NEW, _OLD = "package", "replaced"


def swap_skill_folder(skills: Path, skill: str, source: Path, *, verify_new: Callable[[Path], None],
                      verify_old: Callable[[Path], None]) -> None:
    """``skill`` in the folder ``skills`` holds a copy of ``source``. Its old folder comes back when anything fails, and
    is cleared away only once the new one stands. The caller holds ``realm_write_lock``."""
    target = skills / skill
    scratch = Path(tempfile.mkdtemp(dir=skills, prefix=f"{_SCRATCH}{quote(skill, safe='')}."))
    staged, replaced = scratch / _NEW, scratch / _OLD
    try:
        shutil.copytree(source, staged, symlinks=True)
        verify_new(staged)
        target.rename(replaced)
    except Exception:
        _clear(scratch)
        raise
    try:
        # Judged where nobody writes to it any more: what was written until the rename is in it.
        # MUTATION: judge ``target`` before the rename instead and test_a_sync_is_refused_once_either_side_moved loses
        # what was written in between.
        verify_old(replaced)
        staged.rename(target)
    except Exception:
        # A folder made at the skill's place meanwhile keeps it: this rename then fails, and the scratch folder stays.
        replaced.rename(target)
        _clear(scratch)
        raise
    # Nothing is judged after this: what is written from here on is a change to the new skill, and stays.
    _clear(scratch)


def put_back_interrupted(skills: Path) -> None:
    """A skill whose folder is missing because a swap was cut off between its two renames gets its old one back. One
    that is there is never touched, and one deleted after a finished swap stays deleted."""
    if not any(skills.glob(f"{_SCRATCH}*")):
        return
    from agent_runtime.store import realm_write_lock

    with realm_write_lock():  # a swap under way is over once this is held
        for scratch in sorted(skills.glob(f"{_SCRATCH}*")):
            target = skills / unquote(scratch.name.removeprefix(_SCRATCH).rpartition(".")[0])
            # Both still waiting is the one state between the renames.
            cut_off = (scratch / _NEW).is_dir() and (scratch / _OLD).is_dir()
            # MUTATION: skip this and test_a_sync_cut_off_between_its_renames_loses_no_skill reads a deletion.
            if cut_off and not target.exists() and not target.is_symlink():
                (scratch / _OLD).rename(target)
                _clear(scratch)
            elif cut_off:  # made anew since: its old text stays here, and never comes back over a later deletion
                _clear(scratch / _NEW)


def _clear(scratch: Path) -> None:
    try:
        shutil.rmtree(scratch)
    except OSError:
        logging.getLogger(__name__).warning("Skill sync cleanup pending for %s", scratch.name)
