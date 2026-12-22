"""The fork's one client of upstream's session authority, for a sender that is not a person at a window: a Work row,
a schedule, a Lens episode.

- ``AuthorityClient(gateway, loop)`` in the process that runs the gateway (the gateway itself, the phone's app):
  each call is one in-process ``AuthorityConnection``, no socket.
- ``AuthorityClient()`` anywhere else (serve on desktop): upstream's own Python client, which starts the root's
  sessions-only owner when none runs, takes a ticket from it and dials it.

A submit names the ``subject`` its turn acts for, and that decides how far the turn's app tools reach
(``authority_policy._turn_origin``): the machine's owner (``gateway.owner_identity.host_owner_subject``) gets the
owner's reach, any other subject (``auth:v1:[provider, issuer, user]``) the narrower one of a paired device. There
is no default: another install's agent must never pass as the owner. Retries of one turn keep its subject.

Both raise upstream's own errors (``hermes_cli.gateway_client``): ``GatewayRPCError``
is the owner's refusal, ``GatewayUnavailableError`` means nothing was sent, and any other ``GatewayClientError``
means the outcome is unknown. A submit is safe to repeat: one ``submission_id`` is one admission however often it is
sent, through a killed owner too, and another text under the same id is refused (``admission_conflict``). A turn
whose owner was killed reads ``unknown``; nothing here sends it again.
"""

from __future__ import annotations

import asyncio
import contextvars
import itertools
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

__layer__ = "stores"
__all__ = ["AuthorityClient"]

#: In-process calls answer promptly (admissions and reads); the bound upstream's own client puts on them.
_CALL_TIMEOUT_SECONDS = 30


class AuthorityClient:
    """Synchronous; call it from a worker thread, never from the gateway's own event loop."""

    def __init__(self, gateway: Any = None, loop: asyncio.AbstractEventLoop | None = None) -> None:
        if (gateway is None) != (loop is None):
            raise ValueError("an in-process client needs both the gateway and its event loop")
        self._gateway, self._loop = gateway, loop

    def submit(self, profile_home: Path, session_id: str, text: str, *, subject: str, submission_id: str,
               turn_author: dict[str, Any]) -> dict[str, Any]:
        """Queue ``text`` as one turn of the chat ``session_id`` of the profile at ``profile_home``; its receipt
        (``admission_id``, ``status``, ``outcome``, ``execution_generation``). A busy chat queues it in upstream's
        order; a distinct ``turn_author`` keeps it out of every other sender's turn."""

        async def verb(rpc):
            await rpc("session.resume", session_id=session_id, omit_messages=True)  # a submit needs a subscription
            return await rpc("prompt.submit", session_id=session_id, text=text, submission_id=submission_id,
                             turn_author=turn_author)

        return self._run(profile_home, verb, subject)

    def receipt(self, profile_home: Path, session_id: str, admission_id: str, *,
                include_result: bool = False) -> dict[str, Any]:
        """The admission as it stands; ``include_result`` adds a finished turn's ``result`` and ``usage``."""

        return self._run(profile_home, lambda rpc: rpc(
            "prompt.receipt", session_id=session_id, admission_id=admission_id,
            **({"include_result": True} if include_result else {})))

    def resolve_unknown(self, profile_home: Path, session_id: str, admission_id: str,
                        execution_generation: int) -> dict[str, Any]:
        """Settle an ``unknown`` turn as interrupted, so the chat's queue goes on; it is never run again."""

        return self._run(profile_home, lambda rpc: rpc(
            "prompt.resolve_unknown", session_id=session_id, admission_id=admission_id,
            execution_generation=execution_generation))

    def prompts(self, profile_home: Path, session_id: str) -> list[dict[str, Any]]:
        """The approvals and questions the chat waits on now, as its viewers are shown them."""

        return self._run(profile_home, lambda rpc: rpc(
            "session.resume", session_id=session_id, omit_messages=True))["prompts"]

    def answer_approval(self, profile_home: Path, session_id: str, prompt_id: str, choice: str) -> bool:
        """Answer the approval ``prompt_id`` and no other, as the machine's owner; False when it no longer waits."""

        async def verb(rpc):
            chat = await rpc("session.resume", session_id=session_id, omit_messages=True)
            for prompt in chat["prompts"]:
                # MUTATION: drop the id and a late answer settles whatever the agent asked next.
                if (prompt["kind"], prompt["prompt_id"]) == ("approval", prompt_id):
                    return await rpc("approval.respond", session_id=session_id, prompt_id=prompt["prompt_id"],
                                     choice=choice, execution_generation=prompt["execution_generation"])
            return {}

        return self._run(profile_home, verb, approves=True).get("status") == "resolved"

    def _run(self, profile_home: Path, verb, subject: str | None = None, *,
             approves: bool = False) -> dict[str, Any]:
        from gateway.owner_identity import host_owner_subject
        from gateway.session_identity import parse_authenticated_subject

        owner = host_owner_subject()
        subject = owner if subject is None else subject  # a receipt or a settle starts no turn: the owner's own call
        if subject != owner and parse_authenticated_subject(subject) is None:
            raise ValueError("a turn acts for this machine's owner or an auth:v1:[provider, issuer, user] subject")

        async def call():
            async with (_dialed(Path(profile_home), None if subject == owner else subject) if self._gateway is None
                        else _in_process(self._gateway, Path(profile_home), subject, approves)) as rpc:
                return await verb(rpc)

        if self._loop is None:
            # Its own context: the profile override below ends with the call.
            return contextvars.copy_context().run(asyncio.run, call())
        return asyncio.run_coroutine_threadsafe(asyncio.wait_for(call(), _CALL_TIMEOUT_SECONDS), self._loop).result()


@asynccontextmanager
async def _dialed(profile_home: Path, subject: str | None):
    """``subject`` None: the machine's owner, whom the owner's control socket names by itself."""
    from hermes_cli.gateway_client import GatewayUnavailableError, connect_gateway
    from hermes_cli.gateway_runtime import attachable, ensure_gateway_runtime
    from hermes_constants import set_hermes_home_override

    set_hermes_home_override(profile_home)  # whose chats: the ticket is minted for this profile alone
    found = await asyncio.to_thread(ensure_gateway_runtime, profile_home, idle_exit=True, sessions_only=True)
    if not attachable(found):
        raise GatewayUnavailableError(f"gateway {found.state}: {found.reason_code or 'not_ready'}", found.state,
                                      found.reason_code)
    async with connect_gateway(found.endpoint, subject=subject) as client:
        yield client.rpc


@asynccontextmanager
async def _in_process(gateway: Any, profile_home: Path, subject: str, approves: bool = False):
    """``approves``: only the call that carries a person's answer may settle an approval; a sender never does."""
    from gateway.session_controls import AuthorityConnection
    from hermes_cli.gateway_client import rpc_error
    from hermes_constants import profile_name_for_home

    primary, calls = gateway.session_authority, itertools.count(1)
    # A native client's host ticket, less what a sender never does (``create`` also opens an old chat); upstream routes ``profile`` to its authority.
    connection = AuthorityConnection(primary, _Unwatched(), {
        "user_id": subject, "provider": "local", "profile_id": primary.profile_id,
        "instance_id": primary.instance_id, "native_bootstrap": True, "profile_scope": "host",
        "capabilities": ["session:create", "session:read", "session:submit", "session:control",
                         *(("session:approve",) if approves else ())]}, operator=True)
    profile = profile_name_for_home(profile_home)

    async def rpc(method: str, **params: Any) -> dict[str, Any]:
        reply = await connection.dispatch({"jsonrpc": "2.0", "id": next(calls), "method": method,
                                           "params": {**params, "profile": profile}})
        if "error" in reply:
            raise rpc_error(reply["error"])
        return reply["result"]

    try:
        yield rpc
    finally:
        await connection.close()


class _Unwatched:
    """The in-process connection's transport: nobody watches this sender's connection, so its events go nowhere."""

    def write(self, _frame: dict[str, Any]) -> bool:
        return True

    def close(self) -> None:
        pass
