"""Revision-checked agent character commands; independent of office/rendering.

The declared method names are the capability boundary. The agent record is the one
owner of its character: an agent with no record has none until a choice is saved.
"""

from agent_runtime.vocabulary import TIER_CONSOLE, TIER_READ
from agent_runtime.agents import CharacterAssignmentReason, CharacterAssignmentRefused
from agent_runtime.agents import read_character_assignment
from agent_runtime.vocabulary import NotFound
from agent_runtime.serve.rpc.serve_rpc.protocol import ERR_CONFLICT, ERR_INVALID_PARAMS, ERR_NOT_FOUND, defer_read, err, ok
from agent_runtime.serve.rpc.serve_rpc.identity import edit_reply
from agent_runtime.serve.rpc.serve_rpc.registry import method

__layer__ = "lanes"


def _character_response(rid, params, handler, context=None):
    if not isinstance(params, dict):
        return err(rid, ERR_INVALID_PARAMS, "An agent subject is required.")
    if context is not False and params.get("kind") == "instance":
        return defer_read(rid, "runtime.character", context, lambda: _fenced_character(rid, params, handler, context))
    try:
        return ok(rid, handler(params))
    except CharacterAssignmentRefused as exc:
        code = ERR_INVALID_PARAMS if exc.reason == CharacterAssignmentReason.INVALID else ERR_CONFLICT
        return err(rid, code, exc.detail, {"reason": exc.reason.value})
    except (FileNotFoundError, NotFound):
        return err(rid, ERR_NOT_FOUND, "The agent record is unavailable.", {"reason": "agent_not_found"})


def _fenced_character(rid, params, handler, context):
    """An agent's character only where its reader may read the agent's workspace; else as a missing agent."""
    from agent_runtime.serve.rpc.serve_rpc.account_fence import InstancePlaces, access_check, refusal

    places = InstancePlaces(access_check(params, context))
    seat = places.seat(params.get("id"))
    if seat is not None:
        # MUTATION: skip this fence and test_read_accounts' stranger reads another account's agent character.
        frame = refusal(rid, places.check.instance(seat), "id", params.get("id"), missing=lambda: err(
            rid, ERR_NOT_FOUND, "The agent record is unavailable.", {"reason": "agent_not_found"}))
        if frame is not None:
            return frame
    return _character_response(rid, params, handler, False)


@method("runtime.character.appearance.set", tier=TIER_CONSOLE)
def _runtime_character_appearance_set(rid, params, context=None):
    return edit_reply(rid, params, context, "runtime.character.appearance.set")


@method("runtime.character.portrait", tier=TIER_READ)
def _runtime_character_portrait(rid, params, context=None):
    from agent_runtime.agents import read_agent_portrait
    return _character_response(rid, params, read_agent_portrait, context)


@method("runtime.character.assignment.get", tier=TIER_READ)
def _runtime_character_assignment_get(rid, params, context=None):
    return _character_response(rid, params, read_character_assignment, context)


@method("runtime.character.assignment.set", tier=TIER_CONSOLE)
def _runtime_character_assignment_set(rid, params, context=None):
    return edit_reply(rid, params, context, "runtime.character.assignment.set")


@method("runtime.character.assignment.restore_previous", tier=TIER_CONSOLE)
def _runtime_character_assignment_restore(rid, params, context=None):
    return edit_reply(rid, params, context, "runtime.character.assignment.restore_previous")
