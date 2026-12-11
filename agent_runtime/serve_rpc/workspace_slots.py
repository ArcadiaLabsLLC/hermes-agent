"""``runtime.workspace.slots.*`` / ``.slot.*`` and ``runtime.persona.instance.slots.*`` — the repo-slot doors (build plan §3.4).

All ``console``. The verbs that touch THIS machine — ``slot.bind``, ``slot.env.set``,
``slots.report``, and Phase B's ``slot.clone`` and ``recipe.run_step`` (they spawn on this
machine), and ``slot.create`` (it makes a folder on this machine) — are on ``LOCAL_CONSOLE_METHODS``: a paired console
device may read a workspace's slots, never write the operator's paths or environment.
``slots.declare`` is gated on the realm PUBLISH right (call 8a) and takes the same inline
``credential`` object the realm verbs do. Every refusal is a typed ``data.reason``.
``slot.env.set`` REPLACES the fill; ``env_keep: [names]`` carries named stored values over, so
an editor that reads only ``slots.show``'s non-secret ``fill`` shape can change one key.
The setup recipe lives in the repository (plan ``slot-setup-recipe-2026-11-15.md`` §3):
``recipe.show`` is this machine's readiness plus the checkout's recipe for this platform,
``recipe.script`` the install script's text, both read-only; ``recipe.set`` is refused
``recipe_in_repository`` (a recipe changes by a commit).
"""

from agent_runtime.serve.call_authorization import TIER_CONSOLE
from agent_runtime.serve_rpc.protocol import ERR_CONFLICT, ERR_HANDLER_FAILED, ERR_INVALID_PARAMS, ERR_NOT_FOUND, err, ok
from agent_runtime.serve_rpc.registry import method

__layer__ = "lanes"

#: ``SlotRefused.reason`` / ``SlotEnvRefused.reason`` → the JSON-RPC error code it rides.
_REFUSAL_CODES = {
    "invalid_slot_name": ERR_INVALID_PARAMS,
    "invalid_clone_url": ERR_INVALID_PARAMS,
    "invalid_declaration": ERR_INVALID_PARAMS,
    "invalid_path": ERR_INVALID_PARAMS,
    "invalid_fill": ERR_INVALID_PARAMS,
    "secret_in_env": ERR_INVALID_PARAMS,
    "recipe_in_repository": ERR_INVALID_PARAMS,
    "recipe_blank": ERR_NOT_FOUND,
    "no_script": ERR_NOT_FOUND,
    "workspace_not_found": ERR_NOT_FOUND,
    "slot_not_declared": ERR_NOT_FOUND,
    "path_not_found": ERR_NOT_FOUND,
    "realm_publish_denied": ERR_HANDLER_FAILED,
    # The setup recipe (Phase B, row H10); ``stale_revision`` rides ERR_CONFLICT.
    "unknown_step": ERR_INVALID_PARAMS,
    "derived_step_immutable": ERR_INVALID_PARAMS,
    "invalid_step": ERR_INVALID_PARAMS,
    "duplicate_step_id": ERR_INVALID_PARAMS,
    "credential_in_step": ERR_INVALID_PARAMS,
    # Clone / run_step (row H11); the conflicts (already bound, not empty, running, replayed,
    # unbound here) ride ERR_CONFLICT.
    "clone_url_carries_credential": ERR_INVALID_PARAMS,
    "step_not_runnable": ERR_INVALID_PARAMS,
    # Create (MC-PHONE-FILES-A-PHONE-KEEPS-PROJECT-FOLDERS-IN-ITS-NAMESPACE): a slot with a clone URL is
    # set up by Clone; a device whose git cannot be read refuses rather than guessing one.
    "slot_has_repository": ERR_INVALID_PARAMS,
    "git_unavailable": ERR_HANDLER_FAILED,
}


def _refused(rid, exc) -> dict:
    reason = getattr(exc, "reason", "invalid_request")
    data = {"reason": reason, "detail": getattr(exc, "detail", "")}
    return err(rid, _REFUSAL_CODES.get(reason, ERR_CONFLICT), "The slot request was refused.", data)


def _workspace(params: dict) -> str:
    from agent_runtime.install_roots import paths
    from agent_runtime.workspace_slots import REASON_WORKSPACE_NOT_FOUND, SlotRefused

    workspace_id = params.get("workspace_id")
    if not isinstance(workspace_id, str) or not workspace_id.strip():
        raise SlotRefused("invalid_declaration", "workspace_id is required")
    if not paths.workspace_path(workspace_id).exists():
        raise SlotRefused(REASON_WORKSPACE_NOT_FOUND, workspace_id)
    return workspace_id


def _issued_at(params: dict) -> str:
    from agent_runtime.workspace_slots import SlotRefused, stamp_epoch

    issued_at = params.get("issued_at")
    if stamp_epoch(issued_at) is None:
        raise SlotRefused("invalid_declaration", "issued_at must be an ISO-8601 stamp")
    return str(issued_at)


def _guarded(handler):
    def run(rid, params, context=None):
        from agent_runtime.workspace_slot_env import SlotEnvRefused
        from agent_runtime.workspace_slots import SlotRefused

        try:
            return ok(rid, handler(params or {}))
        except (SlotRefused, SlotEnvRefused) as exc:
            return _refused(rid, exc)
    return run


@method("runtime.workspace.slots.show", tier=TIER_CONSOLE)
@_guarded
def _slots_show(params):
    from agent_runtime.workspace_slots import show

    return show(_workspace(params))


@method("runtime.workspace.slots.declare", tier=TIER_CONSOLE)
@_guarded
def _slots_declare(params):
    from agent_runtime.realm_membership import RealmSyncCredential
    from agent_runtime.workspace_slots import declare, machine_id, require_publish_right

    workspace_id = _workspace(params)
    raw = params.get("credential")
    require_publish_right(workspace_id, None if raw is None else RealmSyncCredential.parse(raw))
    return declare(workspace_id, params.get("slots"), issued_at=_issued_at(params), machine=machine_id())


@method("runtime.workspace.slots.report", tier=TIER_CONSOLE)
@_guarded
def _slots_report(params):
    from agent_runtime.workspace_slots_probe import report

    return report(_workspace(params))


@method("runtime.workspace.slot.bind", tier=TIER_CONSOLE)
@_guarded
def _slot_bind(params):
    from agent_runtime.workspace_slots import bind

    return bind(_workspace(params), str(params.get("slot") or ""), str(params.get("path") or ""),
                issued_at=_issued_at(params))


@method("runtime.workspace.slot.unbind", tier=TIER_CONSOLE)
@_guarded
def _slot_unbind(params):
    from agent_runtime.workspace_slots import unbind

    return unbind(_workspace(params), str(params.get("slot") or ""))


@method("runtime.workspace.slot.env.set", tier=TIER_CONSOLE)
@_guarded
def _slot_env_set(params):
    from agent_runtime.workspace_slot_env import fill_shape, set_slot_fill
    from agent_runtime.workspace_slot_repo_recipe import slot_recipe
    from agent_runtime.workspace_slots import REASON_SLOT_NOT_DECLARED, SlotRefused, live_slots, load_document, secret_keys
    from agent_runtime.workspace_slots_probe import report

    workspace_id, slot = _workspace(params), str(params.get("slot") or "")
    declared = live_slots(load_document(workspace_id)).get(slot)
    if declared is None:
        raise SlotRefused(REASON_SLOT_NOT_DECLARED, slot)
    keep = params.get("env_keep")
    fill = set_slot_fill(workspace_id, slot, env=params.get("env"), tool_paths=params.get("tool_paths"),
                         path_prepend=params.get("path_prepend"), dotenv=params.get("dotenv"), venv=params.get("venv"),
                         secret_keys=secret_keys(slot_recipe(workspace_id, slot)), issued_at=_issued_at(params),
                         env_keep=keep, skipped=params.get("skipped"))
    row = report(workspace_id)["slots"].get(slot, {})
    return {"slot": slot, "env_keys": sorted(fill.env), "tool_paths": sorted(fill.tool_paths),
            "path_prepend": len(fill.path_prepend), "report": row, "fill": fill_shape(workspace_id, slot),
            # A kept name with no stored value: the editor's view was stale (not an error).
            "env_keep_missing": sorted(set(keep or ()) - set(fill.env))}


# ── the setup recipe (Phase B, row H10 — build plan §3.5) ──


@method("runtime.workspace.recipe.show", tier=TIER_CONSOLE)
@_guarded
def _recipe_show(params):
    from agent_runtime.workspace_slot_recipe_store import show_recipe
    from agent_runtime.workspace_slot_setup import settle_runs

    workspace_id = _workspace(params)
    settle_runs(workspace_id)  # a run a watcher missed (serve restarted) ends before it is read
    return show_recipe(workspace_id)


@method("runtime.workspace.slot.clone", tier=TIER_CONSOLE)
@_guarded
def _slot_clone(params):
    """Clone the slot into ``dest_path`` as a background terminal row; the machine's own git authenticates (call 8b)."""

    from agent_runtime.workspace_slot_setup import clone_slot

    return clone_slot(_workspace(params), str(params.get("slot") or ""), str(params.get("dest_path") or ""),
                      issued_at=_issued_at(params))


@method("runtime.workspace.slot.create", tier=TIER_CONSOLE)
@_guarded
def _slot_create(params):
    """Make a LOCAL slot's folder in the Harness's own folder, a git repository, and bind it here.

    The Harness picks the folder; no path is taken from the caller (a phone's projects live in its own storage)."""

    from agent_runtime.workspace_slot_setup import create_slot

    return create_slot(_workspace(params), str(params.get("slot") or ""), issued_at=_issued_at(params))


@method("runtime.workspace.recipe.run_step", tier=TIER_CONSOLE)
@_guarded
def _recipe_run_step(params):
    """Run the repository recipe's install script, on this explicit request only, when ``sha256`` is the one shown."""

    from agent_runtime.workspace_slot_setup import run_step

    return run_step(_workspace(params), str(params.get("slot") or ""), str(params.get("step_id") or ""),
                    sha256=str(params.get("sha256") or ""), issued_at=_issued_at(params))


@method("runtime.workspace.recipe.script", tier=TIER_CONSOLE)
@_guarded
def _recipe_script(params):
    """One slot's install script for this platform, ``{slot, path, commit, sha256, text}`` — read-only."""

    from agent_runtime.workspace_slot_recipe_store import show_script

    return show_script(_workspace(params), str(params.get("slot") or ""))


@method("runtime.workspace.recipe.set", tier=TIER_CONSOLE)
@_guarded
def _recipe_set(params):
    """Refused ``recipe_in_repository``: the recipe changes by a commit to the repository (kept one release)."""

    from agent_runtime.workspace_slot_recipe_store import set_recipe

    return set_recipe(_workspace(params), str(params.get("slot") or ""))


# ── the per-instance assignment (the Agent Console's editor — owner correction 2026-10-04) ──

_ASSIGNMENT_CODES = {
    "invalid_request": ERR_INVALID_PARAMS,
    "instance_not_found": ERR_NOT_FOUND,
    "slot_not_in_workspace": ERR_INVALID_PARAMS,
    "primary_not_assigned": ERR_INVALID_PARAMS,
    "context_files_invalid": ERR_INVALID_PARAMS,
    "instance_has_no_workspace": ERR_CONFLICT,
    "stale_revision": ERR_CONFLICT,
}


def _assignment(handler):
    def run(rid, params, context=None):
        from agent_runtime.persona_slots import SlotAssignmentRefused

        try:
            return ok(rid, handler(params or {}))
        except SlotAssignmentRefused as exc:
            return err(rid, _ASSIGNMENT_CODES.get(exc.reason, ERR_CONFLICT), "The slot assignment was refused.",
                       {"reason": exc.reason, "detail": exc.detail})
    return run


@method("runtime.persona.instance.slots.show", tier=TIER_CONSOLE)
@_assignment
def _instance_slots_show(params):
    from agent_runtime.persona_slots import show_instance_slots

    return show_instance_slots(str(params.get("persona_instance_id") or ""))


@method("runtime.persona.instance.slots.set", tier=TIER_CONSOLE)
@_assignment
def _instance_slots_set(params):
    from agent_runtime.persona_slots import set_instance_slots

    return set_instance_slots(str(params.get("persona_instance_id") or ""), params.get("slots"), params.get("primary"),
                              issued_at=str(params.get("issued_at") or ""),
                              context_files=params.get("context_files"))


@method("runtime.persona.instance.recall.set", tier=TIER_CONSOLE)
@_assignment
def _instance_recall_set(params):
    """Turn this agent's recall across its workspace's shared chat store on or off (default off)."""

    from agent_runtime.persona_slots import set_instance_recall

    return set_instance_recall(str(params.get("persona_instance_id") or ""), params.get("enabled"),
                               issued_at=str(params.get("issued_at") or ""))


# ── the workspace's content: categories, guidance, artifacts, shared chats (RT-WS-ABSORB-CONTENT-DOC) ──

_CONTENT_WRITE = ("workspace_id", "issued_at", "credential")
#: The honoured keys of the workspace content verbs (the manifest's ``params``, the launcher mirror).
WORKSPACE_CONTENT_METHOD_PARAMS: dict[str, tuple[str, ...]] = {
    "runtime.workspace.category.set": (*_CONTENT_WRITE, "category", "slot", "subpath", "shared", "context_files"),
    "runtime.workspace.guidance.set": (*_CONTENT_WRITE, "description", "instructions"),
    "runtime.workspace.artifacts.list": ("workspace_id",),
    "runtime.workspace.chat.share": ("workspace_id", "session_id", "shared", "credential"),
    "runtime.workspace.chat.fold": ("workspace_id",),
}

# The content refusals beside the slot ones; ``category_not_shared`` / ``chats_folder_unbound`` /
# ``guidance_not_shared`` / ``stale_revision`` ride ERR_CONFLICT.
_REFUSAL_CODES.update({
    "unknown_category": ERR_INVALID_PARAMS,
    "guidance_too_long": ERR_INVALID_PARAMS,
    "category_not_source_controlled": ERR_INVALID_PARAMS,
    "session_not_found": ERR_NOT_FOUND,
})


def _inline_credential(params: dict):
    from agent_runtime.realm_membership import RealmSyncCredential
    from agent_runtime.realm_sync.models import RealmSyncError
    from agent_runtime.workspace_slots import SlotRefused

    raw = params.get("credential")
    try:
        return None if raw is None else RealmSyncCredential.parse(raw)
    except RealmSyncError as exc:
        raise SlotRefused("invalid_declaration", "credential") from exc


def _content_verb(handler):
    """:func:`_guarded`, plus the chats folder's git publication refusal (push, worktree, fence)."""

    def run(rid, params, context=None):
        from agent_runtime.work_store.reasons import WorkRefused

        try:
            return _guarded(handler)(rid, params, context)
        except WorkRefused as exc:
            return err(rid, ERR_CONFLICT, "The workspace's chats folder could not publish.",
                       {"reason": getattr(getattr(exc, "reason", None), "value", "work_refused"), "detail": str(exc)})
    return run


@method("runtime.workspace.category.set", tier=TIER_CONSOLE)
@_content_verb
def _category_set(params):
    from agent_runtime.workspace_categories import set_category

    return set_category(_workspace(params), str(params.get("category") or ""), slot=params.get("slot"),
                        subpath=params.get("subpath"), shared=params.get("shared"), issued_at=_issued_at(params),
                        context_files=params.get("context_files"), credential=_inline_credential(params))


@method("runtime.workspace.guidance.set", tier=TIER_CONSOLE)
@_content_verb
def _guidance_set(params):
    from agent_runtime.workspace_categories import set_guidance

    return set_guidance(_workspace(params), description=params.get("description"),
                        instructions=params.get("instructions"), issued_at=_issued_at(params),
                        credential=_inline_credential(params))


@method("runtime.workspace.artifacts.list", tier=TIER_CONSOLE)
@_content_verb
def _artifacts_list(params):
    """The artifacts folder's names and sizes on this machine; hermes never writes there."""

    from agent_runtime.workspace_categories import artifacts_list

    return artifacts_list(_workspace(params))


@method("runtime.workspace.chat.share", tier=TIER_CONSOLE)
@_content_verb
def _chat_share(params):
    """Share one chat into the workspace's chats folder (backfill, then every turn end) or stop sharing it."""

    from agent_runtime.chat_session_scope import SessionDbAccess, open_chat_session_db, resolve_chat_session_scope
    from agent_runtime.workspace_chat_export import ChatHome, share

    workspace_id = _workspace(params)
    credential = _inline_credential(params)
    session_id = str(params.get("session_id") or "")
    session_db = (open_chat_session_db(resolve_chat_session_scope(session_id=session_id), access=SessionDbAccess.READ)
                  if session_id and params.get("shared") is True else None)
    return share(ChatHome.workspace(workspace_id), session_id, params.get("shared"), session_db=session_db,
                 credentials={credential.realm_id: credential} if credential else None)


@method("runtime.workspace.chat.fold", tier=TIER_CONSOLE)
@_content_verb
def _chat_fold(params):
    """Fetch the workspace's chats folder to its remote tip and fold new turns into its shared store."""

    from agent_runtime.workspace_chat_export import ChatHome
    from agent_runtime.workspace_chat_fold import fold_from_remote

    return fold_from_remote(ChatHome.workspace(_workspace(params)))
