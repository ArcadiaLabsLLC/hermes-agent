"""The names of the files a serve leaves in its store root, and the words for an owner record that will not read.

Named here, below the serve, so discovery, the backup exclusions and the core cache can name them without importing
the daemon shell, which the phone wheel does not ship.
"""

from __future__ import annotations

__layer__ = "models"

__all__ = [
    "NON_ROW_SUFFIXES",
    "OWNER_STATE_ABSENT",
    "OWNER_STATE_MALFORMED",
    "OWNER_STATE_UNREADABLE",
    "SERVE_AUTH_TOKEN_FILENAME",
    "SERVE_ENDED_SUFFIX",
    "SERVE_INSTANCES_DIRNAME",
    "SERVE_STDERR_SUFFIX",
    "SOCKET_LOCK_FILENAME",
    "SOCKET_OWNER_FILENAME",
]

#: Lives beside the other per-root runtime state, under ``<store_root>``.
#:
#: MUST NOT be added to any freshness fingerprint (serve's
#: ``_FINGERPRINT_ROOT_FILES``/``_FINGERPRINT_STORE_DIRS``, or
#: ``stream._scope_fingerprint``): the file APPEARS at first boot, which inside
#: a fingerprint would cold the read-model cache exactly when a fresh runtime
#: is warming up. Same rationale as ``dispatch_delivery.DRAIN_STATE_FILENAME``
#: and the per-session turn store's documented exclusion.
SERVE_AUTH_TOKEN_FILENAME = "serve_auth_token"


#: The serve's per-root daemon files.
SERVE_INSTANCES_DIRNAME = "serve_instances"

#: The end-reason sidecar's filename tail, ``serve_instances/<pid>.ended.json``. It shares the row's directory on
#: purpose (one place to create, sandbox and exclude from fingerprints); the price is that the row scan must tell
#: two shapes apart, which a naive ``*.json`` glob does not.
SERVE_ENDED_SUFFIX = ".ended.json"

#: The service runtime's own stderr, ``serve_instances/<pid>.stderr.log``. Not ``.json`` so the row glob cannot
#: see it, yet named and pinned by a test: "the glob happens not to match" survives only until the glob widens.
SERVE_STDERR_SUFFIX = ".stderr.log"

#: Everything in this directory that is NOT a registry row.
NON_ROW_SUFFIXES = (SERVE_ENDED_SUFFIX, SERVE_STDERR_SUFFIX)

SOCKET_LOCK_FILENAME = "serve_socket.lock"
OWNER_STATE_ABSENT = "absent"
OWNER_STATE_UNREADABLE = "sidecar_unreadable"
OWNER_STATE_MALFORMED = "sidecar_malformed"
SOCKET_OWNER_FILENAME = "serve_socket.owner.json"
