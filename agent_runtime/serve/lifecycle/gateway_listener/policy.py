"""Address cutover and transport failure vocabulary."""

import errno
from ipaddress import ip_address

__layer__ = "policy"
__all__ = ["may_keep", "bind_reason"]


def may_keep(current: str, requested: str | bool) -> bool:
    """A wildcard never survives narrowing. A different specific interface is disjoint."""
    if not requested:
        return False
    old, new = ip_address(current), ip_address(requested)
    return old == new or (new.is_unspecified and old.version == new.version)


def bind_reason(exc: Exception) -> str:
    if getattr(exc, "errno", None) in (errno.EADDRINUSE, 10048):
        return "address_in_use"
    if getattr(exc, "errno", None) in (errno.EADDRNOTAVAIL, 10049):
        return "address_unavailable"
    return "socket_unavailable"
