"""What a whole-tree check reads out of one source file, kept in the clone's git folder by the file's content.

Such a reading depends on the file's path and text alone, so it holds as long as the text does, in every work tree
and branch of this clone. The key is the path and the whole text; the code that does the reading, and Python itself,
name the store, so work trees that read differently do not share one. A lost or broken store costs time and nothing else.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

#: Answers one store holds: some three trees' worth. Over it only what the last run used stays.
MOST_KEPT = 16_000
#: Stores of one name held at once, one for each version of the reading code; the least recently written goes.
VERSIONS = 3


def shared_folder(root: Path) -> Path | None:
    """The stores of the clone ``root`` belongs to; None outside git (nothing is kept then)."""
    out = subprocess.run(["git", "-C", str(root), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                         capture_output=True, text=True, timeout=30)
    return Path(out.stdout.strip()) / "kept-facts" if out.returncode == 0 else None


class Kept:
    """``read(path, source)``, a JSON value, with its answers kept as ``name`` in ``folder``. ``readers``: the files
    holding the code ``read`` runs. A caller whose answers depend on more than those two asks :meth:`answer`."""

    def __init__(self, folder: Path | None, name: str, read: Callable[[str, str], Any] | None, readers: Iterable[Path | str]):
        self._name, self._read, self._used, self.fresh = name, read, {}, 0
        code = b"\0".join(Path(name).read_bytes() for name in (__file__, *readers))
        # MUTATION: name the store after ``name`` alone and its "another Python" case reddens.
        reader = hashlib.sha256(sys.version.encode() + b"\0" + code).hexdigest()
        self._store = folder / f"{name}-{reader[:32]}.json" if folder else None
        try:
            self._kept = dict(json.loads(self._store.read_text(encoding="utf-8"))) if self._store else {}
        except (OSError, ValueError, TypeError):
            self._kept = {}

    def __call__(self, path: str, source: str) -> Any:
        return self.answer(path, source, lambda: self._read(path, source))

    def answer(self, about: str, source: str, read: Callable[[], Any]) -> Any:
        """``read()``, or its kept answer for ``about`` (all it depends on beside the text) and ``source``."""
        # MUTATION: leave ``source`` out of the key and test_kept_facts reddens (the old rows come back).
        key = hashlib.sha256(f"{about}\0{source}".encode("utf-8", "surrogatepass")).hexdigest()
        if key not in self._used:
            if key not in self._kept:
                self.fresh += 1
                self._kept[key] = read()
            self._used[key] = self._kept[key]
        return self._used[key]

    def save(self) -> None:
        """Keep this run's answers beside the older ones; a store that cannot be written is no failure."""
        if not self.fresh or self._store is None:
            return
        rows = self._kept if len(self._kept) <= MOST_KEPT else self._used
        temporary = self._store.with_suffix(f".{os.getpid()}.tmp")
        try:
            self._store.parent.mkdir(exist_ok=True)
            temporary.write_text(json.dumps(rows), encoding="utf-8")
            temporary.replace(self._store)  # another run reads the old store or the new one, never half
            held = sorted(self._store.parent.glob(f"{self._name}-*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
            for old in held[VERSIONS:]:
                old.unlink(missing_ok=True)
        except OSError:
            temporary.unlink(missing_ok=True)
