"""Local serve lifetime. Recovery coordinates discovery and operator restart."""

from .recovery import recover_serve

__layer__ = "lanes"
__all__ = ["recover_serve"]
