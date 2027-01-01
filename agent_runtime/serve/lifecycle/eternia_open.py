"""Whether Eternia is open: the one answer for whoever acts only while it is (an agent's bot, a run outside Eternia)."""

from __future__ import annotations

__layer__ = "lanes"
__all__ = ["eternia_is_open"]


def eternia_is_open() -> bool:
    """Whether a Hermes that serves Eternia runs on this store and its Eternia is not gone."""
    from agent_runtime.install_roots import store_root
    from agent_runtime.launcher_supervision import eternia_is_gone
    from agent_runtime.serve.registry import serve_listing

    return not eternia_is_gone() and serve_listing.another_serve_is_live(store_root())
