"""Serialize register publication and generation-checked removal."""

from agent_runtime.vocabulary.file_locks import hold_file_lock

__layer__ = "stores"
__all__ = ["registration_lock", "remove_observed_registration"]


def registration_lock(directory):
    return hold_file_lock(directory / ".registry.lock", timeout_seconds=2.0)


def remove_observed_registration(path, observed, *, read_row, is_dead):
    """A process that won a replacement registration owns its own record."""
    with registration_lock(path.parent):
        current = read_row(path)
        if current is None:
            return False
        keys = ("pid", "boot_id", "started_at_ticks")
        if any(current.get(key) != observed.get(key) for key in keys) or not is_dead(current):
            return False
        path.unlink()
        return True
