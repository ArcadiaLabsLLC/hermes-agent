"""The agent service takes the key files of its namespace into Windows' store, and keeps them in order after that.

Only the Hermes that comes with Eternia does it, at the start of its service, in its own namespace and never in a base
root. The steps, each on disk before the next: every plain key file is copied into the store; the copies are read back
through a store opened anew; the namespace says that the store keeps them (``namespace_manifest.KEPT_FILES``); each file
is replaced by the note that names its copy. Stopped before the third step the files count and the copies are left to
``KeptFiles.drop_unused``; stopped after it a file that is still plain counts until :meth:`KeptFiles.settle` takes it in at the next
start. Then the copies Hermes made of them go under the store's ``set-aside``. While another service or a working
session owner runs on the namespace nothing is begun; an idle owner is ended as an update ends it, and none starts until
it is done.

What happened is told to Eternia by ``kept_files.told``.
"""

from __future__ import annotations

import logging
import os
import shutil
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Optional

from agent_runtime.install_roots import NamespaceRefused, Reason, namespace_manifest
from agent_runtime.secret_files import HostStoreError
from agent_runtime.secret_files import desktop as _desktop
from agent_runtime.secret_files import kept_files as _kept
from hermes_cli.fork_install import desktop_secure_store as _bind

__layer__ = "lanes"

logger = logging.getLogger(__name__)


def keep_the_key_files(nobody_else: Callable[[], AbstractContextManager[Any]], *,
                       open_store: Optional[Callable[[Path], Any]] = None) -> None:
    """The agent service's call, before it reads a key. Never raises over a file that stays plain; a namespace whose
    store does not open was already refused by the bind. *nobody_else* holds the namespace for the move, or raises
    :class:`NamespaceRefused` while somebody uses it (``hermes_cli.namespace_cmd.nobody_in_here``)."""
    from agent_runtime.install_roots import config_switch, install_is_bundled
    from hermes_constants import get_default_hermes_root

    if (manifest := _bind.windows_namespace()) is None:
        return _kept.tell("file")
    kept = _bind.KeptInStore(Path(os.path.abspath(get_default_hermes_root())), manifest, open_store)
    aside: list[str] = []
    try:
        if kept.awake():
            try:
                kept.files().settle(aside)
            finally:
                for name in aside:
                    logger.warning("key files: %s was changed by another program; its content was put aside, the store's stays", name)
            _put_copies_aside(kept.files())
            _clean_up(kept.files())
            return _kept.tell("system_store", set_aside=aside)
        if not config_switch(*_bind.SWITCH, default=install_is_bundled()):
            return _kept.tell("file")
        with nobody_else():
            _take_in(kept)
        _put_copies_aside(kept.fresh())
        return _kept.tell("system_store")
    except _desktop.SecureStoreUnavailable:
        return _kept.tell("file", "no_store")
    except NamespaceRefused as exc:
        return _kept.tell("file", "in_use" if exc.reason == Reason.BUSY else "failed")
    except (HostStoreError, OSError) as exc:
        # The kind only: an error's own words may name what it was handed.
        logger.warning("key files: not taken into the store (%s)", type(exc).__name__)
        return _kept.tell("system_store" if kept.awake() else "file", "failed", aside)


def _put_copies_aside(files: _kept.KeptFiles) -> None:
    """Hermes' own copies of the key files. The keys themselves are kept already, so its failure is only logged."""
    try:
        for name in files.put_copies_aside():
            logger.warning("key files: the copy %s could not be put aside and stays; the next start tries again", name)
    except (HostStoreError, OSError) as exc:
        logger.warning("key files: the copies were not looked through (%s)", type(exc).__name__)


def _clean_up(files: _kept.KeptFiles) -> None:
    """Says nothing of the keys, so its failure is only logged: the next start looks again."""
    try:
        files.drop_unused()
    except (HostStoreError, OSError) as exc:
        logger.warning("key files: unused contents were not cleaned up (%s)", type(exc).__name__)


def _take_in(kept: _bind.KeptInStore) -> None:
    files = kept.fresh()
    files.folders_told_apart()
    copies = [(path, raw, files.keep_content(raw)) for path, raw in files.plain()]
    files.write_check()
    again = kept.fresh()
    again.check()
    # MUTATION: skip this and test_a_store_that_gives_back_something_else_is_not_used reddens.
    if any(again.contents.read(ref) != raw for _path, raw, ref in copies):
        raise HostStoreError("the system store did not give back what was copied; the files stay")
    _say_kept(kept.manifest)
    for path, raw, ref in copies:
        if (now := path.read_bytes() if path.exists() else None) == raw:
            again.put_note(path, ref)
        elif now is not None and _kept.parse(path, now)[0] is None:  # written since it was copied: that is the newer one
            again.take_in(path, now)


def _say_kept(manifest: Path) -> None:
    record = _bind._manifest_record(manifest)
    if record is None:
        raise HostStoreError("the namespace's record is not there; the files stay")
    kept = {**record, _bind.NAMESPACE_FACT: namespace_manifest.KEPT_FILES}
    namespace_manifest.write_manifest(manifest, namespace_manifest.stamped(kept))


def start_over(root: Path, manifest: Path, *, open_store: Optional[Callable[[Path], Any]] = None) -> dict[str, Any]:
    """The person's own press, when the store no longer opens what it kept: the locked folder is put aside, whole, and a
    new empty one takes its place. The caller holds the namespace. A second press finishes a first one that stopped."""
    kept = _bind.KeptInStore(root, manifest, open_store)
    if not kept.awake():
        raise NamespaceRefused(Reason.NOT_FOUND, "this namespace's keys are not kept in the system store; nothing to start over")
    try:
        kept.files()
    except _desktop.SecureStoreUnavailable as exc:
        raise NamespaceRefused(Reason.CONTAINMENT, f"this Hermes has no system store to start over with: {exc}") from exc
    except HostStoreError:
        pass
    else:
        raise NamespaceRefused(Reason.IN_USE_BY_THIS_PROCESS, "the system store opens; nothing was put aside")
    folder, aside = root / _kept.STORE_DIR, None
    if folder.exists():
        aside = root / f"{_kept.STORE_DIR}-set-aside-{datetime.now(UTC):%Y%m%dT%H%M%S}"
        os.rename(folder, aside)
    try:
        kept.fresh().write_check()
        kept.fresh().check()
    except (HostStoreError, OSError):  # a new one does not open either: everything as it was
        shutil.rmtree(folder, ignore_errors=True)
        if aside is not None:
            os.rename(aside, folder)
        raise
    return {"ok": True, "set_aside": str(aside) if aside else None}
