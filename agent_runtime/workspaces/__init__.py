"""A workspace's records: its categories and guidance, the repositories it declares (slots) and how this machine fills them, who may read or change it, and the context an agent's turns load from its slots.

The door of the fork feature ``workspaces``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. Making, listing and managing
workspaces and realms is ``workspace-admin``'s; a project folder's reader is ``project-files``'. Its part folders:

- ``manage/``: a workspace's content (its categories, guidance and share rule) and the roster a lane working inside it
  is scoped to.
- ``slots/``: the repositories a workspace declares, how this machine clones and sets them up (the fill, the overlay, the
  recipe, the setup runs), the development worktrees cut from a slot, the slots an agent may be assigned and the
  context they load, the git remote door, and the user's line-ending config carried into Hermes's internal git.
- ``access``: The one account access rule: who may read or change a workspace or a realm, asked by every surface.
- ``announcements``: the workspace writes that keep no event of their own (slot writes, a workspace's files removed,
  its chats unshared), announced to the store listeners.
- ``locations``: Names where the workspaces feature keeps its files under the store root: each workspace's slot
  document and the worktrees cut from a slot.

The surface is served lazily (PEP 562, ``lazy_door``): the modules here import upstream code and other features'
doors, so eager submodule imports would close an import cycle; the door loads nothing until a name is read.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "BRAIN_PATH_INPUTS": "agent_runtime.workspaces.announcements",
    "CHATS_UNSHARED": "agent_runtime.workspaces.announcements",
    "_default_file_receipts": "agent_runtime.workspaces.slots.persona_slots",
    "_inside_checkout": "agent_runtime.workspaces.slots.workspace_slots",
    "addressable_roster": "agent_runtime.workspaces.manage.workspace_scope",
    "account_workspaces": "agent_runtime.workspaces.access",
    "Access": "agent_runtime.workspaces.access",
    "AccessCheck": "agent_runtime.workspaces.access",
    "AccessReader": "agent_runtime.workspaces.access",
    "Intent": "agent_runtime.workspaces.access",
    "OPERATOR": "agent_runtime.workspaces.access",
    "Readable": "agent_runtime.workspaces.access",
    "WorkspaceAccessUnknown": "agent_runtime.workspaces.access",
    "workspace_permitted": "agent_runtime.workspaces.access",
    "all_runs": "agent_runtime.workspaces.slots.workspace_slot_runs",
    "apply_slot_env_overlay": "agent_runtime.workspaces.slots.workspace_slot_overlay",
    "artifacts_list": "agent_runtime.workspaces.manage.workspace_categories",
    "authorized_roots_bound_here": "agent_runtime.workspaces.slots.workspace_slot_fills",
    "bind": "agent_runtime.workspaces.slots.workspace_slot_here",
    "bind_spawn_cwd": "agent_runtime.workspaces.slots.workspace_slot_overlay",
    "bound_path": "agent_runtime.workspaces.slots.workspace_slot_fills",
    "BoundSlot": "agent_runtime.workspaces.slots.workspace_slot_fills",
    "CATEGORIES": "agent_runtime.workspaces.slots.workspace_slots",
    "category": "agent_runtime.workspaces.slots.workspace_slots",
    "category_context": "agent_runtime.workspaces.manage.workspace_categories",
    "CategoryContext": "agent_runtime.workspaces.manage.workspace_categories",
    "CHECKOUT_MATCHES": "agent_runtime.workspaces.slots.workspace_slots_probe",
    "CHECKOUT_NOT_A_REPO": "agent_runtime.workspaces.slots.workspace_slots_probe",
    "CHECKOUT_REMOTE_MISMATCH": "agent_runtime.workspaces.slots.workspace_slots_probe",
    "clone_slot": "agent_runtime.workspaces.slots.workspace_slot_setup",
    "create_slot": "agent_runtime.workspaces.slots.workspace_slot_setup",
    "declare_one_slot": "agent_runtime.workspaces.slots.workspace_slots",
    "DEFAULT_AGENTS_HAS_OWN_CONTENT": "agent_runtime.workspaces.slots.persona_slots",
    "default_board_slot": "agent_runtime.workspaces.manage.workspace_categories",
    "default_context_choice": "agent_runtime.workspaces.slots.persona_slots",
    "DOCUMENTS": "agent_runtime.workspaces.slots.workspace_slots",
    "effective_workspace_id": "agent_runtime.workspaces.manage.workspace_scope",
    "enforce_share_rule": "agent_runtime.workspaces.slots.workspace_slots",
    "env_overlay": "agent_runtime.workspaces.slots.workspace_slot_overlay",
    "exact_scoped_instance_ids": "agent_runtime.workspaces.manage.workspace_scope",
    "fill_shape": "agent_runtime.workspaces.slots.workspace_slot_env",
    "GUIDANCE": "agent_runtime.workspaces.slots.workspace_slots",
    "GUIDANCE_MAX_CHARS": "agent_runtime.workspaces.manage.workspace_categories",
    "install_id": "agent_runtime.workspaces.slots.workspace_slot_machine",
    "known_machine_id": "agent_runtime.workspaces.slots.workspace_slot_machine",
    "lane_workspace": "agent_runtime.workspaces.manage.workspace_scope",
    "LaneWorkspace": "agent_runtime.workspaces.manage.workspace_scope",
    "live_slots": "agent_runtime.workspaces.slots.workspace_slots",
    "load_category_context": "agent_runtime.workspaces.manage.workspace_categories",
    "load_document": "agent_runtime.workspaces.slots.workspace_slots",
    "load_document_from": "agent_runtime.workspaces.slots.workspace_slots",
    "load_slot_context": "agent_runtime.workspaces.slots.persona_slots",
    "machine_id": "agent_runtime.workspaces.slots.workspace_slot_machine",
    "MACHINE_SLOT_ENV_FILENAME": "agent_runtime.workspaces.slots.workspace_slot_env",
    "MACHINE_SLOT_RUNS_FILENAME": "agent_runtime.workspaces.slots.workspace_slot_runs",
    "normalize_declaration": "agent_runtime.workspaces.slots.workspace_slots",
    "persona_slots": "agent_runtime.workspaces.slots.persona_slots",
    "binding_machines": "agent_runtime.workspaces.slots.workspace_slot_machine",
    "default_clone_paths": "agent_runtime.workspaces.slots.workspace_slot_clone_home",
    "default_context_files": "agent_runtime.workspaces.slots.persona_slots",
    "OVERRIDE_TOGGLE_FILES": "agent_runtime.workspaces.slots.persona_slots",
    "bound_slot_path": "agent_runtime.workspaces.slots.persona_slots",
    "context_files_override": "agent_runtime.workspaces.slots.persona_slots",
    "resolve_primary": "agent_runtime.workspaces.slots.persona_slots",
    "porcelain_blocks": "agent_runtime.workspaces.slots.slot_worktrees",
    "PROBE_MISSING": "agent_runtime.workspaces.slots.workspace_slots_probe",
    "PROBE_SET": "agent_runtime.workspaces.slots.workspace_slots_probe",
    "PROBE_UNKNOWN": "agent_runtime.workspaces.slots.workspace_slots_probe",
    "read_recipe": "agent_runtime.workspaces.slots.workspace_slot_repo_recipe",
    "readiness": "agent_runtime.workspaces.slots.workspace_slot_recipe",
    "realm_workspace_ids": "agent_runtime.workspaces.slots.workspace_slots",
    "REASON_INVALID_DECLARATION": "agent_runtime.workspaces.slots.workspace_slots",
    "REASON_INVALID_SLOT_NAME": "agent_runtime.workspaces.slots.workspace_slots",
    "REASON_MACHINE_UNIDENTIFIED": "agent_runtime.workspaces.slots.workspace_slots",
    "REASON_REALM_PUBLISH_DENIED": "agent_runtime.workspaces.slots.workspace_slots",
    "REASON_SLOT_NOT_DECLARED": "agent_runtime.workspaces.slots.workspace_slots",
    "REASON_WORKSPACE_NOT_FOUND": "agent_runtime.workspaces.slots.workspace_slots",
    "recipe_items": "agent_runtime.workspaces.slots.workspace_slots_probe",
    "release_spawn_cwd": "agent_runtime.workspaces.slots.workspace_slot_overlay",
    "report": "agent_runtime.workspaces.slots.workspace_slots_probe",
    "report_namespace": "agent_runtime.workspaces.slots.workspace_slot_machine",
    "repos_root": "agent_runtime.workspaces.slots.workspace_slot_clone_home",
    "require_publish_right": "agent_runtime.workspaces.slots.workspace_slots",
    "require_workspace": "agent_runtime.workspaces.slots.workspace_slots",
    "resolve_slot": "agent_runtime.workspaces.slots.workspace_slots",
    "run_step": "agent_runtime.workspaces.slots.workspace_slot_setup",
    "runs_path": "agent_runtime.workspaces.slots.workspace_slot_runs",
    "secret_keys": "agent_runtime.workspaces.slots.workspace_slots",
    "set_category": "agent_runtime.workspaces.manage.workspace_categories",
    "set_guidance": "agent_runtime.workspaces.manage.workspace_categories",
    "set_recipe": "agent_runtime.workspaces.slots.workspace_slot_recipe_store",
    "set_slot_env": "agent_runtime.workspaces.slots.workspace_slot_here",
    "set_slot_fill": "agent_runtime.workspaces.slots.workspace_slot_env",
    "settle_runs": "agent_runtime.workspaces.slots.workspace_slot_setup",
    "show_recipe": "agent_runtime.workspaces.slots.workspace_slot_setup",
    "show_script": "agent_runtime.workspaces.slots.workspace_slot_recipe_store",
    "slot_census": "agent_runtime.workspaces.slots.workspace_slot_fills",
    "slot_context_for_prompt": "agent_runtime.workspaces.slots.persona_slots",
    "slot_env_path": "agent_runtime.workspaces.slots.workspace_slot_env",
    "slot_env_scope": "agent_runtime.workspaces.slots.workspace_slot_overlay",
    "slot_fill": "agent_runtime.workspaces.slots.workspace_slot_env",
    "slot_for_path": "agent_runtime.workspaces.slots.workspace_slot_fills",
    "slot_recipe": "agent_runtime.workspaces.slots.workspace_slot_repo_recipe",
    "slot_revision": "agent_runtime.workspaces.slots.workspace_slots",
    "slot_worktrees": "agent_runtime.workspaces.slots.slot_worktrees",
    "slot_worktrees_path": "agent_runtime.workspaces.locations",
    "SlotBinding": "agent_runtime.workspaces.slots.workspace_slot_overlay",
    "SlotCensus": "agent_runtime.workspaces.slots.workspace_slot_fills",
    "SlotContext": "agent_runtime.workspaces.slots.persona_slots",
    "SlotEnvRefused": "agent_runtime.workspaces.slots.workspace_slot_env",
    "SlotRefused": "agent_runtime.workspaces.slots.workspace_slots",
    "source_controlled": "agent_runtime.workspaces.slots.workspace_slots",
    "spawning_registry": "agent_runtime.workspaces.slots.workspace_slot_setup",
    "stamp_epoch": "agent_runtime.workspaces.slots.workspace_slots",
    "stamp_horizon": "agent_runtime.workspaces.slots.workspace_slots",
    "stamp_in_future": "agent_runtime.workspaces.slots.workspace_slots",
    "start_turn_observation": "agent_runtime.workspaces.slots.slot_worktrees",
    "STATUS_NEEDS_SETUP": "agent_runtime.workspaces.slots.workspace_slots_probe",
    "STATUS_NOT_CLONED": "agent_runtime.workspaces.slots.workspace_slots_probe",
    "STATUS_PATH_MISSING": "agent_runtime.workspaces.slots.workspace_slots_probe",
    "STATUS_READY": "agent_runtime.workspaces.slots.workspace_slots_probe",
    "STATUS_UNKNOWN": "agent_runtime.workspaces.slots.workspace_slots_probe",
    "SUPERSEDED_BY_ASSIGNMENT": "agent_runtime.workspaces.slots.persona_slots",
    "text_carries_credential": "agent_runtime.workspaces.slots.workspace_slot_recipe",
    "this_platform": "agent_runtime.workspaces.slots.workspace_slot_repo_recipe",
    "unbind": "agent_runtime.workspaces.slots.workspace_slot_here",
    "visible_slots": "agent_runtime.workspaces.slots.persona_slots",
    "watch_run": "agent_runtime.workspaces.slots.workspace_slot_setup",
    "workspace_scope": "agent_runtime.workspaces.manage.workspace_scope",
    "workspace_slot_env": "agent_runtime.workspaces.slots.workspace_slot_env",
    "workspace_slot_repo_recipe": "agent_runtime.workspaces.slots.workspace_slot_repo_recipe",
    "workspace_slot_runs": "agent_runtime.workspaces.slots.workspace_slot_runs",
    "workspace_slot_setup": "agent_runtime.workspaces.slots.workspace_slot_setup",
    "workspace_slots": "agent_runtime.workspaces.slots.workspace_slots",
    "workspace_slots_dir": "agent_runtime.workspaces.locations",
    "workspace_slots_path": "agent_runtime.workspaces.locations",
    "workspace_slots_probe": "agent_runtime.workspaces.slots.workspace_slots_probe",
    "write_document": "agent_runtime.workspaces.slots.workspace_slots",
    "WORKSPACE_FILES_REMOVED": "agent_runtime.workspaces.announcements",
    "_fresh_document": "agent_runtime.workspaces.slots.workspace_slots",
    "apply_declared_set": "agent_runtime.workspaces.slots.workspace_slots",
    "placements_by_workspace": "agent_runtime.workspaces.manage.workspace_scope",
    "snapshot_slots": "agent_runtime.workspaces.slots.workspace_slot_fills",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
