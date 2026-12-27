"""Path-keyed secret files in the host secure store — what the upstream credential seams call.

Every credential store in the census is a file under ``HERMES_HOME`` / ``HERMES_AUTH_HOME``
/ the default root. The upstream seams are one line each: ``path = view(path)`` in a
reader (unbound, :func:`view` returns *path* itself), or ``if bound(): return
write_json(...)`` in a writer. Bound, :class:`HostSecretFile` answers the reader's own
``exists`` / ``is_file`` / ``read_text`` / ``read_bytes`` / ``unlink`` calls from the
host store, so the reader's parsing and error handling run unchanged.

The view has no ``__fspath__`` on purpose: code that hands it to ``open()`` or
``shutil`` fails loudly instead of silently touching the disk path. A path outside
the store root is REFUSED: it reads as absent and writes raise
:class:`~agent_runtime.secret_files.host_store.binding.OutsideStoreRoot`. Every write also
unlinks a plaintext file left at the disk path, so a bound store never leaves one.
"""

from __future__ import annotations

import contextlib
import contextvars
import json
import logging
import os
from pathlib import Path
from typing import Any, Optional, Union

from agent_runtime.secret_files.host_store import binding as _binding
from agent_runtime.secret_files.host_store.binding import HostStoreError, OutsideStoreRoot

__layer__ = "stores"

logger = logging.getLogger(__name__)

PathLike = Union[str, "os.PathLike[str]"]


def bound() -> bool:
    return _binding.bound()


def _slot_or_none(path: PathLike) -> Optional[str]:
    try:
        return _binding.require().slot(path)
    except OutsideStoreRoot:
        logger.info("host store: refused a read outside the store root: %s", os.fspath(path))
        return None


def _sweep_plaintext(path: PathLike) -> None:
    try:
        Path(os.fspath(path)).unlink(missing_ok=True)
    except OSError as exc:
        raise HostStoreError(f"a plaintext secret file at {os.fspath(path)} could not be removed: {exc}") from exc


def read_bytes(path: PathLike) -> Optional[bytes]:
    slot = _slot_or_none(path)
    if slot is None:
        return None
    if (files := _binding.require().files) is not None:
        return files().read(Path(os.fspath(path)))
    value = _binding.require().callbacks.read(slot)
    return None if value is None else bytes(value)


def exists(path: PathLike) -> bool:
    return read_bytes(path) is not None


_removal: contextvars.ContextVar[bool] = contextvars.ContextVar("secret_files_removal", default=False)


@contextlib.contextmanager
def removal(it_is: bool = True) -> Any:
    """Around a write by which the person takes a key or a sign-in out of a file: the version it replaces goes at once.
    After an ordinary write that version waits its month (``kept_files``)."""
    token = _removal.set(it_is)
    try:
        yield
    finally:
        _removal.reset(token)


def write_bytes(path: PathLike, data: bytes) -> None:
    current = _binding.require()
    slot = current.slot(path)  # raises OutsideStoreRoot: never a write outside the root
    if current.files is not None:
        current.files().write(Path(os.fspath(path)), bytes(data), replaced_goes=_removal.get())
        return
    current.callbacks.write(slot, bytes(data))
    _sweep_plaintext(path)


def write_text(path: PathLike, text: str) -> None:
    write_bytes(path, text.encode("utf-8"))


def write_json(path: PathLike, data: Any, *, indent: int = 2, **dump_kwargs: Any) -> None:
    dump_kwargs.pop("mode", None)
    dump_kwargs.pop("fsync_dir", None)
    dump_kwargs.setdefault("ensure_ascii", False)
    write_text(path, json.dumps(data, indent=indent, **dump_kwargs))


def delete(path: PathLike) -> bool:
    """Forget *path*'s slot; True when it held a value. Outside the root: nothing to forget."""
    slot = _slot_or_none(path)
    if slot is None:
        return False
    current = _binding.require()
    if current.files is not None:
        return current.files().delete(Path(os.fspath(path)))
    present = current.callbacks.read(slot) is not None
    current.callbacks.delete(slot)
    _sweep_plaintext(path)
    return present


def _kept_files(path: PathLike) -> Any:
    current = _binding.current()
    return current.files() if current is not None and current.files is not None and current.contains(path) else None


def came_in(path: PathLike) -> None:
    """After a restore wrote a whole file to *path*: where the store keeps the files, it is the new value. Else nothing."""
    if (kept := _kept_files(path)) is not None:
        try:
            kept.came_in(Path(os.fspath(path)))
        except HostStoreError as exc:  # the restore's own report has the errors of the disk
            raise OSError(str(exc)) from exc


def removing(folder: PathLike) -> Any:
    """Around the person's removal of a whole profile: what the store keeps for it goes too. Else nothing."""
    kept = _kept_files(folder)
    return contextlib.nullcontext() if kept is None else kept.removing(Path(os.fspath(folder)))


class HostSecretFile:
    """A secret file answered by the host store (the reader-side view of one path)."""

    __slots__ = ("path",)

    def __init__(self, path: PathLike):
        self.path = Path(os.fspath(path))

    def __repr__(self) -> str:
        return f"HostSecretFile({str(self.path)!r})"

    def __str__(self) -> str:
        return str(self.path)

    @property
    def name(self) -> str:
        return self.path.name

    def exists(self) -> bool:
        return exists(self.path)

    def is_file(self) -> bool:
        return exists(self.path)

    def read_bytes(self) -> bytes:
        data = read_bytes(self.path)
        if data is None:
            raise FileNotFoundError(f"{self.path} (host secure store)")
        return data

    def read_text(self, encoding: str = "utf-8", errors: str = "strict") -> str:
        return self.read_bytes().decode(encoding, errors)

    def write_bytes(self, data: bytes) -> int:
        write_bytes(self.path, data)
        return len(data)

    def write_text(self, text: str, encoding: str = "utf-8", errors: str = "strict") -> int:
        return self.write_bytes(text.encode(encoding, errors))

    def unlink(self, missing_ok: bool = False) -> None:
        if not delete(self.path) and not missing_ok:
            raise FileNotFoundError(f"{self.path} (host secure store)")

    def stat(self):
        if _binding.bound() and _binding.require().files is not None:
            return self.path.stat()  # the note's: it is replaced with every write
        raise FileNotFoundError(f"{self.path} is held by the host secure store, not the disk")

    def with_suffix(self, suffix: str) -> Path:
        return self.path.with_suffix(suffix)

    def with_name(self, name: str) -> Path:
        """Sibling metadata path, including upstream's non-secret write lock."""
        return self.path.with_name(name)


def view(path: PathLike) -> Any:
    """*path* itself when unbound, and outside the folder of the kept files; bound, a :class:`HostSecretFile` over the same path."""
    current = _binding.current()
    if current is None:
        return path
    if current.files is not None and not isinstance(path, HostSecretFile) and not current.contains(path):
        return path  # another install's folder, which this store does not keep
    return path if isinstance(path, HostSecretFile) else HostSecretFile(path)


def read_json_or_empty(path: PathLike) -> dict:
    """``utils.files.read_json_or_empty`` for a secret file: that one opens a disk path, which a kept file does not have."""
    try:
        data = json.loads(view(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def is_view(path: Any) -> bool:
    return isinstance(path, HostSecretFile)


def external_logins_refused() -> bool:
    """Bound: the machine-wide borrowed CLI logins (Claude Code, Codex, Qwen, gh) are refused."""
    return _binding.bound()


def _known_platform_names() -> set:
    """Every platform value this process can name: the built-in ``Platform`` members, the bundled
    platform plugins and the plugins registered at run time (a user plugin never loaded here is
    listed by name only)."""
    from gateway.config import Platform

    names = {member.value for member in Platform}
    with contextlib.suppress(Exception):  # no plugins/platforms tree (the phone wheel): built-ins only
        from agent_runtime.upstream_doors import scan_bundled_platform_names

        names |= scan_bundled_platform_names()
    with contextlib.suppress(Exception):
        from gateway.platform_registry import platform_registry
        names |= {entry.name for entry in platform_registry.plugin_entries()}
    return names


def with_slotted_platforms(platforms: Any, directory: PathLike, tail: str) -> Any:
    """``gateway.pairing.PairingStore._all_platforms``'s seam: *platforms* itself when unbound.

    Bound, the pairing files live in host-store slots and a slot has no directory listing, so
    each platform this process can name is asked of the store and the ones held there join the
    disk listing *platforms*.
    """
    if not _binding.bound() or _binding.require().files is not None:  # kept files are listed as upstream lists them
        return platforms
    listed = list(platforms)
    return listed + [p for p in sorted(_known_platform_names() - set(listed))
                     if exists(Path(os.fspath(directory)) / f"{p}{tail}")]
