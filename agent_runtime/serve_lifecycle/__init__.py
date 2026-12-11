"""Local serve lifetime. Recovery coordinates discovery and operator restart."""

from .registration import registration_lock, remove_observed_registration

__layer__ = "lanes"
__all__ = ["recover_serve", "registration_lock", "remove_observed_registration"]


def __getattr__(name: str):
    if name == "recover_serve":
        from .recovery import recover_serve

        return recover_serve
    raise AttributeError(name)
