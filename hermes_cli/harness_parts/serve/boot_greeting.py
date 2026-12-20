"""The store root and the three greeting blocks a serve reads before ``ready``: build, auth, install.

They run BEFORE ``ready`` because ``ready`` is the frame that carries them: a client that has to
ask a second question to learn what code it just connected to has a window in which it does not
know, and windows like that are how a stale service serves a whole session before anyone notices.
Each block always states its own outcome (``unknown``/``error:…``), never absence: a missing block
would read as "old runtime".
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from hermes_cli.harness_parts.serve.boot_steps import best_effort

__layer__ = "lanes"

__all__ = ["GreetingBlocks", "read_greeting"]


@dataclass(frozen=True)
class GreetingBlocks:
    """What the serve found about itself: its store root and the build, auth and install blocks."""

    store_root: Path | None
    build: dict[str, Any]
    auth: dict[str, Any]
    install: dict[str, Any]

    @property
    def runtime_root(self) -> str | None:
        return None if self.store_root is None else str(self.store_root)


def _store_root() -> Path:
    from agent_runtime.install_roots import roots

    return roots.store_root()


def _refresh_brain_paths() -> None:
    """The brain-path list Eternia reads without a serve call (RT-BRAIN-PATHS-PLAIN-LIST), rewritten
    before any heavy boot work so it is fresh however slowly the rest of the boot goes."""

    from agent_runtime.work import brain_paths_changed

    brain_paths_changed("serve.boot")


def _failed_build_block(exc: BaseException) -> dict[str, Any]:
    """The build block when the stamp itself failed. RS-6's keys are present and null: a reader that
    fell back to the commit comparison must tell "this hermes has no code tree" from "this hermes
    predates the key", and an absent key says the second."""

    reason = f"stamp_failed:{type(exc).__name__}"
    return {
        "commit": None, "dirty": None, "source": "unknown", "resolved_at": None, "reason": reason,
        "code_tree": None, "code_tree_rule": None, "code_tree_reason": reason,
        "uv_lock_sha256": None, "uv_lock_reason": reason,
    }


def _install_block(store_root: Path) -> dict[str, Any]:
    """WHICH install this is: minted iff absent, per root. Not a secret and never an authority (the
    auth block authorises; ``agent_runtime/install_roots/install_identity.py`` argues why the two differ)."""

    from agent_runtime.devices import install_frame_block
    from agent_runtime.install_roots import ensure_install_identity

    return install_frame_block(ensure_install_identity(store_root))


def read_greeting(shell: Any, *, mark: Callable[[str], None]) -> GreetingBlocks:
    """Resolve the store root and read the three blocks; nothing here can fail the boot.

    1. WHICH CODE (``build``): a durable service silently pins last week's code unless the greeting
       says which code it runs (the dispatch dead-flag-proxy incident ran green for a week).
    2. THE SECRET (``auth``): the frame carries the token's POSTURE only, never its value.
    3. WHICH INSTALL (``install``): the id and operator-set name a picker with two installs needs.
    """

    store_root = best_effort(_store_root)
    mark("store_root_ms")
    if store_root is not None:
        best_effort(_refresh_brain_paths)  # a bundle that does not ship it
    build = best_effort(lambda: shell.build_block(), fallback=_failed_build_block)
    auth: dict[str, Any] = {"token_file": "error:root_unresolved"}
    install: dict[str, Any] = {"install_id": None, "display_name": None, "state": "error:root_unresolved"}
    if store_root is not None:
        auth = best_effort(lambda: shell.auth_block(store_root),
                           fallback=lambda exc: {"token_file": f"error:{type(exc).__name__}"})
        install = best_effort(lambda: _install_block(store_root), fallback=lambda exc: {
            "install_id": None, "display_name": None, "state": f"error:{type(exc).__name__}"})
    return GreetingBlocks(store_root=store_root, build=build, auth=auth, install=install)
