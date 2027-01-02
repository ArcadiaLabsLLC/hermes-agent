"""An agent's faces: pictures named by feeling in its profile, ``assets/faces/<feeling>.png``, beside its own picture.

A face is a file whose name is one word and whose kind and size the profile's own picture may have too. Anything else in
the folder, and a link that leads out of it, is no face.
"""

from __future__ import annotations

import base64
import os
import re
from pathlib import Path

from agent_runtime.chat_media import MEDIA_TYPES, handle_for_bytes

__layer__ = "stores"
__all__ = ["face_names", "profile_faces", "read_face"]

#: As the profile's own picture (``agents/profiles/profile_avatar.py``).
_KINDS, _MAX_BYTES = (".png", ".jpg", ".jpeg", ".webp"), 8 * 1024 * 1024
#: The reply's tag takes these names and no others (``chats/sessions/reply_face.py``).
_NAME = re.compile(r"[a-z0-9_-]{1,32}")


def _faces(home: Path) -> dict[str, tuple[Path, str, os.stat_result]]:
    """``{name: (file, kind, stat)}``, by name; of two files of one name, the first kind."""
    folder, found = home / "assets" / "faces", {}
    try:
        root, files = folder.resolve(), list(folder.iterdir())
        if not root.is_relative_to(home.resolve()):
            return {}
    except OSError:
        return {}
    for path in sorted(files, key=lambda each: (each.stem.lower(), _KINDS.index(k) if (k := each.suffix.lower()) in _KINDS else 9)):
        name, kind = path.stem.lower(), path.suffix.lower()
        if name in found or kind not in _KINDS or _NAME.fullmatch(name) is None:
            continue
        try:
            real = path.resolve()
            # MUTATION: leave the folder out and test_a_face_is_a_picture_of_that_folder_and_nothing_else reads the key.
            if real.is_relative_to(root) and real.is_file() and 0 < (stat := real.stat()).st_size <= _MAX_BYTES:
                found[name] = (real, kind, stat)
        except OSError:
            continue
    return found


def face_names(home: Path) -> tuple[str, ...]:
    """The feelings the agent of this profile has a picture of; empty for an agent without faces."""
    return tuple(_faces(home))


def profile_faces(home: Path) -> list[dict[str, str]]:
    """``[{name, version}]``; the version changes with the file, which is not read."""
    return [{"name": name, "version": f"{stat.st_mtime_ns:x}-{stat.st_size:x}{kind}"}
            for name, (_path, kind, stat) in _faces(home).items()]


def read_face(home: Path, name: str) -> dict[str, str] | None:
    """``{handle, media_type, data_base64}`` of one face; None for a name that is not in the list."""
    if (face := _faces(home).get(name)) is None:
        return None
    try:
        data = face[0].read_bytes()
    except OSError:
        return None
    if not 0 < len(data) <= _MAX_BYTES:
        return None
    return {"handle": handle_for_bytes(data), "media_type": MEDIA_TYPES[face[1]],
            "data_base64": base64.b64encode(data).decode("ascii")}
