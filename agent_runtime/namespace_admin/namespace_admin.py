"""``hermes namespace probe | list | reset | delete | move`` — the namespace admin verbs (row RT-NAMESPACE-CLI).

Plan: ``EterniaLauncher/docs/embedded_hermes/planned/ONE_HERMES_INSTALL_PROFILE_NAMESPACE_2026-10-19.md``
§2.4, §2.8, §3, §4 H3; owner rulings Q3/Q4 (persistent QA namespace, explicit reset) and Q10 (a
namespace leaves the disk only by ``delete``). The one-time seed lives in
:mod:`agent_runtime.namespace_admin.namespace_seed`.

Every verb names its namespaces explicitly; nothing here enumerates ``hermes-namespaces/`` to pick
a source (``list`` reports, it never chooses). ``reset``, ``delete`` and ``move`` hold the namespace's socket
lock while they remove, and refuse while a serve holds it or a registered serve is live or
unclassifiable, and while a session owner of the namespace works or can not be asked; an idle one is ended first and
none may start until they are done. Where a serve and an owner leave those marks is the caller's
:class:`ServeEvidence`, never an import here.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable, Iterable, Iterator, Mapping, Set as AbstractSet
from contextlib import AbstractContextManager, ExitStack, contextmanager, nullcontext, suppress
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any, NamedTuple

from utils import rmtree_readonly

from agent_runtime.vocabulary import LockUnavailable, try_lock_exclusive, unlock

from agent_runtime.install_roots import (
    BASE_ID, DIR_ENV, ENV, MANIFEST_NAME, CHOSEN_ROOT_BUDGET, MAX_PATH_CHARS, ROOT_BUDGET, NAMESPACE_SCHEMA as SCHEMA, Layout,
    NamespaceRefused, Reason, base_root, is_inside, launcher_spawned, layout, namespace_kind,
    namespace_origin, namespaces_dir, read_active_record, validate_id,
)
from agent_runtime.install_roots import namespace_layout  # probe reads long_paths_enabled where a test replaces it
from agent_runtime.install_roots import FORMER_ROOTS_KEY, former_roots_after_move, path_here
from agent_runtime.install_roots import manifest_guard as guard, stamped_manifest as stamped, write_manifest

__layer__ = "lanes"


class ServeEvidence(NamedTuple):
    """Where a SEPARATE serve process leaves its marks in a store root (each ``None`` / empty: no such mark).

    The caller passes it in: the desktop CLI builds it from the serve's socket lock and registry
    (``hermes_cli.namespace_cmd.serve_evidence``), so this lower feature never imports the serve;
    the phone host, whose one serve is embedded in its own process (no pid row, no socket), passes
    :data:`NO_SEPARATE_SERVE` (RT-PHONE-NAMESPACE-DELETE-BEFORE-SERVE).
    """

    lock_path: Callable[[Path], Path | None]
    owner_path: Callable[[Path], Path | None]
    #: Every registry row in a store root, each with the serve's ``classification``; which rows hold the namespace
    #: is decided here (:data:`BUSY_CLASSIFICATIONS`), never by the caller.
    rows: Callable[[Path], list[dict[str, Any]]]
    instances_dir: Callable[[Path], Path | None]
    #: Why a session owner of a namespace's ROOT can not be ended now; None: there is none, or it is idle.
    owners_busy: Callable[[Path], str | None] = lambda _root: None
    #: Ends the idle ones and lets none start for the body, or raises :class:`LockUnavailable` with the reason; yields
    #: the files that hold them off.
    owners_away: Callable[[Path], AbstractContextManager[Iterable[Path]]] = lambda _root: nullcontext(())


#: A registry row holds its namespace while its serve is live, or while it cannot be classified (the unknown counts
#: as busy, so a verb never removes a store a serve may still be writing). The words are the serve registry's
#: ``classification`` values; only a row proven stale lets a verb run.
BUSY_CLASSIFICATIONS = frozenset({"live", "unknown"})


NO_SEPARATE_SERVE = ServeEvidence(lambda _root: None, lambda _root: None, lambda _root: [], lambda _root: None)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _namespace_manifest(item: Layout) -> dict[str, Any] | None:
    try:
        record = json.loads(item.manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return record if isinstance(record, dict) and record.get("id") == item.id else None


def existing_namespace(ns_id: str, env: Mapping[str, str]) -> Layout:
    """A namespace that provably exists (its manifest names it) — never an arbitrary directory."""
    item = layout(ns_id, env)
    if _namespace_manifest(item) is None:
        raise NamespaceRefused(Reason.NOT_FOUND, f"no namespace {ns_id!r} at {item.root} (no {MANIFEST_NAME})")
    return item


def busy_reason(item: Layout, *, serve: ServeEvidence) -> str | None:
    """Why a serve or a session owner may be using this namespace now, or ``None``. Unclassifiable counts as busy; an
    idle owner does not, as the verbs end it."""
    lock = serve.lock_path(item.store_root)
    if lock is not None and lock.is_file():
        with open(lock, "a+b") as handle:
            try:
                try_lock_exclusive(handle)
            except LockUnavailable:
                return "socket_lock_held"
            unlock(handle)
    return _rows_busy(item, serve) or serve.owners_busy(item.root)


@contextmanager
def _exclusive(item: Layout, serve: ServeEvidence) -> Iterator[None]:
    """Hold the namespace's socket lock for the body, or refuse ``namespace_busy``."""
    lock = serve.lock_path(item.store_root)
    handle = None
    if lock is not None and lock.is_file():
        handle = open(lock, "a+b")
        try:
            try_lock_exclusive(handle)
        except LockUnavailable:
            handle.close()
            raise NamespaceRefused(Reason.BUSY, f"a serve holds {lock}") from None
    try:
        reason = _rows_busy(item, serve)
        if reason:
            raise NamespaceRefused(Reason.BUSY, f"namespace {item.id!r} is in use ({reason})")
        yield
    finally:
        if handle is not None:
            unlock(handle)
            handle.close()


@contextmanager
def nobody_in(item: Layout, serve: ServeEvidence) -> Iterator[frozenset[Path]]:
    """:func:`_exclusive`, with no session owner left either and none that may start, or ``namespace_busy`` before
    anything is touched. Yields the files that hold the namespace: the body leaves them alone (Windows removes no file
    that is held) and :func:`_let_go` removes them after it."""
    with _exclusive(item, serve), ExitStack() as hold:
        try:
            files = hold.enter_context(serve.owners_away(item.root))
        except LockUnavailable as exc:
            raise NamespaceRefused(Reason.BUSY, f"namespace {item.id!r} is in use ({exc})") from None
        lock = serve.lock_path(item.store_root)
        yield frozenset(files) if lock is None else frozenset((*files, lock))


def _rows_busy(item: Layout, serve: ServeEvidence) -> str | None:
    # MUTATION: drop "unknown" from BUSY_CLASSIFICATIONS and test_an_unclassifiable_serve_row_holds_its_namespace reddens.
    for row in serve.rows(item.store_root):
        if row.get("classification") in BUSY_CLASSIFICATIONS:
            return f"serve_instance_{row.get('classification')}:{row.get('pid')}"
    return None


def _refuse_own(ns_id: str, env: Mapping[str, str]) -> None:
    if str(env.get(ENV) or "") == ns_id:
        raise NamespaceRefused(Reason.IN_USE_BY_THIS_PROCESS, f"this process runs in namespace {ns_id!r}")


def _rm(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        rmtree_readonly(path)
    else:
        path.unlink(missing_ok=True)


def _empty(folder: Path, keep: AbstractSet[Path]) -> None:
    """Remove every entry of ``folder`` except the files in ``keep`` and the folders they lie in."""
    for entry in folder.iterdir():
        if entry in keep:
            continue
        if any(entry in kept.parents for kept in keep) and entry.is_dir() and not entry.is_symlink():
            _empty(entry, keep)
        else:
            _rm(entry)


def _let_go(item: Layout, held: AbstractSet[Path]) -> None:
    """Remove the files that held the namespace, and the folders that were left for them."""
    for path in held:
        _rm(path)
    for folder in sorted({parent for path in held for parent in path.parents if item.root in parent.parents},
                         key=lambda parent: -len(parent.parts)):
        with suppress(OSError):
            folder.rmdir()


def _resettable(ns_id: str, env: Mapping[str, str]) -> tuple[Layout, bool]:
    """``(layout, made)``: a namespace, or a folder hermes never made one of (``made`` False).

    RT-QA-LANE-FOLDER-NEITHER-SEEDABLE-NOR-RESETTABLE (ruling 2026-11-15, REVIEW_W1114A_B42): a QA lane
    folder with NO manifest file (a launch wrote into it before any seed) is reset like a namespace, so the
    one-time seed can follow; the seed itself never treats such a folder as fresh. Only a real directory
    directly under the namespaces dir, named by a valid id that is not ``base`` (``layout``) and not the
    caller's own (``reset``); an unreadable or foreign manifest stays ``namespace_not_found``.
    """
    item = layout(ns_id, env)
    if _namespace_manifest(item) is not None:
        return item, True
    lane_folder = (item.root.is_dir() and not item.root.is_symlink() and not item.manifest_path.exists()
                   and item.root.resolve().parent == item.namespaces_dir.resolve())
    if not lane_folder:
        raise NamespaceRefused(Reason.NOT_FOUND, f"no namespace {ns_id!r} at {item.root} (no {MANIFEST_NAME})")
    return item, False


def reset(ns_id: str, env: Mapping[str, str], *, serve: ServeEvidence) -> dict[str, Any]:
    """Empty a namespace back to a fresh manifest (a seed is allowed again) — a manifest-less lane
    folder under the namespaces dir too, which then becomes a namespace (``made_now``)."""
    _refuse_own(validate_id(ns_id), env)
    item, made = _resettable(ns_id, env)
    with nobody_in(item, serve) as held:
        _empty(item.root, held | {item.manifest_path})
    _let_go(item, held)
    _start_over(item)
    reply = {"ok": True, "verb": "reset", "id": item.id, "root": str(item.root)}
    return reply if made else {**reply, "made_now": True}


def _start_over(item: Layout) -> None:
    """The manifest of an emptied namespace: what kind it is, and where it lived before, whose folders may still be there."""
    record = _namespace_manifest(item)
    former = (record or {}).get(FORMER_ROOTS_KEY)
    write_manifest(item.manifest_path, stamped({
        "schema": 1, "id": item.id, "created_at": _now(), "reset_at": _now(), "origin": namespace_origin(record, item.id),
        **({FORMER_ROOTS_KEY: former} if former else {})}))


def delete(ns_id: str, env: Mapping[str, str], *, serve: ServeEvidence, copy: str | None = None) -> dict[str, Any]:
    """Remove a namespace from the disk (Q10: the explicit action or an erasure signal, never sign-out).

    ``copies`` in the answer are the older folders of this namespace that a move kept and that still are there. None of
    them goes unasked: *copy* names the one to remove, instead of the namespace. While one is left the namespace's folder
    stays with its manifest alone, which holds the list, so it can be asked for later."""
    _refuse_own(validate_id(ns_id), env)
    item = existing_namespace(ns_id, env)
    if copy is not None:
        return _delete_copy(item, copy, env, serve)
    origin = namespace_origin(_namespace_manifest(item), item.id)
    with nobody_in(item, serve) as held:
        _empty(item.root, held | {item.manifest_path})
    copies = _copies(item, env)
    # MUTATION: remove it all the same and test_a_removal_names_the_copies_a_move_kept can remove none of them.
    if copies:
        _let_go(item, held)
        _start_over(item)
    else:
        _rm(item.root)
    return {"ok": True, "verb": "delete", "id": item.id, "origin": origin, "root": str(item.root),
            **({"copies": list(copies)} if copies else {})}


def _former(item: Layout) -> set[str]:
    """Each folder the namespace's own manifest says it moved out of, links followed."""
    named = (_namespace_manifest(item) or {}).get(FORMER_ROOTS_KEY)
    return {os.path.realpath(name) for name in named if isinstance(name, str)} if isinstance(named, list) else set()


def _copies(item: Layout, env: Mapping[str, str]) -> dict[str, Layout]:
    """The former folders that still hold this namespace, by path. One that is gone, or that holds something else now, is
    none: its manifest has to name the same namespace."""
    found = {}
    for root in sorted(_former(item) - {os.path.realpath(item.root)}):
        try:
            there = layout(item.id, {**env, DIR_ENV: os.path.dirname(root)}, long_paths=True)
        except NamespaceRefused:
            continue
        # MUTATION: skip the manifest and test_a_removal_names_the_copies_a_move_kept names another account's folder.
        if there.root == Path(root) and _namespace_manifest(there) is not None:
            found[root] = there
    return found


def _delete_copy(item: Layout, copy: str, env: Mapping[str, str], serve: ServeEvidence) -> dict[str, Any]:
    root = os.path.realpath(copy)
    # MUTATION: follow it and test_a_removal_names_the_copies_a_move_kept loses the folder a link points at.
    if os.path.normcase(root) != os.path.normcase(os.path.abspath(copy)):
        raise NamespaceRefused(Reason.CONTAINMENT, f"{copy} is or lies under a link; nothing removed")
    # MUTATION: take any folder and test_a_removal_names_the_copies_a_move_kept loses one that is not on the list.
    if root not in _former(item):
        raise NamespaceRefused(Reason.CONTAINMENT, f"{copy} is no former folder of namespace {item.id!r}; nothing removed")
    there = _copies(item, env).get(root)
    if there is not None:
        with nobody_in(there, serve) as held:
            _empty(there.root, held | {there.manifest_path})
        _rm(there.root)
    return {"ok": True, "verb": "delete", "id": item.id, "root": root, "copies": list(_copies(item, env)),
            **({} if there else {"gone": True})}


def _move_destination(item: Layout, to_dir: str, env: Mapping[str, str]) -> Layout:
    """The namespace's layout under *to_dir*, or a typed refusal: an absolute folder outside the install (the
    base root and this code), outside every namespace (the source's own included) and not a symlink, where
    the namespace's folder does not exist yet or is empty."""
    folder = Path(to_dir).expanduser()
    if not folder.is_absolute():
        raise NamespaceRefused(Reason.CONTAINMENT, f"--to must be an absolute folder, got {to_dir!r}")
    code = Path(__file__).resolve().parents[2]
    # MUTATION: drop the namespaces-dir arm and test_a_move_is_fenced reddens (a move into another namespace lands).
    if is_inside(folder, item.namespaces_dir) or is_inside(item.namespaces_dir, folder) or is_inside(folder, code):
        raise NamespaceRefused(Reason.CONTAINMENT,
                               f"{folder} lies inside a namespace, the namespaces dir or the install; nothing moved")
    probe = folder
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    if folder.is_symlink() or probe.is_symlink() or probe.resolve() != probe.absolute():
        raise NamespaceRefused(Reason.DESTINATION_UNUSABLE, f"{folder} is or lies under a symlink; nothing moved")
    target = layout(item.id, {**env, DIR_ENV: str(folder)})  # the base-root containment and path budget rules
    # MUTATION: ask ``long_paths_enabled`` too and test_a_move_is_fenced's agents could run nothing where they land.
    if sys.platform == "win32" and target.root_length > CHOSEN_ROOT_BUDGET:
        raise NamespaceRefused(Reason.ROOT_TOO_LONG, f"{target.root} is {target.root_length} characters; Windows runs an "
                               f"agent's programs only below a data folder of {CHOSEN_ROOT_BUDGET}, with long paths on "
                               "too. Nothing moved; choose a shorter folder")
    if target.root.is_symlink() or (target.root.exists() and (not target.root.is_dir() or any(target.root.iterdir()))):
        raise NamespaceRefused(Reason.DESTINATION_UNUSABLE, f"{target.root} exists and is not empty; nothing moved")
    return target


def _tree(root: Path, skip: AbstractSet[Path]) -> dict[str, int]:
    """Every file under *root* (symlinks as links) by relative path, with its size; those in *skip* left out."""
    found: dict[str, int] = {}
    for path in root.rglob("*"):
        if path in skip:
            continue
        if path.is_symlink() or path.is_file():
            found[path.relative_to(root).as_posix()] = path.lstat().st_size
    return found


#: One step of a move: ``(the copy's root, the place a stored path means there)``.
MoveStep = Callable[[Path, Callable[[str], str]], object]


def _settle_in(item: Layout, target: Layout, steps: Iterable[MoveStep]) -> None:
    """Make the verified copy at home in its new folder; the source is only read."""
    record = _namespace_manifest(item) or {}
    write_manifest(target.manifest_path, {
        **record, FORMER_ROOTS_KEY: former_roots_after_move(record.get(FORMER_ROOTS_KEY), item.root, target.root)})
    for step in steps:
        step(target.root, partial(path_here, root=target.root))


def move(ns_id: str, to_dir: str, env: Mapping[str, str], *, serve: ServeEvidence, keep: bool = False,
         steps: Iterable[MoveStep] = ()) -> dict[str, Any]:
    """Move a namespace's folder into another namespaces dir (row RT-PKG-HERMES-MOVES-AN-ACCOUNT-FOLDER-ITSELF):
    under the namespace's exclusive hold (refused ``namespace_busy`` while a serve or a working session owner holds it),
    copy, verify every file and its size, note the old folder in the copy's manifest (``install_roots.path_here`` reads
    stored paths by it), then delete the source. ``steps`` (:data:`MoveStep`) put right in the copy what upstream
    code reads by itself, each handed in by the feature that knows it; one that fails undoes the copy. Hermes keeps no
    per-namespace pointer (a namespace is the namespaces dir plus its id), so the answer names the new root and the caller
    saves its own namespaces dir (``HERMES_NAMESPACES_DIR``). With ``keep`` the source stays whole and is named in the
    answer, for a caller that must save the new folder before the old one may go; ``kept`` with ``not_removed`` is an old
    folder that should have gone and could not, perhaps no longer whole. Refused for this process's own namespace and ``base``."""
    import shutil

    _refuse_own(validate_id(ns_id), env)
    item = existing_namespace(ns_id, env)
    target = _move_destination(item, to_dir, env)
    with nobody_in(item, serve) as held:
        try:
            target.root.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(item.root, target.root, symlinks=True, dirs_exist_ok=True,
                            # a socket a killed owner left can not be copied, and says nothing in a new place
                            ignore=lambda folder, names: [n for n in names if (path := Path(folder) / n) in held
                                                          or path.is_socket()])
            # MUTATION: skip the verify and test_a_move_that_copies_short_leaves_the_source reddens.
            if _tree(target.root, frozenset()) != _tree(item.root, held):
                raise OSError("copy differs from its source")
        except OSError as exc:
            _rm(target.root)
            raise NamespaceRefused(Reason.MOVE_FAILED, f"copying {item.root} failed ({type(exc).__name__}); "
                                                       "the namespace stays where it was") from None
        try:
            _settle_in(item, target, steps)
        except Exception as exc:  # health: allow BLE001 -- whatever a step raises, a copy it left half right must go
            # MUTATION: keep the copy and test_a_step_that_fails_undoes_the_move finds it.
            _rm(target.root)
            raise NamespaceRefused(Reason.MOVE_FAILED, f"the copy of {item.root} could not be made ready "
                                                       f"({type(exc).__name__}); the namespace stays where it was") from exc
        answer = {"ok": True, "verb": "move", "id": item.id, "from": str(item.root), "root": str(target.root),
                  "namespaces_dir": str(target.namespaces_dir)}
        # MUTATION: empty it all the same and test_a_move_that_keeps_its_source_leaves_it_whole reddens.
        if keep:
            return {**answer, "kept": str(item.root)}
        why = _not_removed(partial(_empty, item.root, held | {item.manifest_path}))
    why = why or _not_removed(partial(_rm, item.root))
    # MUTATION: let it raise and test_a_move_says_so_when_the_old_folder_stays has no answer.
    return {**answer, "kept": str(item.root), "not_removed": why} if why else answer


def _not_removed(remove: Callable[[], None]) -> str | None:
    """Why the old folder of a finished move stays, whole or in part: a program holds a file there (Windows)."""
    try:
        remove()
    except OSError as exc:
        return type(exc).__name__
    return None


def _namespace_bytes(root: Path) -> int:
    total = 0
    for folder, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(folder, d))]
        for name in files:
            try:
                total += os.lstat(os.path.join(folder, name)).st_size
            except OSError:
                pass
    return total


def _last_serve(item: Layout, serve: ServeEvidence) -> str | None:
    marks = [mark for mark in (serve.owner_path(item.store_root),) if mark is not None]
    folder = serve.instances_dir(item.store_root)
    if folder is not None and folder.is_dir():
        marks.extend(folder.iterdir())
    times = [p.stat().st_mtime for p in marks if p.is_file()]
    return datetime.fromtimestamp(max(times), UTC).isoformat(timespec="seconds") if times else None


def list_namespaces(env: Mapping[str, str], *, serve: ServeEvidence) -> dict[str, Any]:
    """Every namespace of this install: id, kind, size, last serve, busy. Reports; never chooses.
    """
    base = base_root(env)
    folder = namespaces_dir(env, base)
    rows = []
    for entry in sorted(folder.iterdir()) if folder.is_dir() else []:
        try:
            item = layout(validate_id(entry.name), env, long_paths=True)
        except NamespaceRefused:
            continue
        manifest = _namespace_manifest(item)
        if manifest is None:
            continue
        rows.append({
            "id": item.id, "kind": namespace_kind(item.id), "origin": namespace_origin(manifest, item.id),
            "root": str(item.root),
            "size_bytes": _namespace_bytes(item.root), "last_serve_at": _last_serve(item, serve), "busy": busy_reason(item, serve=serve),
            "created_at": manifest.get("created_at"), "seeded_from": manifest.get("seeded_from"),
        })
    return {"ok": True, "verb": "list", "base_root": str(base), "namespaces_dir": str(folder), "namespaces": rows}


def probe_namespace(env: Mapping[str, str], ns_id: str | None = None,
                    keys: Callable[[Layout], None] = lambda _item: None) -> dict[str, object]:
    """``hermes namespace probe``: the launcher's pre-spawn capability check. Reads only; writes nothing.
    *keys* refuses a namespace whose keys the system store keeps and does not open. ``copies`` are the older folders of
    the asked id that ``delete`` would name, before anything is removed."""
    out: dict[str, object] = {
        "schema": SCHEMA, "namespaces_dir": None, "base_root": None, "root_budget": ROOT_BUDGET,
        "max_path": MAX_PATH_CHARS, "long_paths": namespace_layout.long_paths_enabled(), "launcher_spawned": launcher_spawned(env),
        "namespace": None, "root": None, "root_length": None, "active": None, "refusal": None, "epoch": None, "copies": [],
    }
    try:
        base = base_root(env)
        out["base_root"], out["namespaces_dir"] = str(base), str(namespaces_dir(env, base))
        out["active"] = read_active_record(base)
        requested = ns_id if ns_id is not None else (str(env.get(ENV) or "") or None)
        if requested is not None:
            out["namespace"] = validate_id(requested)
            if requested != BASE_ID:
                item = layout(requested, env, long_paths=True)
                out["root"], out["root_length"] = str(item.root), item.root_length
                out["copies"] = list(_copies(item, env))
                layout(requested, env)  # the budget refusal, reported beside the length it measured
                decision = guard(item.manifest_path, write=False)
                out["epoch"] = decision.payload()
                if decision.refusal is not None:
                    raise NamespaceRefused(Reason.EPOCH_NEWER, decision.detail(item.id))
                keys(item)
    except NamespaceRefused as exc:
        out["refusal"] = {"reason": exc.reason.value, "detail": exc.detail}
    return out
