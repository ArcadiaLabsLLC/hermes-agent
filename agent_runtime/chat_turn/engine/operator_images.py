"""A person's stored pictures: the store root's ``operator_images/<sha256>.<ext>``, the limits the serve manifest publishes
as ``limits.images``, and which path names one. The chats from before the session owner show them by ``MEDIA:`` lines.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable

__layer__ = "policy"

MAX_IMAGES = 4
#: 5 MiB decoded: ``media_handles.grammar.MAX_FETCH_BYTES`` (``api_server._MEDIA_DATA_URL_MAX_BYTES``) —
#: the same question about the same bytes, so the same number.
MAX_IMAGE_BYTES = 5 * 1024 * 1024
#: media type -> (magic prefix, stored extension). PNG and JPEG only (row ruling).
ACCEPTED_TYPES: dict[str, tuple[bytes, str]] = {
    "image/png": (b"\x89PNG\r\n\x1a\n", ".png"),
    "image/jpeg": (b"\xff\xd8\xff", ".jpg"),
}
IMAGES_DIRNAME = "operator_images"
_REF_RE = re.compile(r"^sha256:([0-9a-f]{64})(\.png|\.jpg)$")

REASON_IMAGE_INVALID = "image_invalid"
REASON_VISION_UNSUPPORTED = "vision_unsupported"


class OperatorImagesInvalid(ValueError):
    """A refusable image part. ``reason`` is what a client branches on."""

    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason
        self.message = message


def images_limits() -> dict:
    """The ``limits.images`` the serve manifest publishes: the most pictures one send carries, and how large."""
    return {"max_count": MAX_IMAGES, "max_image_bytes": MAX_IMAGE_BYTES, "media_types": list(ACCEPTED_TYPES)}


def images_dir(store_root: Path | None = None) -> Path:
    if store_root is None:
        from agent_runtime.install_roots import roots

        store_root = roots.store_root()
    return Path(store_root) / IMAGES_DIRNAME


def resolve_refs(refs: Iterable[str] | None, *, store_root: Path | None = None) -> list[Path]:
    """``--image`` references -> stored files. A malformed or dangling reference is ``image_invalid``."""
    resolved: list[Path] = []
    for ref in refs or ():
        match = _REF_RE.match(str(ref or ""))
        if match is None:
            raise OperatorImagesInvalid(REASON_IMAGE_INVALID, f"image reference {str(ref)[:80]!r} is malformed")
        path = images_dir(store_root) / f"{match.group(1)}{match.group(2)}"
        if not path.is_file():
            raise OperatorImagesInvalid(REASON_IMAGE_INVALID, f"image {match.group(1)[:12]} is not stored on this install")
        resolved.append(path)
    if len(resolved) > MAX_IMAGES:
        raise OperatorImagesInvalid(REASON_IMAGE_INVALID, f"at most {MAX_IMAGES} images per send")
    return resolved


def is_stored_operator_image_path(reference: str) -> bool:
    """Whether a native hint names a content-addressed operator upload."""
    path = Path(reference)
    return (
        path.is_absolute()
        and path.parent.name == IMAGES_DIRNAME
        and _REF_RE.fullmatch(f"sha256:{path.name}") is not None
    )

