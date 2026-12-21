"""What the serve hands console drafts: this installation's id."""

from __future__ import annotations

__layer__ = "lanes"


def suggestion_install_id() -> str:
    """This installation's id, read in the caller's home scope: console drafts refuse a call naming another."""
    from agent_runtime.install_roots import read_install_identity
    from agent_runtime.install_roots import roots

    return read_install_identity(roots.store_root()).install_id

