"""Keeps a secret file private on this host: owner-only atomic writes and the store file lock, the Windows
access-list narrowing, the host secure store (a phone's credentials and chat history, the desktop OS keystore)
and a read-only open of a store this process cannot write.

Modules, lowest layer first:

- ``read_only_snapshot``: opens a WAL store read-only when this process cannot write its directory.
- ``file_io``: typed-outcome reads and writes of per-root store files, secure JSON writes and the store file lock.
- ``file_io_windows``: narrows a Windows store file's access list (the DACL) to the current user, in-process.
- ``host_store/``: the host secure-store seam (``binding``, ``desktop``) and ``secret_files``, the credential-file
  seam the upstream fork lines import through this door.

The surface is served lazily (PEP 562, ``lazy_door``), so a caller that wants one name loads one module.
"""

from __future__ import annotations

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

_LAZY_EXPORTS: dict[str, str] = {
    "HostStoreError": "agent_runtime.secret_files.host_store.binding",
    "OutsideStoreRoot": "agent_runtime.secret_files.host_store.binding",
    "binding": "agent_runtime.secret_files.host_store.binding",
    "desktop": "agent_runtime.secret_files.host_store.desktop",
    "kept_files": "agent_runtime.secret_files.host_store.kept_files",
    "narrow_windows_acl": "agent_runtime.secret_files.file_io",
    "prepare_windows_replace": "agent_runtime.secret_files.file_io",
    "read_json_object": "agent_runtime.secret_files.file_io",
    "read_only_snapshot": "agent_runtime.secret_files.read_only_snapshot",
    "require": "agent_runtime.secret_files.host_store.binding",
    "secret_files": "agent_runtime.secret_files.host_store.secret_files",
    "store_lock": "agent_runtime.secret_files.file_io",
    "unbind_host_store": "agent_runtime.secret_files.host_store.binding",
    "write_secure_json": "agent_runtime.secret_files.file_io",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
