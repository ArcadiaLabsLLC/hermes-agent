"""Real TLS device -> owning serve -> the local llama adapter; no transport mocks."""
import time

from agent_runtime.providers.local_llama import binding as service
from tests.agent_runtime.test_serve_gateway_lane import (
    gateway_on, device_client, pair_device, running_serve, _rpc,
)


def test_console_device_can_configure_only_the_served_host(gateway_on):
    credential = pair_device()
    with running_serve() as handle:
        with device_client(handle, credential) as (connection, hello):
            assert "runtime.local_llama.config.set" in hello["rpc"]["methods"]
            assert "runtime.local_llama.installation.apply" in hello["rpc"]["methods"]
            setup = _rpc(connection, "runtime.local_llama.setup.status")["result"]
            assert setup["inventory"] == [] and setup["active_operation"] is None
            state = _rpc(connection, "runtime.local_llama.status")["result"]
            settings = _rpc(connection, "runtime.local_llama.config.get")["result"]
            assert state["install_id"] == settings["install_id"]
            assert setup["install_id"] == state["install_id"]
            config = settings["config"]
            config["port"] = 8189
            _rpc(connection, "runtime.local_llama.config.set", {"config": config})
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                result = _rpc(connection, "runtime.local_llama.status")["result"]
                if result["operation"]["state"] == "succeeded":
                    break
                time.sleep(.01)
            assert result["operation"]["state"] == "succeeded"
            assert _rpc(connection, "runtime.local_llama.config.get")["result"]["config"]["port"] == 8189
    assert not service._bindings
