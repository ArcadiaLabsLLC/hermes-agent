"""What the serve hands console drafts: the process probe for a left-over attempt's liveness and this installation's id."""

from __future__ import annotations

__layer__ = "lanes"


def suggestion_process_probe():
    """The process probe console drafts read a left-over attempt's liveness with: the pid
    registry's on the desktop, the single-process stand-in on the phone, whose wheel leaves
    the registry out."""
    try:
        from agent_runtime.install_roots import default_process_probe
    except ImportError as exc:
        if exc.name != "agent_runtime.install_roots.serve_liveness":
            raise
        from agent_runtime.console import single_process_probe

        return single_process_probe()
    return default_process_probe()


def suggestion_install_id() -> str:
    """This installation's id, read in the caller's home scope: console drafts refuse a call naming another."""
    from agent_runtime.install_roots import read_install_identity
    from agent_runtime.install_roots import roots

    return read_install_identity(roots.store_root()).install_id

