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

from agent_runtime.vocabulary import TIER_CONSOLE
from agent_runtime.serve_methods import ok
from agent_runtime.serve_methods import method, publish_params
from agent_runtime.rpc_methods.account_fence import changes

__layer__ = "lanes"

def _workspace(params: dict) -> str:
    from agent_runtime.workspaces import require_workspace

    return require_workspace(params.get("workspace_id"))


def _issued_at(params: dict) -> str:
    from agent_runtime.workspaces import SlotRefused, stamp_epoch

    issued_at = params.get("issued_at")
    if stamp_epoch(issued_at) is None:
        raise SlotRefused("invalid_declaration", "issued_at must be an ISO-8601 stamp")
    return str(issued_at)


def _guarded(handler):
    def run(rid, params, context=None):
        return ok(rid, handler(params or {}))
    return run


@method("runtime.workspace.slots.show", tier=TIER_CONSOLE)
@_guarded
def _slots_show(params):
    from agent_runtime.chats import readable_chat_ids
    from agent_runtime.prompt_observability import load_workspace_agents_context
    from agent_runtime.workspace_admin import show

    answer = show(_workspace(params), load=load_workspace_agents_context)
    readable = readable_chat_ids(answer["shared_chats"], client_scope=params.get("client_scope"))
    return {**answer, "shared_chats": sorted(readable)}


@method("runtime.workspace.slots.declare", tier=TIER_CONSOLE)
@changes("workspace_id")
@_guarded
def _slots_declare(params):
    from agent_runtime.realm_membership import RealmSyncCredential
    from agent_runtime.workspace_admin import declare_as_publisher

    workspace_id = _workspace(params)
    raw = params.get("credential")
    return declare_as_publisher(workspace_id, params.get("slots"), issued_at=_issued_at(params),
                                credential=None if raw is None else RealmSyncCredential.parse(raw))


@method("runtime.workspace.slots.report", tier=TIER_CONSOLE)
@_guarded
def _slots_report(params):
    from agent_runtime.workspaces import report

    return report(_workspace(params))


@method("runtime.workspace.slot.bind", tier=TIER_CONSOLE)
@_guarded
def _slot_bind(params):
    from agent_runtime.workspaces import bind

    return bind(_workspace(params), str(params.get("slot") or ""), str(params.get("path") or ""),
                issued_at=_issued_at(params))


@method("runtime.workspace.slot.unbind", tier=TIER_CONSOLE)
@_guarded
def _slot_unbind(params):
    from agent_runtime.workspaces import unbind

    return unbind(_workspace(params), str(params.get("slot") or ""))


@method("runtime.workspace.slot.env.set", tier=TIER_CONSOLE)
@_guarded
def _slot_env_set(params):
    from agent_runtime.workspaces import set_slot_env

    return set_slot_env(_workspace(params), str(params.get("slot") or ""), env=params.get("env"),
                        tool_paths=params.get("tool_paths"), path_prepend=params.get("path_prepend"),
                        dotenv=params.get("dotenv"), venv=params.get("venv"), issued_at=_issued_at(params),
                        env_keep=params.get("env_keep"), skipped=params.get("skipped"))


# ── the setup recipe (Phase B, row H10 — build plan §3.5) ──


@method("runtime.workspace.recipe.show", tier=TIER_CONSOLE)
@_guarded
def _recipe_show(params):
    from agent_runtime.workspaces import show_recipe

    return show_recipe(_workspace(params))


@method("runtime.workspace.slot.clone", tier=TIER_CONSOLE)
@_guarded
def _slot_clone(params):
    """Clone the slot into ``dest_path`` as a background terminal row; the machine's own git authenticates (call 8b)."""

    from agent_runtime.workspaces import clone_slot

    return clone_slot(_workspace(params), str(params.get("slot") or ""), str(params.get("dest_path") or ""),
                      issued_at=_issued_at(params))


@method("runtime.workspace.slot.create", tier=TIER_CONSOLE)
@_guarded
def _slot_create(params):
    """Make a LOCAL slot's folder in the Harness's own folder, a git repository, and bind it here.

    The Harness picks the folder; no path is taken from the caller (a phone's projects live in its own storage)."""

    from agent_runtime.workspaces import create_slot

    return create_slot(_workspace(params), str(params.get("slot") or ""), issued_at=_issued_at(params))


@method("runtime.workspace.recipe.run_step", tier=TIER_CONSOLE)
@_guarded
def _recipe_run_step(params):
    """Run the repository recipe's install script, on this explicit request only, when ``sha256`` is the one shown."""

    from agent_runtime.workspaces import run_step

    return run_step(_workspace(params), str(params.get("slot") or ""), str(params.get("step_id") or ""),
                    sha256=str(params.get("sha256") or ""), issued_at=_issued_at(params))


@method("runtime.workspace.recipe.script", tier=TIER_CONSOLE)
@_guarded
def _recipe_script(params):
    """One slot's install script for this platform, ``{slot, path, commit, sha256, text}`` — read-only."""

    from agent_runtime.workspaces import show_script

    return show_script(_workspace(params), str(params.get("slot") or ""))


@method("runtime.workspace.recipe.set", tier=TIER_CONSOLE)
@_guarded
def _recipe_set(params):
    """Refused ``recipe_in_repository``: the recipe changes by a commit to the repository (kept one release)."""

    from agent_runtime.workspaces import set_recipe

    return set_recipe(_workspace(params), str(params.get("slot") or ""))


# ── the per-instance assignment (the Agent Console's editor — owner correction 2026-10-04) ──

@method("runtime.persona.instance.slots.show", tier=TIER_CONSOLE)
@_guarded
def _instance_slots_show(params):
    from agent_runtime.agents import show_instance_slots

    return show_instance_slots(str(params.get("persona_instance_id") or ""))


@method("runtime.persona.instance.slots.set", tier=TIER_CONSOLE)
@changes("persona_instance_id")
@_guarded
def _instance_slots_set(params):
    from agent_runtime.agents import set_instance_slots

    return set_instance_slots(str(params.get("persona_instance_id") or ""), params.get("slots"), params.get("primary"),
                              issued_at=str(params.get("issued_at") or ""),
                              context_files=params.get("context_files"))


@method("runtime.persona.instance.recall.set", tier=TIER_CONSOLE)
@changes("persona_instance_id")
@_guarded
def _instance_recall_set(params):
    """Turn this agent's recall across its workspace's shared chat store on or off (default off)."""

    from agent_runtime.agents import set_instance_recall

    return set_instance_recall(str(params.get("persona_instance_id") or ""), params.get("enabled"),
                               issued_at=str(params.get("issued_at") or ""))


# ── the workspace's content: categories, guidance, artifacts, shared chats (RT-WS-ABSORB-CONTENT-DOC) ──

_CONTENT_WRITE = ("workspace_id", "issued_at", "credential")
#: The honoured keys of the workspace content verbs (the manifest's ``params``, the launcher mirror).
WORKSPACE_CONTENT_METHOD_PARAMS: dict[str, tuple[str, ...]] = {
    "runtime.workspace.category.set": (*_CONTENT_WRITE, "category", "slot", "subpath", "shared", "context_files"),
    "runtime.workspace.guidance.set": (*_CONTENT_WRITE, "description", "instructions"),
    "runtime.workspace.artifacts.list": ("workspace_id",),
    "runtime.workspace.chat.share": ("workspace_id", "session_id", "shared", "credential", "client_scope"),
    "runtime.workspace.chat.fold": ("workspace_id",),
}
publish_params(WORKSPACE_CONTENT_METHOD_PARAMS)

def _inline_credential(params: dict):
    from agent_runtime.realm_membership import RealmSyncCredential
    from agent_runtime.realm_kit import RealmSyncError
    from agent_runtime.workspaces import SlotRefused

    raw = params.get("credential")
    try:
        return None if raw is None else RealmSyncCredential.parse(raw)
    except RealmSyncError as exc:
        raise SlotRefused("invalid_declaration", "credential") from exc


@method("runtime.workspace.category.set", tier=TIER_CONSOLE)
@changes("workspace_id")
@_guarded
def _category_set(params):
    from agent_runtime.workspaces import set_category

    return set_category(_workspace(params), str(params.get("category") or ""), slot=params.get("slot"),
                        subpath=params.get("subpath"), shared=params.get("shared"), issued_at=_issued_at(params),
                        context_files=params.get("context_files"), credential=_inline_credential(params))


@method("runtime.workspace.guidance.set", tier=TIER_CONSOLE)
@changes("workspace_id")
@_guarded
def _guidance_set(params):
    from agent_runtime.workspaces import set_guidance

    return set_guidance(_workspace(params), description=params.get("description"),
                        instructions=params.get("instructions"), issued_at=_issued_at(params),
                        credential=_inline_credential(params))


@method("runtime.workspace.artifacts.list", tier=TIER_CONSOLE)
@_guarded
def _artifacts_list(params):
    """The artifacts folder's names and sizes on this machine; hermes never writes there."""

    from agent_runtime.workspaces import artifacts_list

    return artifacts_list(_workspace(params))


@method("runtime.workspace.chat.share", tier=TIER_CONSOLE)
@changes("workspace_id")
@_guarded
def _chat_share(params):
    """Share one chat into the workspace's chats folder (backfill, then every turn end) or stop sharing it.
    A scoped ``client_scope`` shares only a chat its account may read (the one owner rule): sharing
    copies the transcript out, so another account's chat is refused ``conversation_owner_changed``."""

    from agent_runtime.chats import request_client_scope
    from agent_runtime.chat_history import share_owned_chat
    from agent_runtime.shared_chats import workspace_chat_export as export
    workspace_id = _workspace(params)
    credential = _inline_credential(params)
    asker = request_client_scope(params)
    session_id, shared = str(params.get("session_id") or ""), params.get("shared")
    credentials = {credential.realm_id: credential} if credential else None
    return share_owned_chat(session_id, shared, client_scope=asker,
                            share=lambda session_db: export.share_workspace_chat(
                                export.ChatHome.workspace(workspace_id), session_id, shared, session_db=session_db,
                                credentials=credentials))


@method("runtime.workspace.chat.fold", tier=TIER_CONSOLE)
@_guarded
def _chat_fold(params):
    """Fetch the workspace's chats folder to its remote tip and fold new turns into its shared store."""

    from agent_runtime.shared_chats import ChatHome
    from agent_runtime.shared_chats import fold_from_remote

    return fold_from_remote(ChatHome.workspace(_workspace(params)))
