"""The same install and listener facts for the gateway identity RPC and CLI, and the greetings' ``install`` block."""

from agent_runtime.install_roots import roots
from .gateway_capabilities import GATEWAY_CAPABILITIES
from .gateway_endpoints import dial_host, endpoints_for_listener, listener_endpoint

__layer__ = "lanes"
__all__ = ["gateway_install_row", "gateway_identity_error", "install_frame_block"]


def gateway_install_row(identity, *, endpoint: dict | None = None) -> dict:
    """Capture discovery once so the advertised host, port and pin travel together."""
    if endpoint is None:
        endpoint = listener_endpoint(roots.store_root())
    endpoints = endpoints_for_listener(endpoint)
    dial = dial_host(endpoints)
    return {
        "install_id": identity.install_id,
        "display_name": identity.display_name,
        "state": identity.state,
        "created_at": identity.created_at,
        "path": identity.path,
        "listener": endpoint,
        "endpoints": endpoints,
        "endpoints_source": endpoint["source"],
        "dial_host": {"host": dial[0], "port": dial[1]} if dial else None,
        "capabilities": list(GATEWAY_CAPABILITIES),
        **{k: endpoint[k] for k in ("cert_fingerprint", "boot_id", "revision") if k in endpoint},
    }


def install_frame_block(identity) -> dict:
    """The ``install`` block on ``ready`` / ``hello_ok`` / ``version``, from the install identity record.

    Two deliberate deviations from the primary plan's ``{install_id, display_name, build}``:

    * **no ``build``**: the greeting frames already carry a top-level ``build`` block, and a second copy nested
      here is a second authority that can disagree with the first;
    * **plus ``state``**: so a client can tell "this runtime has no gateway identity because it could not write
      one" from "because it predates the lane", which absence alone cannot say.

    ``created_at`` stays out of the frame: it is provenance for an operator reading the file, and no client
    behaviour keys off it.
    """

    from .hello_address import install_address

    return {
        "install_id": identity.install_id,
        "display_name": identity.display_name,
        "state": identity.state,
        # The address this install answers from, machine first (``hello_address``): every
        # hermes dialer checks both against what its caller handed it before it sends a request.
        **install_address(),
    }


_GATEWAY_IDENTITY_ERROR_CODES = {
    "absent": "not_found",
    "malformed_record": "store_corrupt",
    "record_without_id": "store_corrupt",
    "empty_display_name": "invalid_payload",
}


def gateway_identity_error(identity) -> tuple[str, str]:
    reason = identity.state.split(":", 1)[1] if ":" in identity.state else identity.state
    code = _GATEWAY_IDENTITY_ERROR_CODES.get(reason, "runtime_unavailable")
    if reason == "absent":
        message = (
            f"{identity.path} does not exist: this runtime root has no gateway "
            "install identity yet. One is minted by the first `harness serve` "
            "against this root, or by `harness gateway rename <name>`."
        )
    else:
        # The typed reason travels verbatim. It is the same vocabulary the
        # `install` block puts on `ready`/`hello_ok`/`version`, so an operator
        # comparing a frame against a verb reads one word, not two spellings.
        message = f"{identity.path}: install identity is {identity.state}"
    return code, message
