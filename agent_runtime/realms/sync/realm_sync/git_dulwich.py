"""The pure-Python git's answers to the realm-sync port (``git_port.SyncGit``), for a device with no git program.

A phone runs realm sync through ``dulwich`` (plan
``docs/agent-runtime-harness/planned/phone-realm-sync-dulwich-2026-11-16.md``, owner RULED dulwich).
This module NEVER starts a process (iOS ``subprocess`` raises ``ENOTSUP``): no ``porcelain``
network verb, no transport guessed from a URL, and commits are built from objects, so no hook
in ``.git/hooks`` can run. ``tests/agent_runtime/test_realm_sync_dulwich_spawns_nothing.py``
pins that negative over every ``git_dulwich*.py`` module's source.

Where dulwich and git differ, this module answers as GIT does, because the shared contract
suite (``tests/agent_runtime/test_realm_sync_git_port.py``) holds both backends to one answer:
- ``remote_remove`` also deletes ``refs/remotes/<name>/*`` (``porcelain.remote_remove`` drops only
  the config section, and ``_follow_server_repository`` relies on stale tracking refs going);
- ``add`` stages the deletions under its paths, as ``git add <path>`` has since git 2.0
  (``porcelain.add`` stages none).
A failing step raises the same ``RealmSyncError`` codes the binary half raises.
"""


from __future__ import annotations

from agent_runtime.realms.sync.realm_sync.git_dulwich_history import DulwichHistorySteps
from agent_runtime.realms.sync.realm_sync.git_dulwich_remote import DulwichRemoteSteps

__layer__ = "stores"
__all__ = ["DulwichSyncGit"]


class DulwichSyncGit(DulwichRemoteSteps, DulwichHistorySteps):
    """``git_port.SyncGit`` over dulwich, for the clone at ``repo``."""
