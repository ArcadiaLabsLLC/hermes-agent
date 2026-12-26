"""The host secure-store seam: credentials and chat history on a phone (embedded-hermes Stage 2).

When the embedding host (the Launcher's in-process wire on a phone) binds a store,
every credential store Hermes writes (which file follows which home:
``docs/agent-runtime-harness/09-multi-device-runtime.md``) lives in the host's secure
store through three callbacks. Chat history is upstream's own files: on a phone the
host puts the OS's file protection and a no-cloud-backup mark on the history folder
through a fourth callback (``protect_history_dir``), which the embedded serve calls
before it starts. Unbound, nothing here runs and every store
is byte-for-byte upstream's.

- ``binding``: the host secure-store callback contract and the one process-wide binding to the host's store.
- ``secret_files``: reads, writes and deletes path-keyed secret files in the host secure store, for upstream's
  credential seams.
- ``kept_files``: Windows' bundled desktop: a key file stays at its path as a note naming its content in the store.
- ``desktop``: the bundled desktop's OS secure store (Windows DPAPI or the system keyring) behind the callback
  contract; its process-start bind is ``hermes_cli.fork_install.desktop_secure_store``, command-start's.
"""

from __future__ import annotations

__layer__ = "models"
