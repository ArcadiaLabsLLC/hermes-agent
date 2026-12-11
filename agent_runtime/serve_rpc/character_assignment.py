"""Revision-checked agent character commands; independent of office/rendering.

The declared method names are the capability boundary. The agent record is the one
owner of its character: an agent with no record has none until a choice is saved.
"""

from agent_runtime.serve.call_authorization import TIER_CONSOLE, TIER_READ
from agent_runtime.character_assignment import CharacterAssignmentReason, CharacterAssignmentRefused
from agent_runtime.character_assignment_service import read_character_assignment, restore_character_assignment, write_character_assignment
from agent_runtime.errors import NotFound
from agent_runtime.serve_rpc.protocol import ERR_CONFLICT, ERR_INVALID_PARAMS, ERR_NOT_FOUND, err, ok
from agent_runtime.serve_rpc.registry import method

__layer__ = "lanes"


def _character_response(rid, params, handler):
    if not isinstance(params, dict):
        return err(rid, ERR_INVALID_PARAMS, "An agent subject is required.")
    try:
        return ok(rid, handler(params))
    except CharacterAssignmentRefused as exc:
        code = ERR_INVALID_PARAMS if exc.reason == CharacterAssignmentReason.INVALID else ERR_CONFLICT
        return err(rid, code, exc.detail, {"reason": exc.reason.value})
    except (FileNotFoundError, NotFound):
        return err(rid, ERR_NOT_FOUND, "The agent record is unavailable.", {"reason": "agent_not_found"})


@method("runtime.character.appearance.set", tier=TIER_CONSOLE)
def _runtime_character_appearance_set(rid, params, context=None):
    from agent_runtime.agent_portrait import write_agent_appearance
    from agent_runtime.profile_avatar import ProfileAvatarRefused
    try:
        return _character_response(rid, params, write_agent_appearance)
    except ProfileAvatarRefused as exc:
        return err(rid, ERR_INVALID_PARAMS, "The agent portrait could not be saved.", {"reason": exc.reason.value})


@method("runtime.character.portrait", tier=TIER_READ)
def _runtime_character_portrait(rid, params, context=None):
    from agent_runtime.agent_portrait import read_agent_portrait
    return _character_response(rid, params, read_agent_portrait)


@method("runtime.character.assignment.get", tier=TIER_READ)
def _runtime_character_assignment_get(rid, params, context=None):
    return _character_response(rid, params, read_character_assignment)


@method("runtime.character.assignment.set", tier=TIER_CONSOLE)
def _runtime_character_assignment_set(rid, params, context=None):
    return _character_response(rid, params, write_character_assignment)


@method("runtime.character.assignment.restore_previous", tier=TIER_CONSOLE)
def _runtime_character_assignment_restore(rid, params, context=None):
    return _character_response(rid, params, restore_character_assignment)
