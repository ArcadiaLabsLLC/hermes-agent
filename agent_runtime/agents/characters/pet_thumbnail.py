"""A pet's idle-frame portrait for a remote reader: the bytes inline, or why there are none.

Upstream's pet store (``agent.pet.store``) stays the one producer and keeps its URL rule: the installed sheet
first, else ``url`` only when it is petdex-hosted. ``not_installed``: no pet of that slug is installed here
(and a ``url`` fallback gave nothing); ``unavailable``: the pet is installed and its sheet would not crop.
"""

from __future__ import annotations

import base64

from agent.pet import store

from agent_runtime.chat_media import handle_for_bytes

__layer__ = "stores"
__all__ = ["PET_THUMB_MEDIA_TYPE", "pet_thumbnail"]

PET_THUMB_MEDIA_TYPE = "image/png"


def pet_thumbnail(slug: str, *, source_url: str = "") -> dict:
    """``{ok: true, slug, handle, media_type, data_base64}`` or ``{ok: false, slug, reason}``."""
    data = store.thumbnail_png(slug, source_url=source_url)
    if not data:
        installed = store.load_pet(slug) is not None
        return {"ok": False, "slug": slug, "reason": "unavailable" if installed else "not_installed"}
    return {
        "ok": True,
        "slug": slug,
        "handle": handle_for_bytes(data),
        "media_type": PET_THUMB_MEDIA_TYPE,
        "data_base64": base64.b64encode(data).decode("ascii"),
    }
