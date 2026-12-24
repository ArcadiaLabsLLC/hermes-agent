"""``runtime.pets.thumb`` — a pet's idle-frame portrait, bytes inline, for a remote reader.

Without it a launcher reading a REMOTE install showed initials for every remote companion
(launcher plan ``REMOTE_COMPANION_PORTRAIT_TRANSPORT_2026-10-31.md`` §D1, H1).

The bytes ride the reply rather than a ``runtime.media.get`` handle because the media
scope is DERIVED from chat logs and admits no registration
(``agent_runtime/device_media/media_handles/``); a thumbnail is a few KB. The handle is
``media_handles.grammar.handle_for_bytes`` of exactly those bytes, so the launcher files them in
its content-addressed media cache under the same contract as the media lane.

The answer is ``characters.read_pet_thumbnail``'s; upstream's ``thumbnail_png`` stays the one producer and
keeps the URL rule: the installed sheet first, else ``url`` only when it is petdex-hosted. Result::

    {ok: true, slug, handle: "sha256:<hex>", media_type: "image/png", data_base64}
    {ok: false, slug, reason: "not_installed" | "unavailable"}

``not_installed``: no pet of that slug is installed here (and a ``url`` fallback, if one
was sent, gave nothing). ``unavailable``: the pet is installed and its sheet would not crop.
The tier is ``read``: a view of the install's pet library, no write beyond the crop cache.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_READ
from agent_runtime.serve_methods import read_text
from agent_runtime.serve_methods import ParamRefused
from agent_runtime.serve_methods import ok
from agent_runtime.serve_methods import RpcRefusal
from agent_runtime.serve_methods import method

__layer__ = "lanes"

__all__ = [
    "_runtime_pets_thumb",
]


def _param_refused(key: str, sentence: str) -> ParamRefused:
    """The :data:`agent_runtime.serve_methods.serve_rpc.param_readers.Refuse` this lane hands ``read_text``."""

    return ParamRefused(f"invalid params: {sentence}", RpcRefusal.PARAM_TYPE_INVALID)


@method("runtime.pets.thumb", tier=TIER_READ)
def _runtime_pets_thumb(rid: Any, params: dict, context=None) -> dict:
    """Params: ``slug`` (required); ``url`` (optional, a petdex-hosted spritesheet URL)."""

    from agent_runtime.characters import read_pet_thumbnail as pet_thumbnail

    params = params if isinstance(params, dict) else {}
    slug = read_text(params, "slug", refuse=_param_refused, required=True)
    url = read_text(params, "url", refuse=_param_refused) or ""
    return ok(rid, pet_thumbnail(slug, source_url=url))
