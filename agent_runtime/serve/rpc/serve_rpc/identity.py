"""Agent Identity transport. Decisions and write ownership stay behind agents."""
from agent_runtime.agents import (
    AgentDeleteRefused, AgentDuplicateRefused, AgentEditRefused, AvatarRefusal,
    CharacterAssignmentReason, CharacterAssignmentRefused, ProfileAvatarRefused,
    apply_agent_edit, preview_agent_edit,
)
from agent_runtime.serve.rpc.serve_rpc.protocol import (
    ERR_CONFLICT, ERR_INVALID_PARAMS, ERR_NOT_FOUND, defer_or_inline, err, ok,
)
from agent_runtime.vocabulary import NotFound

__layer__ = "lanes"


def edit_reply(rid, params, context, name):
    def execute():
        authority = getattr(context, "authority", None)
        try:
            if name == "runtime.agent.edit.preview":
                result = preview_agent_edit(params, authority=authority)
            else:
                result = apply_agent_edit(name, params, authority=authority)
            if result.get("ok") is False:
                return err(rid, ERR_CONFLICT, "The operation was refused.", result)
            return ok(rid, result)
        except AgentEditRefused as exc:
            return err(rid, exc.code, "Agent change refused.", exc.data)
        except CharacterAssignmentRefused as exc:
            code = ERR_INVALID_PARAMS if exc.reason == CharacterAssignmentReason.INVALID else ERR_CONFLICT
            return err(rid, code, exc.detail, {"reason": exc.reason.value})
        except ProfileAvatarRefused as exc:
            code = ERR_CONFLICT if exc.reason == AvatarRefusal.STALE else ERR_INVALID_PARAMS
            return err(rid, code, "The portrait could not be saved.", {"reason": exc.reason.value})
        except AgentDeleteRefused as exc:
            code = ERR_NOT_FOUND if exc.reason == "persona_not_found" else ERR_CONFLICT
            return err(rid, code, str(exc), {"reason": exc.reason, **exc.data})
        except AgentDuplicateRefused as exc:
            code = ERR_CONFLICT if exc.reason == "agent_name_taken" else ERR_INVALID_PARAMS
            return err(rid, code, str(exc), {"reason": exc.reason, **exc.data})
        except (FileNotFoundError, NotFound):
            return err(rid, ERR_NOT_FOUND, "The agent record is unavailable.", {"reason": "agent_not_found"})
        except ValueError as exc:
            field = str(exc) if str(exc) in params else None
            return err(rid, ERR_INVALID_PARAMS, "Invalid parameters.", {"reason": "invalid_parameters", "field": field})

    return defer_or_inline(rid, name, context, execute)
