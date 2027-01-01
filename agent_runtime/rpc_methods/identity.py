"""Agent Identity transport. Decisions and write ownership stay behind agents."""
from agent_runtime.serve_methods import ERR_CONFLICT, ERR_INVALID_PARAMS, ERR_NOT_FOUND, defer_or_inline, err, ok
from agent_runtime.vocabulary import Refusal

__layer__ = "lanes"


def edit_reply(rid, params, context, name):
    def execute():
        from agent_runtime.agent_edits import apply_agent_edit, preview_agent_edit

        authority = getattr(context, "authority", None)
        try:
            if name == "runtime.agent.edit.preview":
                result = preview_agent_edit(params, authority=authority)
            else:
                result = apply_agent_edit(name, params, authority=authority)
            if result.get("ok") is False:
                return err(rid, ERR_CONFLICT, "The operation was refused.", result)
            return ok(rid, result)
        except Refusal:
            raise
        except FileNotFoundError:
            return err(rid, ERR_NOT_FOUND, "The agent record is unavailable.", {"reason": "agent_not_found"})
        except ValueError as exc:
            field = str(exc) if str(exc) in params else None
            return err(rid, ERR_INVALID_PARAMS, "Invalid parameters.", {"reason": "invalid_parameters", "field": field})

    return defer_or_inline(rid, name, context, execute)
