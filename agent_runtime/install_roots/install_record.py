"""Where this install's identity record lives under a store root: ``<root>/gateway/install.json``.

The folder is the unit: the devices feature keeps ``devices.json`` and ``peers.json`` beside the record
(``agent_runtime.devices.locations``), so the folder's name is kept here, below both.
"""

from __future__ import annotations

from pathlib import Path

__layer__ = "models"

__all__ = [
    "GATEWAY_DIRNAME",
    "INSTALL_RECORD_FILENAME",
    "install_record_path",
]


GATEWAY_DIRNAME = "gateway"

INSTALL_RECORD_FILENAME = "install.json"


def install_record_path(store_root: Path | str) -> Path:
    return Path(store_root) / GATEWAY_DIRNAME / INSTALL_RECORD_FILENAME
