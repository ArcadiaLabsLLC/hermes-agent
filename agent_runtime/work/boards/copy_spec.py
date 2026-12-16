"""The editable board template contract. Document ownership stays with the consumer."""
from agent_runtime.work.boards.links import account, authorize, board_key, identity
from agent_runtime.work.boards.model import KIND_PERSONAL
from agent_runtime.work.boards.sync import observed
from agent_runtime.work.boards.work_store import board as storage
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

__layer__ = "lanes"

_TEMPLATES = {"queues": ("mission-board", "work-rows", "My board"),
              "owned": ("work-board", "owned-work", "My Tasks board")}
_COLUMNS = {"queued": "Queued", "active": "Active", "needs_you": "Needs you", "done": "Done",
            "refuted": "Refuted", "closed_by_owner": "Closed by owner"}


def copy_spec(scope, params):
    account(params)
    kind = params.get("board_kind")
    if not isinstance(kind, str) or kind not in _TEMPLATES:
        raise WorkRefused(Reason.INVALID)
    queues = kind == "queues"
    personal = scope.kind == KIND_PERSONAL
    if personal and queues:
        raise WorkRefused(Reason.COPY_NOT_ALLOWED)
    authorize(scope)
    try:
        brains = [{"board": identity(board_key(scope, b)), "label": b.slot}
                  for b in observed(scope.workspace_id).boards if b.bound_here and b.brain_dir and storage.notes(b)]
    except (OSError, ValueError) as exc:
        raise WorkRefused(Reason.COPY_SOURCE_UNAVAILABLE) from exc
    if not brains:
        raise WorkRefused(Reason.COPY_SOURCE_UNAVAILABLE)
    template, source, title = _TEMPLATES[kind]
    columns = dict(_COLUMNS)
    if queues:
        columns["active"] = "In progress"
        columns = {key: columns[key] for key in ("queued", "active", "needs_you")}
    chips = {"ready": ("Ready", "not status=blocked and not status=deferred"),
             "blocked": ("Blocked", "status=blocked"), "deferred": ("Deferred", "status=deferred"),
             "needs-plan": ("Needs plan", "plan=needed"), "live-check": ("Live check", "check=live"),
             "decision": ("Decision", "decision=open"), "needs-me": ("Needs me", "needs-owner"),
             "stale": ("Stale", "stale")}
    if queues:
        chips["this-machine"] = ("This machine", "host=this-machine")
    else:
        chips["running"] = ("Running", "run=Running")
    filters = [{"id": key, "label": label, "values": [value]} for key, (label, value) in chips.items()]
    filters.append({"id": "brain", "label": "Brain", "values": [b["board"]["slot"] for b in brains]})
    return {"spec_revision": 1, "board_kind": kind, "workspace_id": None if personal else scope.workspace_id,
            "title": title, "section_id": "board", "source": source, "template_id": template, "template_revision": 1,
            "columns": [{"id": key, "label": label} for key, label in columns.items()],
            "filters": filters,
            "brains": brains, "defaults": {"column_ids": ["queued", "active", "needs_you"], "filter_ids": ["ready"]}}
