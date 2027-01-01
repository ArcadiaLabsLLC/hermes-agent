"""Profile artwork assets: bounded reads and one compare-and-replace writer.

The existing assets/avatar.png is the authority. No character/persona record or
profile configuration is written. The content handle is the optimistic revision.
"""

from __future__ import annotations

import base64
import io
import os
import re
from enum import StrEnum
from pathlib import Path

from agent_runtime.vocabulary import ERR_INVALID_PARAMS, HarnessLockUnavailable, Refusal, read_once
from agent_runtime.store import _file_lock
from agent_runtime.chat_media import MEDIA_TYPES, handle_for_bytes
from agent_runtime.agent_readiness import profile_home_for_token
from hermes_constants import get_hermes_home

__layer__ = "stores"

AVATAR_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp")
AVATAR_MAX_BYTES = 8 * 1024 * 1024
# Base64 plus the RPC envelope stays below the transport's 1 MiB request cap.
AVATAR_UPLOAD_MAX_BYTES = 512 * 1024
AVATAR_MAX_EDGE = 1024


class AvatarRefusal(StrEnum):
    INVALID = "invalid_avatar"
    PROFILE = "invalid_profile"
    STALE = "stale_avatar"
    UNAVAILABLE = "unavailable"


class ProfileAvatarRefused(Refusal, ValueError):
    wire_codes = {"unavailable": ERR_INVALID_PARAMS}

    def __init__(self, reason: AvatarRefusal):
        self.reason = reason
        super().__init__(reason.value)


def _avatar_file(home: Path, max_bytes: int) -> tuple[Path, str, os.stat_result] | str:
    """The file the existing precedence order names, or why there is none to show."""
    if not (home / "assets").is_dir():
        return "not_found"
    for extension in AVATAR_EXTENSIONS:
        candidate = home / "assets" / f"avatar{extension}"
        if not candidate.is_file():
            continue
        real = candidate.resolve()
        if not real.is_relative_to(home.resolve()):
            return "unavailable"
        found = real.stat()
        return (real, extension, found) if 0 < found.st_size <= max_bytes else "unavailable"
    return "not_found"


def read_profile_avatar(home: Path, *, max_bytes: int = AVATAR_MAX_BYTES) -> tuple[bytes, str] | str:
    """Read the existing precedence order; unsafe/unreadable art never escapes."""
    try:
        found = _avatar_file(home, max_bytes)
        if isinstance(found, str):
            return found
        data = found[0].read_bytes()
        return (data, found[1]) if 0 < len(data) <= max_bytes else "unavailable"
    except OSError:
        return "unavailable"


def profile_avatar_version(profile: str | None) -> str | None:
    """What a list row says of the picture ``runtime.profiles.avatar`` answers for *profile*: a short text that
    changes with its file (by time, size and kind; the picture is not read), None when there is none to show."""
    return read_once(("picture", profile, str(get_hermes_home())), lambda: _avatar_version(profile)) if profile else None


def _avatar_version(profile: str) -> str | None:
    home = profile_home_for_token(profile)
    try:
        found = _avatar_file(Path(home), AVATAR_MAX_BYTES) if home is not None else "not_found"
    except OSError:
        return None
    # MUTATION: answer the size alone and test_a_list_row_says_when_its_picture_changed reads one version twice.
    return None if isinstance(found, str) else f"{found[2].st_mtime_ns:x}-{found[2].st_size:x}{found[1]}"


def profile_avatar_for_token(profile: str, *, max_bytes: int = AVATAR_MAX_BYTES) -> dict:
    """``runtime.profiles.avatar``'s answer for one profile token: the avatar's bytes inline, or why not.

    ``{ok: true, profile, handle, media_type, data_base64}`` or ``{ok: false, profile, reason}``, the reason
    ``invalid_profile`` (an unsafe token, never a path), ``not_found`` or ``unavailable``
    (:func:`read_profile_avatar`). The handle is the media lane's of exactly those bytes and the media type
    is read off the extension, so a remote reader never guesses a decoder.
    """
    home = profile_home_for_token(profile)
    if home is None:
        return {"ok": False, "profile": profile, "reason": AvatarRefusal.PROFILE.value}
    found = read_profile_avatar(Path(home), max_bytes=max_bytes)
    if isinstance(found, str):
        return {"ok": False, "profile": profile, "reason": found}
    data, extension = found
    return {
        "ok": True,
        "profile": profile,
        "handle": handle_for_bytes(data),
        "media_type": MEDIA_TYPES[extension],
        "data_base64": base64.b64encode(data).decode("ascii"),
    }


def portrait_png(encoded: object) -> bytes:
    from PIL import Image

    if not isinstance(encoded, str) or len(encoded) > (AVATAR_UPLOAD_MAX_BYTES + 2) // 3 * 4:
        raise ProfileAvatarRefused(AvatarRefusal.INVALID)
    try:
        data = base64.b64decode(encoded, validate=True)
        if not 0 < len(data) <= AVATAR_UPLOAD_MAX_BYTES:
            raise ProfileAvatarRefused(AvatarRefusal.INVALID)
        with Image.open(io.BytesIO(data)) as image:
            if (image.format != "PNG" or getattr(image, "n_frames", 1) != 1
                    or min(image.size) < 1 or max(image.size) > AVATAR_MAX_EDGE):
                raise ProfileAvatarRefused(AvatarRefusal.INVALID)
            image.verify()
        # verify checks structure/CRC; load proves that pixel decoding succeeds.
        with Image.open(io.BytesIO(data)) as image:
            image.load()
        return data
    except (ValueError, OSError, Image.DecompressionBombError) as exc:
        raise ProfileAvatarRefused(AvatarRefusal.INVALID) from exc


def replace_profile_avatar(params: dict) -> dict:
    """Commit a reviewed PNG to the named existing profile, or leave it intact."""
    profile, expected = params.get("profile"), params.get("expected_handle")
    if not isinstance(profile, str) or not profile:
        raise ProfileAvatarRefused(AvatarRefusal.PROFILE)
    if ("expected_handle" not in params or
            (expected is not None and (not isinstance(expected, str) or
             re.fullmatch(r"sha256:[0-9a-f]{64}", expected) is None))):
        raise ProfileAvatarRefused(AvatarRefusal.INVALID)
    home = profile_home_for_token(profile)
    if home is None or not Path(home).is_dir():
        raise ProfileAvatarRefused(AvatarRefusal.PROFILE)
    data = portrait_png(params.get("data_base64"))
    handle = handle_for_bytes(data)
    root = Path(home).resolve()
    assets = root / "assets"
    try:
        if not assets.resolve().is_relative_to(root):
            raise ProfileAvatarRefused(AvatarRefusal.UNAVAILABLE)
        assets.mkdir(exist_ok=True)
        lock = assets / ".avatar.lock"
        target = assets / "avatar.png"
        if any(path.is_symlink() for path in (assets, lock, target)):
            raise ProfileAvatarRefused(AvatarRefusal.UNAVAILABLE)
        with _file_lock(lock):
            current = read_profile_avatar(root)
            if isinstance(current, str) and current != "not_found":
                raise ProfileAvatarRefused(AvatarRefusal.UNAVAILABLE)
            current_handle = handle_for_bytes(current[0]) if isinstance(current, tuple) else None
            if current_handle != handle:
                if current_handle != expected:
                    raise ProfileAvatarRefused(AvatarRefusal.STALE)
                from utils import atomic_write_bytes

                atomic_write_bytes(target, data, fsync_dir=True)
    except (OSError, HarnessLockUnavailable) as exc:
        raise ProfileAvatarRefused(AvatarRefusal.UNAVAILABLE) from exc
    return {"ok": True, "profile": profile, "handle": handle,
            "media_type": "image/png", "data_base64": base64.b64encode(data).decode("ascii")}


def agent_portrait_asset_path(profile: str, handle: str) -> Path:
    home = profile_home_for_token(profile)
    if home is None or not Path(home).is_dir() or re.fullmatch(r"sha256:[0-9a-f]{64}", handle) is None:
        raise ProfileAvatarRefused(AvatarRefusal.UNAVAILABLE)
    root = Path(home).resolve()
    target = root / "assets" / "portraits" / f"{handle[7:]}.png"
    if not target.resolve().is_relative_to(root) or any(p.is_symlink() for p in (target, target.parent, target.parent.parent)):
        raise ProfileAvatarRefused(AvatarRefusal.UNAVAILABLE)
    return target

