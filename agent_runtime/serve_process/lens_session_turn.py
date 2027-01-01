"""A Lens Episode's turn on upstream's session authority: the ``forge`` that ``lens.LensForge`` is given.

The Episode's own chat is made and stamped with its agent, its monitor and the monitor's account, held read-only (or
bounded, for an act turn), and its message submitted once, as Lens and no person: secret reads are held, and changes
to agents are the act gate's to judge. The token budget and the act gate are counted and judged in the process that
runs the turn, so they are lent in the run record and what was spent comes back the same way.
"""

from __future__ import annotations

import json
import time
from datetime import timedelta
from functools import partial
from typing import TYPE_CHECKING, Any, Callable

if TYPE_CHECKING:
    from agent_runtime.turn_requests import AuthorityClient

__layer__ = "lanes"
__all__ = ["left_episode_turn", "session_episode_forge"]

_POLL_SECONDS = 2.0
#: How long an owner that is stopping or starting is asked again before the turn is given up.
_OWNER_SECONDS = 120.0
#: A turn not sent by then never will be: its serve asks that long for the chat, and that long again to send.
_UNSENT_AFTER = timedelta(seconds=2 * _OWNER_SECONDS + 60)


def session_episode_forge(client: AuthorityClient) -> Callable[..., tuple[bool, dict[str, Any]]]:
    return partial(_forge, client)


def _forge(client: AuthorityClient, *, manifest: dict[str, Any], episode: Any, message: str,
           turn_key: str | None = None, permission_mode: str | None = None, session_id: str | None = None,
           client_message_id: str | None = None) -> tuple[bool, dict[str, Any]]:
    """``(ok, {session_id, reply, error_kind})``."""

    from agent_runtime.chat_tools import PERMISSION_SOURCE_LENS, ChatToolPermissionStore
    from agent_runtime.chat_turn import armed_budget
    from agent_runtime.lens import armed_act, lens_client_message_id
    from agent_runtime.vocabulary import PERMISSION_MODE_READ_ONLY

    turn_id, mode = client_message_id or lens_client_message_id(turn_key or episode.id), permission_mode or PERMISSION_MODE_READ_ONLY
    budget, act = armed_budget(turn_id), armed_act(turn_id)
    if budget is None or (mode != PERMISSION_MODE_READ_ONLY and act is None):
        return False, {"error_kind": "lens_limits_missing"}
    home, session_id, refused = _episode_chat(client, manifest["persona_id"], episode, turn_id, session_id)
    if refused:
        return False, {"error_kind": refused}
    # MUTATION: skip this and test_an_episode_runs_once's turn is offered the writing tools.
    ChatToolPermissionStore().set(persona_id=manifest["persona_id"], session_id=session_id, mode=mode,
                                  reason=f"unattended Lens turn ({episode.id})", source=PERMISSION_SOURCE_LENS)
    lent = {"monitor_id": episode.monitor_id, "budget": budget.lend(), "act": None if act is None else act.lend()}
    receipt, spent = _run(client, home, session_id, message, f"lens:{turn_id}", episode, lent)
    if spent is not None:
        budget.settle(spent)
    return _outcome(receipt, session_id)


def left_episode_turn(client: AuthorityClient) -> Callable[..., tuple[bool, dict[str, Any], dict[str, Any] | None] | None]:
    return partial(_left, client)


def _left(client: AuthorityClient, *, persona_id: str, turn_id: str, age: timedelta
          ) -> tuple[bool, dict[str, Any], dict[str, Any] | None] | None:
    """What became of a turn whose serve stopped before it was told: ``(ok, payload, what it spent)``, or None while
    it runs. Read where the turn is recorded, never sent again; one that never reached its chat was interrupted,
    once its serve cannot be about to send it."""

    from agent_runtime.agents import AgentStore
    from agent_runtime.install_roots import resolve_persona_profile
    from agent_runtime.turn_requests import take_spent
    from agent_runtime.vocabulary import NotFound
    from persistence_assembly import open_persistence_reader

    submission_id, sent = f"lens:{turn_id}", []
    try:
        home = resolve_persona_profile(AgentStore().get(persona_id)).profile_home
        with open_persistence_reader(home) as db:
            sent = db.admissions.match(request_id=submission_id)
    except (NotFound, FileNotFoundError):  # its agent, or the agent's chats, are gone
        pass
    if not sent:
        # MUTATION: drop this and test_a_turn_left_by_a_stopped_serve's turn about to be sent reads interrupted.
        if age < _UNSENT_AFTER:
            return None
        return False, {"error_kind": "interrupted"}, take_spent(submission_id)
    session_id, admission_id = str(sent[0].target_session_id), str(sent[0].admission_id)
    receipt = client.receipt(home, session_id, admission_id, include_result=True)
    if receipt["status"] == "unknown":
        client.resolve_unknown(home, session_id, admission_id, receipt["execution_generation"])
    elif receipt["status"] != "terminal":
        return None
    return *_outcome(receipt, session_id), take_spent(submission_id)


def _outcome(receipt: dict[str, Any], session_id: str) -> tuple[bool, dict[str, Any]]:
    result = receipt.get("result") or {}
    ok = receipt.get("outcome") == "completed" and not result.get("failed")
    return ok, {"session_id": session_id, "reply": result.get("final_response"),
                "error_kind": None if ok else result.get("failure_reason") or receipt.get("outcome") or "outcome_unknown"}


def _episode_chat(client: AuthorityClient, persona_id: str, episode: Any, turn_id: str, session_id: str | None
                  ) -> tuple[Any, str, str | None]:
    """``(profile home, the Episode's chat, None)``, or a refusal's reason last. A follow-up's chat is the Episode's
    own or none: its permission is never set on another."""

    from agent_runtime.agents import AgentStore
    from agent_runtime.agent_lifecycle import reuse_or_place
    from agent_runtime.chat_history import episode_chat_matches
    from agent_runtime.old_chats import adopt_chat
    from agent_runtime.install_roots import resolve_persona_profile
    from agent_runtime.lens import LensStore, LensStoreError, episode_title

    home = resolve_persona_profile(AgentStore().get(persona_id)).profile_home
    try:
        owner = LensStore().owner_of(episode.monitor_id)
    except LensStoreError:
        return home, "", "monitor_not_found"
    if session_id is not None:
        matches = adopt_chat(home, session_id) and episode_chat_matches(session_id, episode.monitor_id, owner)
        return home, session_id, None if matches else "episode_chat_mismatch"
    agent, refusal = reuse_or_place(persona_id)
    if agent is None:
        return home, "", str((refusal or {}).get("reason") or "open_chat_refused")
    return home, _until_the_owner_answers(lambda: client.create_chat(
        home, agent, title=episode_title(episode), request_id=f"{turn_id}:chat", client_scope=owner,
        lens_monitor_id=episode.monitor_id)), None


def _run(client: AuthorityClient, home: Any, session_id: str, message: str, submission_id: str, episode: Any,
         lent: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """``(final receipt, what the turn spent)``. A turn whose owner died is ``unknown``: it is settled, never sent
    again."""

    from agent_runtime.turn_requests import submit_lent_run, take_spent
    from agent_runtime.vocabulary import LENS_SUBJECT_PROVIDER

    subject = "auth:v1:" + json.dumps([LENS_SUBJECT_PROVIDER, "", episode.monitor_id], separators=(",", ":"))
    author = {"id": f"lens:{episode.monitor_id}", "name": episode.monitor_id, "is_bot": True}
    receipt = _until_the_owner_answers(lambda: submit_lent_run(client, home, session_id, message, subject=subject,
                                                submission_id=submission_id, turn_author=author, lens=lent))
    while receipt["status"] not in ("terminal", "unknown"):
        time.sleep(_POLL_SECONDS)
        receipt = _until_the_owner_answers(lambda: client.receipt(home, session_id, receipt["admission_id"], include_result=True))
    if receipt["status"] == "unknown":
        _until_the_owner_answers(lambda: client.resolve_unknown(home, session_id, receipt["admission_id"],
                                                 receipt["execution_generation"]))
    return receipt, take_spent(submission_id)


def _until_the_owner_answers(call: Callable[[], Any]) -> Any:
    """``call()``, asked again while the chat's owner does not answer; its refusal is raised. Every call here is safe
    to repeat."""

    from hermes_cli.gateway_client import GatewayClientError, GatewayRPCError

    end = time.monotonic() + _OWNER_SECONDS
    while True:
        try:
            return call()
        except (GatewayClientError, TimeoutError) as lost:
            passing = not isinstance(lost, GatewayRPCError) or str(lost) in (
                "runtime_draining", "runtime_retired", "storage_unavailable")
            if not passing or time.monotonic() > end:
                raise
            time.sleep(_POLL_SECONDS)
