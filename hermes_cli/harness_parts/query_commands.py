"""``hermes harness query`` — the CLI door onto the harness query core.

The serve answers when one is live (it alone observes hot/busy/cold); otherwise
this process reads directly. ``--direct`` is what the serve itself runs, and the
operator's way to skip the dial (``query_serve_route``). The reply is the core's small typed answer
plus ``answered_by``. Core: the agents feature's ``answer``.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import emit_json
from hermes_cli.harness_parts.query_serve_route import query_via_serve

__layer__ = "lanes"
__all__ = ["_cmd_query", "answer_routed"]


def answer_routed(
    question: str, *, instance: str | None = None, limit: int | None = None, direct: bool = False
) -> dict[str, Any]:
    """The serve's answer when one is live, else this process's; ``answered_by`` says which."""

    from agent_runtime.chat_history import answer

    if not direct:
        payload, answered_by = query_via_serve(question, instance, limit)
        if payload is not None:
            return {**payload, "answered_by": answered_by}
    else:
        answered_by = {"lane": "direct_read", "serve_fallback": "direct_requested"}
    return {**answer(question, instance=instance, limit=limit), "answered_by": answered_by}


def _cmd_query(args) -> int:
    from agent_runtime.install_roots import attach_root_observability

    payload = answer_routed(
        args.question,
        instance=getattr(args, "target", None),
        limit=getattr(args, "limit", None),
        direct=bool(getattr(args, "direct", False)),
    )
    # The CLI process's own root resolution, beside the core's ``observer``
    # (which names the process that ANSWERED — the serve, when it did).
    print(emit_json(attach_root_observability(payload)))
    return 0 if payload.get("ok") else 2
