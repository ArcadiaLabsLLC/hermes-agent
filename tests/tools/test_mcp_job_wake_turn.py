"""A QA build is a background task: the client declares it can be woken (owner ruling 2026-10-03).

The declaration — a REAL ``mcp.ClientSession`` over the SDK's in-memory streams, negotiated by
``MCPServerTask._negotiate_session`` against a scripted server that records the ``initialize``
params and ignores the capability (so "a server that does not know the key still handshakes" is
checked by the same run).
"""

from __future__ import annotations

import asyncio

import anyio
import pytest

pytest.importorskip("mcp")

from unittest.mock import MagicMock

from mcp import ClientSession, types
from mcp.shared.memory import create_client_server_memory_streams
from mcp.shared.message import SessionMessage

from agent_runtime.chat_tools import mcp_job_wake
from tools.mcp.connection import MCPServerTask

WAKE_CAP = {"eternia.job_wake": {"version": 1}}


# ---------------------------------------------------------------- the declaration


async def _record_initialize(read, write, seen: list) -> None:
    async for item in read:
        if isinstance(item, Exception):
            continue
        message = item.message.model_dump(by_alias=True, exclude_none=True)
        method, request_id = message.get("method"), message.get("id")
        if method == "initialize":
            seen.append(message["params"])
            await write.send(SessionMessage(types.JSONRPCResponse(jsonrpc="2.0", id=request_id, result={
                "protocolVersion": message["params"]["protocolVersion"],
                "capabilities": {"tools": {}}, "serverInfo": {"name": "ignores-experimental", "version": "0"}})))
        elif request_id is not None and method:
            await write.send(SessionMessage(types.JSONRPCResponse(jsonrpc="2.0", id=request_id, result={})))


def _negotiated_initialize_params() -> tuple[dict, object]:
    """Negotiate through the REAL client path; return the initialize params the server saw."""
    seen: list[dict] = []

    async def _go():
        task = MCPServerTask("launcher_qa")
        async with create_client_server_memory_streams() as (client, srv):
            async with anyio.create_task_group() as group:
                group.start_soon(lambda: _record_initialize(srv[0], srv[1], seen))
                async with ClientSession(client[0], client[1]) as session:
                    result = await task._negotiate_session(session, 5.0)
                group.cancel_scope.cancel()
        return result

    result = asyncio.run(_go())
    return seen[0], result


def test_initialize_declares_job_wake_when_the_wake_route_is_installed():
    params, result = _negotiated_initialize_params()
    assert params["capabilities"].get("experimental") == WAKE_CAP
    # The scripted server knows nothing of the key, and the handshake still completes.
    assert result.server_info.name == "ignores-experimental"


def test_positive_control_no_wake_route_no_declaration(monkeypatch):
    monkeypatch.setattr(mcp_job_wake, "advertise_job_wake", lambda _session: False)
    params, _result = _negotiated_initialize_params()
    assert "experimental" not in params["capabilities"]


def test_a_session_without_the_sdk_builder_is_left_alone():
    assert mcp_job_wake.advertise_job_wake(MagicMock(spec=[])) is False
