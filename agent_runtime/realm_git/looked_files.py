"""Files a person looked at and said hold no password or key, though the check of what leaves this computer stopped them.

A word holds for one realm, one place (:data:`PLACES`: the realm's shared files, or its public website) and the file as
it was then (:func:`file_mark`); a changed file is asked about again. It is kept on this computer
(``realm_sync_state/<realm>.looked-at/<place>-<mark>.json``) under the install's own seal (``guards.seal``), so a file
written there by hand says nothing. Only ``runtime.realm.files.looked`` writes one: Eternia's call, on this computer's
own console, which no command and no tool offers.

What a publish sent on a member's word it lists in the realm's own ``manifest.json`` (:data:`TEAM_KEY`), so the team's
computers take the file too. That list counts for files the team has already, never for one that is about to leave here.
"""

from __future__ import annotations

import hmac
import json
import re
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from pathlib import Path

from agent_runtime.install_roots import roots
from agent_runtime.realm_git.guards import seal
from agent_runtime.realm_kit import REALM_MANIFEST_FILENAME, RealmSyncError, content_hash
from agent_runtime.vocabulary import read_json_dict

__layer__ = "stores"
__all__ = ["REALM", "WEBSITE", "LookedFiles", "file_mark", "note_looked", "team_marks",
           "tell_the_team"]

REALM, WEBSITE = "realm", "website"
PLACES = (REALM, WEBSITE)
TEAM_KEY = "looked_at"
MAX_FILES = 200
_MARK_RE = re.compile(r"[0-9a-f]{64}")

#: What a file is known by: the hash of its text as it travels, the same on a computer that ends its lines otherwise.
file_mark = content_hash


def _file(realm: str, place: str, mark: str) -> Path:
    return roots.store_root() / "realm_sync_state" / f"{realm}.looked-at" / f"{place}-{mark}.json"


def _seal(realm: str, place: str, mark: str) -> str:
    return seal("looked_at", realm, place, mark)


def note_looked(realm_id: str, place: str, files: Mapping[str, str]) -> None:
    """The person looked at ``files`` (``{path: mark}``, as a refusal's ``contents`` named them)."""
    from utils import atomic_json_write

    if place not in PLACES:
        raise RealmSyncError("invalid_request", "place must be one of " + ", ".join(PLACES))
    if not 1 <= len(files) <= MAX_FILES or not all(path and _MARK_RE.fullmatch(mark) for path, mark in files.items()):
        raise RealmSyncError("invalid_request", f"files must name 1 to {MAX_FILES} files by their contents.")
    realm = roots.safe_path_token(realm_id)
    for path, mark in files.items():
        file = _file(realm, place, mark)
        file.parent.mkdir(parents=True, exist_ok=True)
        atomic_json_write(file, {"path": path, "at": datetime.now(UTC).isoformat(), "seal": _seal(realm, place, mark)})


class LookedFiles:
    """The words kept for one realm and place, with those its team's list in ``subtree`` holds."""

    def __init__(self, realm_id: str, place: str = REALM, subtree: Path | None = None) -> None:
        self._realm, self._place = roots.safe_path_token(realm_id), place
        self._team = team_marks(subtree) if subtree is not None else frozenset()
        #: The marks this check let through on somebody's word.
        self.used: set[str] = set()

    def lets(self, data: bytes, *, leaving: bool) -> bool:
        """Whether the file that holds ``data`` may pass. ``leaving``: it goes to people who do not have it yet."""
        mark = file_mark(data)
        # MUTATION: ask the team's list for a leaving file too and test_a_word_in_the_realms_own_list_sends_nothing reddens.
        if not self._here(mark) and (leaving or mark not in self._team):
            return False
        self.used.add(mark)
        return True

    def _here(self, mark: str) -> bool:
        held = (read_json_dict(_file(self._realm, self._place, mark)) or {}).get("seal")
        # MUTATION: skip the seal and test_a_word_somebody_else_wrote_counts_for_nothing reddens.
        return isinstance(held, str) and hmac.compare_digest(held, _seal(self._realm, self._place, mark))


def team_marks(subtree: Path) -> frozenset[str]:
    """The files the realm's own list names, in the clone's folder of the realm."""
    held = (read_json_dict(subtree / REALM_MANIFEST_FILENAME) or {}).get(TEAM_KEY)
    return frozenset(mark for mark in held if isinstance(mark, str)) if isinstance(held, list) else frozenset()


def tell_the_team(subtree: Path, marks: Iterable[str]) -> bool:
    """Make the realm's own list hold ``marks`` too. Answers whether that changed it."""
    manifest, told = subtree / REALM_MANIFEST_FILENAME, team_marks(subtree)
    body = read_json_dict(manifest)
    if body is None or told.issuperset(marks):
        return False
    listed = sorted(told.union(marks))
    manifest.write_bytes((json.dumps({**body, TEAM_KEY: listed}, indent=2, sort_keys=True)).encode())
    return True
