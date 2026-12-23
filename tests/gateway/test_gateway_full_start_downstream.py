"""One real gateway starts the whole way: no answer of its start-up comes from the shortcut the other test gateways take
(``tests/_downstream/child_startup.py``), so the start a user gets stays checked."""

from __future__ import annotations

import pytest

from tests._downstream import child_startup
from tests.e2e.core.chaos._gateway_harness import GatewayProc


@pytest.mark.timeout(60)  # a real start: 10 s on a calm machine
@pytest.mark.platforms("linux")  # the harness reaps by POSIX signals
def test_a_gateway_starts_without_the_shortcut(tmp_path):
    # MUTATION: leave ``extra_env`` out and the child has the shortcut's folder named.
    gateway = GatewayProc(root=tmp_path, base_url="http://127.0.0.1:9/v1", tag="full-start",
                          extra_env={child_startup.ENV: ""})
    try:
        gateway.start()  # until its (stand-in) messaging platform is connected
        with open(f"/proc/{gateway.proc.pid}/environ", encoding="utf-8") as handle:
            assert f"{child_startup.ENV}=" in handle.read().split("\0")
    finally:
        gateway.proc.kill()  # only the start is asked about
        gateway.stop()
