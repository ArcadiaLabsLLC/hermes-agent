"""Live gateway control for the desktop socket owner."""
from .reconciler import GatewayListener

__layer__ = "lanes"
__all__ = ["GatewayListener"]
