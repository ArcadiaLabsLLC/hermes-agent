"""Verify the installation before opening an explicitly selected instance."""
from agent_runtime.install_roots import roots
from agent_runtime.install_roots import read_install_identity

__layer__ = "stores"


class InstanceSelectionError(ValueError):
    pass


def verify_instance_install(params):
    if "install_id" not in params:
        return
    expected = params["install_id"]
    if not isinstance(expected, str) or not expected.strip():
        raise InstanceSelectionError("installation_required")
    if read_install_identity(roots.store_root()).install_id != expected:
        raise InstanceSelectionError("installation_changed")

