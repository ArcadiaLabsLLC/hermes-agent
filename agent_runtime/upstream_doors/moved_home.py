"""What upstream's own code reads of a namespace's former folder, put right in the copy while the namespace moves.

The fork's features ask ``install_roots.path_here`` when they read a stored path; upstream's stores are read by upstream.
Each function here is one step of ``hermes namespace move``, given the copy's root and that same reader for it: it changes
one named field in the copy and nothing else, and only a value that names a former folder or lies in it.
"""

from __future__ import annotations

import contextlib
import json
import sqlite3
import types
from collections.abc import Callable, Iterator
from pathlib import Path

__layer__ = "models"
__all__ = ["MOVED_HOME_STEPS", "rebind_config_reference"]


def config_references_follow(root: Path, now: Callable[[str], str]) -> None:
    """A chat's reference to its own profile's config names the profile's new folder; every other one stays as it is."""

    from persistence.sqlite._schema_ddl import POLICY_PREFIX

    for home in _homes(root):
        with _session_store(home, root) as conn:
            rows = conn.execute("SELECT key, value FROM state_meta WHERE substr(key, 1, ?) = ?",
                                (len(POLICY_PREFIX), POLICY_PREFIX)).fetchall() if conn else ()
            for key, raw in rows:
                receipt = _object(raw)
                before = (receipt.get("policy") or {}).get("config_secret_ref")
                named = _object(before[before.find("{"):]).get("home") if isinstance(before, str) else None
                # MUTATION: leave out the last comparison and test_a_moved_account_goes_on's planted references answer.
                if not isinstance(named, str) or named == str(home) or now(named) != str(home):
                    continue
                if rebind_config_reference(receipt, (named, str(home))):
                    conn.execute("UPDATE state_meta SET value = ? WHERE key = ?",
                                 (_with_text(raw, before, receipt["policy"]["config_secret_ref"]), key))


def rebind_config_reference(payload: dict, homes: tuple[str, str]) -> bool:
    """Upstream's own rebind for a renamed profile: the reference of ``homes[0]`` names ``homes[1]``; False for another's."""
    from persistence.sqlite.housekeeping.profile_identity import _rebind_config_reference
    return _rebind_config_reference(payload, homes)


def prompts_are_made_anew(root: Path, _now: Callable[[str], str]) -> None:
    """A chat keeps the system prompt it began with, which tells the agent where its home is: ask upstream to make each
    one again at the chat's next message, as after a changed setting."""

    from persistence.sqlite.conversation._store.prompt_refresh import request_prompt_refresh

    for home in _homes(root):
        with _session_store(home, root) as conn:
            if conn:
                # MUTATION: skip it and test_a_moved_account_goes_on's second chat is told the old folder.
                request_prompt_refresh(types.SimpleNamespace(_execute_write=lambda write, conn=conn: write(conn)))


def cron_folders_follow(root: Path, now: Callable[[str], str]) -> None:
    """A scheduled job works in the folder it was given."""

    from utils import atomic_json_write
    from utils.files import read_json_or_empty

    for home in _homes(root):
        path = home / "cron" / "jobs.json"
        held = read_json_or_empty(path) if _own(path, root) else {}  # one upstream can not read runs nothing either
        moved = [(job, place) for job in held.get("jobs") or () if isinstance(job, dict)
                 and isinstance(job.get("workdir"), str) and (place := now(job["workdir"])) != job["workdir"]]
        for job, place in moved:  # MUTATION: skip it and test_a_scheduled_job_works_in_its_folder is red.
            job["workdir"] = place
        if moved:
            atomic_json_write(path, held)


def _homes(root: Path) -> list[Path]:
    """The root and its profiles."""
    return [root, *(home for home in sorted((root / "profiles").glob("*")) if _own(home, root))]


def _own(path: Path, root: Path) -> bool:
    """It is there, and no link on the way leads out of the copy: what lies behind one is the person's."""

    # MUTATION: ``path.exists()`` alone and test_a_scheduled_job_works_in_its_folder changes the linked home's.
    return path.exists() and path.resolve() == root.resolve() / path.relative_to(root)


@contextlib.contextmanager
def _session_store(home: Path, root: Path) -> Iterator[sqlite3.Connection | None]:
    """One write to the home's ``state.db``, whole or not at all; None when it has none, or no ``state_meta`` yet. Plain
    SQLite: upstream's store would bring the copy to this build's shape before a chat asked for it."""

    path = home / "state.db"
    if not _own(path, root):
        yield None
        return
    conn = sqlite3.connect(path, isolation_level=None)
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'state_meta'"
                                   ).fetchone() else None
        conn.execute("COMMIT")
    finally:
        conn.close()


def _object(raw: object) -> dict:
    try:
        held = json.loads(raw) if isinstance(raw, str) else None
    except ValueError:
        return {}
    return held if isinstance(held, dict) else {}


def _with_text(raw: str, before: str, after: str) -> str:
    """The stored JSON *raw* with one string in it changed, every other byte as it was."""

    for ascii_only in (True, False):
        old = json.dumps(before, ensure_ascii=ascii_only)
        if old in raw:
            return raw.replace(old, json.dumps(after, ensure_ascii=ascii_only))
    raise ValueError("the stored text is not in the form it was read in")


#: In the order they run; ``hermes namespace move`` hands them to the move.
MOVED_HOME_STEPS: tuple[Callable[[Path, Callable[[str], str]], None], ...] = (
    config_references_follow, prompts_are_made_anew, cron_folders_follow)
