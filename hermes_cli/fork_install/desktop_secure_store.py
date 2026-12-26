"""Bind the bundled desktop Hermes to the OS secure store at process start.

The switch is ``auth.os_secure_store`` (default off: full Hermes is unchanged; on in
``bundled-desktop.yaml``). On, every Hermes process of the install binds the same store
before it reads a credential — the ``hermes_cli.main`` entry (so ``harness serve`` on
stdio or the socket, and the ``auth login`` sign-in child it spawns); the conversations run in
the serve's own process (the worker child is retired), so they read under the serve's binding. A store that is not available is a
typed refusal (:class:`~agent_runtime.secret_files.host_store.desktop.SecureStoreUnavailable`): the
process exits rather than writing a sign-in in plaintext.

Chat history is NOT moved: the ruling covers sign-ins; desktop chat history stays a plain
file by owner ruling 2026-09-29, and the store passes no ``protect_history_dir``.
``tests/agent_runtime/test_desktop_host_store.py`` pins it.

Windows, in a namespace: the key files stay as notes that name their content in the store
(``host_store.kept_files``), so the ``secure_store`` fact there is ``"kept_files"`` and nothing else. Every process binds
at its start, and the binding is asleep until that fact is set: only the agent service takes the files in
(``secure_store_move``), and a process that was running before follows at its next read.

Shared namespace (RT-NAMESPACE-SECURE-STORE-SHARED, owner Q3 2026-10-20): both editions open ONE
namespace, and a bound process keeps its sign-ins in the store, not in plaintext — which would leave a
file-reading Developer Edition signed out of every provider. So the secure store is also a NAMESPACE fact:
the first bind records ``secure_store: true`` in the namespace's ``namespace.json``, and every edition
binds where that fact is set, whatever its own ``auth.os_secure_store`` says. The blobs live under the
namespace root (``<namespace>/secure-store``), which both editions resolve identically.

Elsewhere nothing is moved: a plaintext credential file an older bundled install left stays where it is (no-legacy
ruling, owner 2026-11-23); a sign-in made before the store is made again.
"""

from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path
from typing import Callable, Optional

from agent_runtime.secret_files import HostStoreError, read_only_snapshot
from agent_runtime.secret_files import binding as _binding
from agent_runtime.secret_files import desktop as _desktop
from agent_runtime.secret_files import kept_files as _kept
from agent_runtime.install_roots import namespace_manifest

__layer__ = "lanes"

logger = logging.getLogger(__name__)

SWITCH = ("auth", "os_secure_store")
BLOB_DIR_NAME = "secure-store"
DEFAULT_PROFILE = "default"
#: The ``namespace.json`` key that makes the secure store a namespace fact.
NAMESPACE_FACT = "secure_store"


def os_secure_store_enabled() -> bool:
    """``auth.os_secure_store`` (default off: full Hermes keeps upstream's files), or the namespace fact."""
    from agent_runtime.install_roots import config_switch

    return config_switch(*SWITCH, default=False) or namespace_secure_store()


def _own_manifest_path() -> Optional[Path]:
    """This process's ``namespace.json``, or None on the base root."""
    from agent_runtime.install_roots import NamespaceRefused, layout, namespace_stamp

    ns_id = namespace_stamp()
    if not ns_id:
        return None
    try:
        return layout(ns_id, os.environ, long_paths=True).manifest_path
    except NamespaceRefused:
        return None


def _manifest_record(path: Path) -> Optional[dict]:
    try:
        record = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    return record if isinstance(record, dict) else None


def namespace_secure_store() -> bool:
    """True when this process's namespace records that its sign-ins live in the OS secure store."""
    path = _own_manifest_path()
    record = None if path is None else _manifest_record(path)
    return bool(record) and record.get(NAMESPACE_FACT) is True


def record_namespace_secure_store() -> bool:
    """Set the namespace fact at bind (first binder wins; idempotent). True when this call wrote it."""
    path = _own_manifest_path()
    record = None if path is None else _manifest_record(path)
    if record is None or record.get(NAMESPACE_FACT) is True:
        return False
    try:
        namespace_manifest.write_manifest(path, {**record, NAMESPACE_FACT: True})
    except OSError as exc:  # never move a sign-in another edition could then not find
        raise HostStoreError(f"could not record {NAMESPACE_FACT} in {path}: {exc}; plaintext kept") from exc
    return True


class KeptInStore:
    """This process's kept files over *root*: opened at the first use, awake once the namespace says so."""

    def __init__(self, root: Path, manifest: Path,
                 open_store: Callable[[Path], _desktop._SecureStoreBase] | None = None) -> None:
        self.root, self.manifest, self._open_store = root, manifest, open_store or _desktop.os_secure_store
        self._files: Optional[_kept.KeptFiles] = None
        self._awake, self._seen = False, None

    def awake(self) -> bool:
        if self._awake:
            return True
        try:
            found = self.manifest.stat()
        except OSError:
            return False
        seen = (found.st_mtime_ns, found.st_size, found.st_ino)
        if seen != self._seen:
            self._awake, self._seen = kept_in_store(self.manifest), seen
        return self._awake

    def files(self) -> _kept.KeptFiles:
        """Raises :class:`SecureStoreUnavailable` or :class:`SecretUnreadable`."""
        if self._files is None:
            files = self.fresh()
            files.check()
            self._files = files
        return self._files

    def fresh(self) -> _kept.KeptFiles:
        return _kept.KeptFiles(self.root, self._open_store)


def kept_in_store(manifest: Path) -> bool:
    return (_manifest_record(manifest) or {}).get(NAMESPACE_FACT) == namespace_manifest.KEPT_FILES


def windows_namespace() -> Optional[Path]:
    """The ``namespace.json`` of a Windows process in a namespace, whose key files the store may keep; else None. A newer
    Hermes' namespace is left alone: the service's start refuses it."""
    return _own_manifest_path() if sys.platform == "win32" and not namespace_manifest.store_is_newer() else None


def _bind_kept(manifest: Path, open_store: Callable[[Path], _desktop._SecureStoreBase] | None) -> _binding.HostStoreBinding:
    from hermes_constants import get_default_hermes_root, get_hermes_home

    kept = KeptInStore(Path(os.path.abspath(get_default_hermes_root())), manifest, open_store)
    if kept.awake():
        kept.files()  # a store that does not open ends the start here, before anything reads a key
    nothing = _binding.HostStoreCallbacks(read=lambda _slot: None, write=_no_slots, delete=_no_slots)
    current = _binding.bind_host_store(nothing, profile=DEFAULT_PROFILE, store_root=kept.root, files=kept.files,
                                       active=kept.awake)
    if kept.awake():
        _reload_dotenv(Path(os.path.abspath(get_hermes_home())))
    return current


def _no_slots(*_args: object) -> None:
    raise HostStoreError("the kept files are reached by their paths")


def _profile_name(home: Path) -> str:
    return home.name if home.parent.name == "profiles" and home.name else DEFAULT_PROFILE


def _reload_dotenv(home: Path) -> None:
    """Publish the (now store-held) ``.env`` again: the entry's first load ran before the bind."""
    from hermes_cli.env_loader import load_hermes_dotenv

    load_hermes_dotenv(hermes_home=home, load_external_secrets=False)


def bind_desktop_host_store(
    *, store_factory: Optional[Callable[[Path], _desktop._SecureStoreBase]] = None,
) -> Optional[_binding.HostStoreBinding]:
    """Switched on: bind the OS secure store over the install's root. Else None.

    Raises :class:`HostStoreError` (``SecureStoreUnavailable`` among them) and leaves the
    process unbound when the store cannot be used.
    """
    existing = _binding.held()
    if existing is not None:
        return existing
    if (manifest := windows_namespace()) is not None:
        return _bind_kept(manifest, store_factory)
    if not os_secure_store_enabled():
        return None
    from hermes_constants import get_default_hermes_root, get_hermes_home

    home = Path(os.path.abspath(get_hermes_home()))
    root = Path(os.path.abspath(get_default_hermes_root()))
    store = (store_factory or _desktop.os_secure_store)(root / BLOB_DIR_NAME)
    current = _binding.bind_host_store(store.callbacks(), profile=_profile_name(home), store_root=root)
    try:
        # The fact first: an edition that missed it would read plaintext the store now holds instead.
        record_namespace_secure_store()
        _reload_dotenv(home)
    except BaseException:
        _binding.unbind_host_store()
        raise
    return current


def bind_desktop_host_store_or_exit() -> None:
    """The entry points' call: bind when switched on; a refusal ends the process (exit 2), never plaintext.

    Every process start also lets the store reader open an unwritable, checkpointed home
    (RT-SESSIONS-EXPORT-HOME-WRITES), whatever the switch says.
    """
    read_only_snapshot.install()
    try:
        bind_desktop_host_store()
    except HostStoreError as exc:
        # The store does not open (no such store here), or it opens and does not give back what it kept.
        error = "secure_store_unreadable" if isinstance(exc, _desktop.SecretUnreadable) else "secure_store_unavailable"
        print(json.dumps({"ok": False, "error": error, "detail": str(exc)}))
        sys.stdout.flush()
        raise SystemExit(2) from exc
