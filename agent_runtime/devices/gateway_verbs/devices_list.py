"""``harness gateway devices list`` / ``runtime.gateway.devices.list``: every paired device, revoked included."""

from __future__ import annotations

from typing import Any

__layer__ = "lanes"


def gateway_devices_list() -> dict[str, Any]:
    """Every paired device and channel credential, revoked included, as the verb's list envelope.

    Revoked rows are SHOWN. A list that hid them would make "never paired" and
    "thrown out" the same answer, and the second is the one an operator auditing
    a lost phone needs. No credential field exists on a row.
    """

    from agent_runtime.install_roots import attach_root_observability, paths
    from agent_runtime.vocabulary import list_envelope

    from ..serve_gateway_auth import list_devices

    rows = [record.payload() for record in list_devices(paths.store_root())]
    return attach_root_observability(list_envelope("gateway_device", rows))
