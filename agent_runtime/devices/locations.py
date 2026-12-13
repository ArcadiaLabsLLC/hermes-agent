"""Where this install's gateway record lives under a given store root: ``<root>/gateway/install.json``, the
directory that also holds the devices and peers files.
"""

from __future__ import annotations

from pathlib import Path

__layer__ = "models"

__all__ = [
    "gateway_dir",
    "GATEWAY_DIRNAME",
    "INSTALL_RECORD_FILENAME",
    "install_record_path",
]


#: Lives beside the other per-root runtime state, under ``<store_root>``. The
#: DIRECTORY (not just the file) is the unit: Stage 1 adds ``devices.json`` and
#: Stage 6 ``peers.json`` beside this record.
GATEWAY_DIRNAME = "gateway"


INSTALL_RECORD_FILENAME = "install.json"


def gateway_dir(store_root: Path | str) -> Path:
    return Path(store_root) / GATEWAY_DIRNAME


def install_record_path(store_root: Path | str) -> Path:
    return gateway_dir(store_root) / INSTALL_RECORD_FILENAME
