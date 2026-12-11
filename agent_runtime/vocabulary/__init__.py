"""The shared words every fork feature speaks: its door (fork feature map, feature ``vocabulary``, L0).

- ``callers``: who is calling an RPC method: the tiers a verb declares, the caller kinds a transport proves, the
  device kinds and computer grant a credential row holds, and :class:`RpcCaller` with its routing key.

The rest of the feature's words (addresses, errors, serialization, the event log) still sit flat under
``agent_runtime/`` until the feature's own extraction moves them here behind this door.
"""

from agent_runtime.vocabulary.callers import (
    CALLER_COMPUTER,
    CALLER_DEVICE,
    CALLER_LOCAL_CONSOLE,
    CALLER_PEER,
    CALLER_STDIO_OWNER,
    CALLER_UNKNOWN,
    CLI_CONSOLE,
    COMPUTER_GRANTS,
    COMPUTER_GRANT_ACCOUNT,
    DEVICE_KINDS,
    DEVICE_KIND_CHANNEL,
    DEVICE_KIND_DEVICE,
    LOCAL_CONSOLE,
    ROUTE_MACHINE_KIND,
    ROUTE_MACHINE_NOT_PROVEN,
    ROUTE_MACHINE_OUTSIDE_SPEC,
    ROUTE_MACHINE_UNPROVEN,
    ROUTE_NAMESPACE_KIND,
    ROUTE_NAMESPACE_UNPROVEN,
    ROUTE_OWNER_STDIO,
    RpcCaller,
    STDIO_OWNER,
    TIERS,
    TIER_CONSOLE,
    TIER_READ,
    TRANSPORT_GATEWAY,
    UNKNOWN_CALLER,
)

__layer__ = "models"

__all__ = [
    "CALLER_COMPUTER",
    "CALLER_DEVICE",
    "CALLER_LOCAL_CONSOLE",
    "CALLER_PEER",
    "CALLER_STDIO_OWNER",
    "CALLER_UNKNOWN",
    "CLI_CONSOLE",
    "COMPUTER_GRANTS",
    "COMPUTER_GRANT_ACCOUNT",
    "DEVICE_KINDS",
    "DEVICE_KIND_CHANNEL",
    "DEVICE_KIND_DEVICE",
    "LOCAL_CONSOLE",
    "ROUTE_MACHINE_KIND",
    "ROUTE_MACHINE_NOT_PROVEN",
    "ROUTE_MACHINE_OUTSIDE_SPEC",
    "ROUTE_MACHINE_UNPROVEN",
    "ROUTE_NAMESPACE_KIND",
    "ROUTE_NAMESPACE_UNPROVEN",
    "ROUTE_OWNER_STDIO",
    "STDIO_OWNER",
    "TIERS",
    "TIER_CONSOLE",
    "TIER_READ",
    "TRANSPORT_GATEWAY",
    "UNKNOWN_CALLER",
    "RpcCaller",
]
