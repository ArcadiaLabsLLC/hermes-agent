"""Where the devices feature's stores live under a given store root: ``<root>/gateway/``, the directory that holds
the devices and peers files beside the install record (``agent_runtime.install_roots.install_record``, which owns
the folder's name).
"""

from __future__ import annotations

from pathlib import Path

from agent_runtime.install_roots import GATEWAY_DIRNAME

__layer__ = "models"

__all__ = ["gateway_dir"]


def gateway_dir(store_root: Path | str) -> Path:
    return Path(store_root) / GATEWAY_DIRNAME
