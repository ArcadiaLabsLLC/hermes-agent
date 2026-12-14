"""Read sibling queues from their checkouts and origin, and verify landed commits."""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from pathlib import Path

from agent_runtime.vocabulary import run_git
from agent_runtime.work.boards.work_store.close_step import archived_rows
from agent_runtime.work.boards.work_store.grammar import Row, is_queue, parse_note
from agent_runtime.work.boards.work_store.queue_notes import is_note_name, note_paths
from agent_runtime.work.boards.work_store.tasks import SIBLING_QUEUE_DIRS

__layer__ = "stores"

#: Extra directories that may hold the checkouts (``:``-separated; ``;`` on Windows), the launcher's variable.
WORKSPACE_ROOTS_ENV = "ETERNIA_WORKSPACE_ROOTS"


def workspace_roots(repo: Path, environ: Mapping[str, str] | None = None) -> list[Path]:
    """Where the sibling checkouts may sit: beside ``repo``, each :data:`WORKSPACE_ROOTS_ENV` entry, and — when
    ``repo`` is a linked worktree (its ``.git`` a ``gitdir:`` file) — beside its primary checkout."""

    repo = repo.resolve()
    roots = [repo.parent]
    extra = (os.environ if environ is None else environ).get(WORKSPACE_ROOTS_ENV, "")
    roots += [Path(part.strip()) for part in extra.split(";" if os.name == "nt" else ":") if part.strip()]
    dot_git = repo / ".git"
    if dot_git.is_file():
        line = dot_git.read_text(encoding="utf-8").strip()
        if line.startswith("gitdir:"):
            git_dir = Path(line[len("gitdir:"):].strip())
            git_dir = git_dir if git_dir.is_absolute() else (repo / git_dir).resolve()
            roots.append(git_dir.parents[3])  # <primary>/.git/worktrees/<name>
    return list(dict.fromkeys(roots))


def sibling_checkout(repo: Path, name: str, environ: Mapping[str, str] | None = None) -> Path | None:
    """The sibling repository ``name`` (one of :data:`SIBLING_REPOS`) checked out where :func:`workspace_roots`
    looks, or None when no such checkout is found."""

    for root in workspace_roots(repo, environ):
        checkout = root / name
        if (checkout / ".git").exists():
            return checkout
    return None


def sibling_has_commit(checkout: Path, sha: str, *, fetch: bool = False) -> bool:
    """Whether ``sha`` is an ancestor of the sibling checkout's ``origin/main`` (one fetch first when ``fetch``
    and it is not)."""

    def landed() -> bool:
        return run_git(["merge-base", "--is-ancestor", sha, "origin/main"], repo=checkout).returncode == 0

    if landed():
        return True
    if not fetch:
        return False
    run_git(["fetch", "-q", "origin", "main"], repo=checkout)
    return landed()


def _origin_texts(repo: Path, queue_dir: str) -> dict[str, str] | None:
    """The queue notes at the checkout's ``origin/main`` when it is AHEAD of or diverged from ``HEAD``, else None.

    A sibling is usually its primary checkout, fetched but never pulled, so its working tree can lag rows filed
    minutes ago (the launcher's BRAIN-GRAMMAR-STALE-SIBLING-PRIMARY)."""

    head, origin = (run_git(["rev-parse", "--verify", "-q", f"{ref}^{{commit}}"], repo=repo)
                    for ref in ("HEAD", "origin/main"))
    if head.returncode or origin.returncode or head.stdout == origin.stdout:
        return None
    if run_git(["merge-base", "--is-ancestor", "origin/main", "HEAD"], repo=repo).returncode == 0:
        return None  # HEAD is ahead: the working tree is the newer
    listing = run_git(["ls-tree", "-rz", "origin/main", "--", f"{queue_dir}/"], repo=repo)
    if listing.returncode:
        return None
    prefix = f"{queue_dir}/"
    paths = []
    for record in listing.stdout.split("\0"):
        meta, _, path = record.partition("\t")
        if meta.startswith("100") and path.startswith(prefix) and is_note_name(path[len(prefix):]):
            paths.append(path)
    return {path[len(prefix):]: text for path, text in _origin_blobs(repo, paths).items()}


#: A found object's ``git cat-file --batch`` header: ``<sha> <type> <size>``.
_BATCH_HEADER = re.compile(rb"^[0-9a-f]{40,64} ([a-z]+) ([0-9]+)$")


def _origin_blobs(repo: Path, paths: list[str]) -> dict[str, str]:
    """``origin/main:<path>`` of each of ``paths`` that is a blob there, read with ONE ``git cat-file --batch``.

    One ``cat-file blob`` per note was 128 git starts per call on the launcher brain, ~1 s of the prepush gates
    step at load ~60 (FH-PREPUSH-GATES-OVER-BUDGET). Decoded as run_git's text capture decodes (UTF-8, replace)."""

    if not paths:
        return {}
    proc = run_git(["cat-file", "--batch"], repo=repo, text=False,
                   input="".join(f"origin/main:{path}\n" for path in paths).encode("utf-8"))
    if proc.returncode:
        return {}
    out, at, texts = proc.stdout, 0, {}
    for path in paths:
        end = out.index(b"\n", at)
        header = _BATCH_HEADER.match(out[at:end])
        at = end + 1
        if header is None:
            continue  # `<name> missing` / `<name> ambiguous`: no body follows
        size = int(header.group(2))
        if header.group(1) == b"blob":
            # text mode's universal newlines, as run_git's text capture reads
            texts[path] = out[at:at + size].decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
        at += size + 1
    return texts


def _queue_rows(texts: Mapping[str, str], slot: str) -> dict[str, Row]:
    return {row.ref.id: row for name, text in sorted(texts.items()) if is_queue(text)
            for row in parse_note(text, slot=slot, note=name)}


def sibling_rows(repo: Path, environ: Mapping[str, str] | None = None, *,
                 dirs: Mapping[str, str] = SIBLING_QUEUE_DIRS) -> dict[str, list[Row]]:
    """The live rows of each sibling brain checked out beside ``repo``, by brain (``launcher`` / ``backend``; with
    ``dirs=BRAIN_QUEUE_DIRS`` hermes's too, for a close in a sibling brain); a brain not found is left out. Read
    from the working tree joined with ``origin/main``'s rows (a row either holds is known; the ``origin/main`` copy
    wins)."""

    found: dict[str, list[Row]] = {}
    for root in workspace_roots(repo, environ):
        for brain, relative in dirs.items():
            directory = root / relative
            if brain in found or not directory.is_dir():
                continue
            checkout = root / relative.split("/", 1)[0]
            working = {path.relative_to(directory).as_posix(): path.read_text(encoding="utf-8")
                       for path in note_paths(directory)}
            rows = _queue_rows(working, brain)
            remote = _origin_texts(checkout, relative.split("/", 1)[1])
            if remote is not None:
                rows.update(_queue_rows(remote, brain))
            found[brain] = list(rows.values())
    return found


def sibling_archived_ids(repo: Path, environ: Mapping[str, str] | None = None) -> dict[str, set[str]]:
    """The archived row IDs of each sibling brain checked out beside ``repo`` (:func:`sibling_rows`' brains), read
    from its working tree; a brain not found is left out."""

    found: dict[str, set[str]] = {}
    for root in workspace_roots(repo, environ):
        for brain, relative in SIBLING_QUEUE_DIRS.items():
            if brain not in found and (directory := root / relative).is_dir():
                found[brain] = {row.ref.id for row in archived_rows(directory)}
    return found
