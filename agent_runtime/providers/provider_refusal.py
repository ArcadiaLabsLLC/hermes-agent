"""The providers feature's one refusal: a closed ``reason``, upstream's operator text and its data. Every provider
verb and read raises it; the RPC methods turn it into the wire's refusal."""

from __future__ import annotations

from typing import Any

__layer__ = "models"
__all__ = ["ProviderRefused"]


class ProviderRefused(Exception):
    """A refusal with a closed ``reason``; ``message`` is upstream's operator text."""

    def __init__(self, reason: str, message: str = "", **data: Any) -> None:
        super().__init__(reason)
        self.reason = reason
        self.message = message
        self.data = data
