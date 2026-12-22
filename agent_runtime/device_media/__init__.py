"""Fetches chat media from a paired device: which files a chat may hand out, their bytes from the owning install, and a cache.

The door of the fork feature ``device-media``: the serve's RPC methods and every other fork feature import only the
names in ``__all__``; the modules here import one another, never this door. Pairing and which install a ref names are
``devices``', below; the handle grammar and the mint are ``chat-media``'s. Its modules:

- ``media_handles/``: chat media scopes: deriving one, resolving a handle against it, remote rows and the context-file
  save, over ``chat_media``'s handle grammar and mint.
- ``media_proxy``: fetching one artifact's bytes from a paired install, verified.
- ``media_cache``: the proxy cache for cross-install media.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "models"

# name -> module owning it: the single source of truth for __all__ and __getattr__.
_LAZY_EXPORTS: dict[str, str] = {
    "build_media_scope": "agent_runtime.device_media.media_handles.scope",
    "ContextFileRefusal": "agent_runtime.device_media.media_handles.save",
    "ContextFileSaved": "agent_runtime.device_media.media_handles.save",
    "fetch_remote_artifact": "agent_runtime.device_media.media_proxy",
    "MAX_REMOTE_COMPLETIONS": "agent_runtime.device_media.media_handles.remote",
    "read_artifact_bytes": "agent_runtime.device_media.media_handles.scope",
    "read_peer_media": "agent_runtime.device_media.media_handles.scope",
    "resolve_handle": "agent_runtime.device_media.media_handles.scope",
    "resolve_media_handle": "agent_runtime.device_media.media_handles.scope",
    "save_context_file": "agent_runtime.device_media.media_handles.save",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
