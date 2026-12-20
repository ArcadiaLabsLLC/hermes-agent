"""Skills for every agent: finding, installing, searching and keeping them fresh, resolving each agent's skill
pointers, a workspace's skills, a realm's folder skills and sharing a local skill into a realm, and the background
review's skill changes held until you approve them.

The door of the fork feature ``skills``: upstream code, the serve's RPC methods and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door. Its modules, by part:

Installed skills
- ``prompt_index``: extract the rendered skills block for cache checks and accounting.
- ``install``: installs the shipped harness skills into the shared skills folder and checks the copy; archives a
  package instead of deleting it.
- ``inventory``: the typed snapshot of the shared skills substrate the Skills console reads.
- ``inspection``: read-only skill facts; the tool owner supplies discovery and resolution.
- ``search``: compact skill search over installed skills and the hub.
- ``external_links``: links the shared canonical skills into external agent harnesses.
- ``view_result``: the ``skill_view`` result, applied through upstream's ``transform_tool_result`` hook.

Resolution and freshness
- ``resolution``: which file backs a skill name (a duplicate is a collision, never a winner), and the preloads.
- ``pointers``: which folder a skill pointer (``local/<skill>``, ``realm/<realm>/<skill>``) names, and its skill there
  (a realm package the admission scan refuses does not resolve); the pointers in a stored skill list (a bare name
  dropped); a turn's pointer scope, inside which a pointed name resolves in its pointer's folder.
- ``root_registry``: one skill root's manifests and aliases, kept per root and rebuilt when its markdown changes.
- ``policy``: a root's provenance and whether a skill may load on this turn's surface and mode.
- ``content_hash``: a skill package's content hash (its bytes, or its content line endings aside), and the files
  it covers.
- ``frontmatter``: a manifest's parsed frontmatter, memoized by mtime and kept across processes, and a request's
  one coherent read per manifest.
- ``scan``: one directory listing with its stats, a path's resolved form, and the skill packages under a root.
- ``root_freshness``: a warm chat turn reads its skill roots from the process registry and re-walks them.
- ``freshness``: whether a skill's live copy is older than the source that ships it.
- ``activity``: evidence of skill loads, never a claim about the model's reasoning.
- ``queued``: skills queued for an agent's next turn.
- ``selection``: Binds the skill packages a persona's prompt names, and writes the prompt's line for discovering the
  rest.

Realms and workspaces
- ``workspace``: a workspace's own skills.
- ``share``: a realm's folder skills, and sharing a local skill into a realm (its folder moves, every pointer follows).
- ``refusals``: the refusal a skill write or a realm-folder read raises and its reasons.
- ``publishability``: whether a skill may leave this machine for a realm (the one share check) and each resolvable
  package's row saying so.

Background review
- ``review_prompts``: the harness agents' background skill-review prompts.
- ``review_gate``: the background review never writes a shared skill directly.
- ``review_pending``: the owner's door onto staged skill writes across the namespace's profiles.
- ``review_words``: the words the review modules share: the namespace's profile homes, the staged-write refusals,
  the writes a ``skill_manage`` call makes.
- ``review_changes``: which chat and turn a background-review skill change came from, and a skill's history.

The surface is served lazily (PEP 562, ``lazy_door``): upstream's ``agent.prompt_builder`` and
``tools.skills_tool`` import this door while the modules here import upstream code, so eager submodule
imports would close an import cycle, and most importers need one module of the twenty-five.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "activity": "agent_runtime.skills.activity",
    "add_workspace_skill": "agent_runtime.skills.workspace",
    "CORE_SKILL_POINTERS": "agent_runtime.skills.selection",
    "bind_persona_skill_selection": "agent_runtime.skills.selection",
    "persona_skill_selection_names": "agent_runtime.skills.selection",
    "pointed_skill_resolution": "agent_runtime.skills.pointers",
    "persona_skills_prompt": "agent_runtime.skills.selection",
    "skills_index_block": "agent_runtime.skills.prompt_index",
    "agent_skill_pointers": "agent_runtime.skills.workspace",
    "approve_staged": "agent_runtime.skills.review_pending",
    "archive_package": "agent_runtime.skills.install",
    "arm_review_prompts": "agent_runtime.skills.review_prompts",
    "build_publishability_rows": "agent_runtime.skills.publishability",
    "build_shared_catalog": "agent_runtime.skills.inventory",
    "build_skills_inventory": "agent_runtime.skills.inventory",
    "cached_skill_frontmatter": "agent_runtime.skills.frontmatter",
    "consume_skills_for_next_turn": "agent_runtime.skills.queued",
    "current_skill_pointers": "agent_runtime.skills.pointers",
    "current_skill_runtime_context": "agent_runtime.skills.policy",
    "external_links": "agent_runtime.skills.external_links",
    "fold_review_timing": "agent_runtime.skills.review_prompts:on_post_tool_call",
    "format_report": "agent_runtime.skills.external_links",
    "harness_required_skills_for_persona": "agent_runtime.skills.install",
    "harness_skill_destination": "agent_runtime.skills.install",
    "harness_skill_hash_absences": "agent_runtime.skills.install",
    "harness_skill_hash_mismatches": "agent_runtime.skills.install",
    "harness_skill_hash_states": "agent_runtime.skills.install",
    "harness_skill_size_overages": "agent_runtime.skills.install",
    "harness_skill_size_states": "agent_runtime.skills.install",
    "harness_skill_source": "agent_runtime.skills.install",
    "harness_skill_source_root": "agent_runtime.skills.install",
    "HARNESS_SKILLS": "agent_runtime.skills.install",
    "HarnessSkillInstallDiverged": "agent_runtime.skills.install",
    "inspection": "agent_runtime.skills.inspection",
    "install": "agent_runtime.skills.install",
    "install_and_verify_harness_skill": "agent_runtime.skills.install",
    "install_harness_skill": "agent_runtime.skills.install",
    "install_harness_skills": "agent_runtime.skills.install",
    "installed_harness_skill_hash": "agent_runtime.skills.install",
    "shipped_harness_skill_hash": "agent_runtime.skills.install",
    "inventory": "agent_runtime.skills.inventory",
    "iter_skill_packages": "agent_runtime.skills.scan",
    "link_shared_skills_into_external_harnesses": "agent_runtime.skills.external_links",
    "LinkReport": "agent_runtime.skills.external_links",
    "list_changes": "agent_runtime.skills.review_changes",
    "list_staged": "agent_runtime.skills.review_pending",
    "MAX_DOCUMENT_BYTES": "agent_runtime.skills.inspection",
    "pending_skills_for_next_turn": "agent_runtime.skills.queued",
    "publishability": "agent_runtime.skills.publishability",
    "queue_after_request_sent": "agent_runtime.skills.root_freshness",
    "queue_skills_for_next_turn": "agent_runtime.skills.queued",
    "realm_folder_skills": "agent_runtime.skills.share",
    "REASON_EXTERNAL_DIR_ONLY": "agent_runtime.skills.publishability",
    "REASON_PROFILE_LOCAL_ONLY": "agent_runtime.skills.publishability",
    "REASON_SHARED_ROOT": "agent_runtime.skills.publishability",
    "REASON_UNKNOWN_ROOT": "agent_runtime.skills.publishability",
    "record_review_skill_change": "agent_runtime.skills.review_changes:on_post_tool_call",
    "reject_staged": "agent_runtime.skills.review_pending",
    "remove_workspace_skill": "agent_runtime.skills.workspace",
    "repointed_skill_list": "agent_runtime.skills.share",
    "REPLACED_ARCHIVE_DIR_NAME": "agent_runtime.skills.install",
    "required_preload_skill_ids": "agent_runtime.skills.pointers",
    "resolution": "agent_runtime.skills.resolution",
    "resolve_skill": "agent_runtime.skills.resolution",
    "resolve_skill_pointer": "agent_runtime.skills.pointers",
    "resolve_skill_runtime_defaults": "agent_runtime.skills.policy",
    "resolve_skills": "agent_runtime.skills.resolution",
    "revalidate_served_roots": "agent_runtime.skills.root_freshness",
    "REVALIDATE_THREAD_NAME": "agent_runtime.skills.root_freshness",
    "review_changes": "agent_runtime.skills.review_changes",
    "review_prompts": "agent_runtime.skills.review_prompts",
    "review_shared_skill_write": "agent_runtime.skills.review_gate",
    "root_freshness": "agent_runtime.skills.root_freshness",
    "skill_share_plan": "agent_runtime.skills.share",
    "share_skill_into_realm": "agent_runtime.skills.share",
    "shared_skill_names": "agent_runtime.skills.external_links",
    "skill_frontmatter_runtime_compatibility": "agent_runtime.skills.policy",
    "SKILL_HASH_MATCHES": "agent_runtime.skills.install",
    "SKILL_HASH_MISMATCH": "agent_runtime.skills.install",
    "SKILL_HASH_NO_SOURCE": "agent_runtime.skills.install",
    "SKILL_HASH_NOT_INSTALLED": "agent_runtime.skills.install",
    "skill_inspection_reader": "agent_runtime.skills.inspection",
    "skill_load_evidence": "agent_runtime.skills.activity",
    "skill_load_history": "agent_runtime.skills.activity",
    "skill_manifest_compatibility": "agent_runtime.skills.policy",
    "skill_package_content_hash": "agent_runtime.skills.content_hash",
    "skill_package_sync_hash": "agent_runtime.skills.content_hash",
    "skill_pointer_folder": "agent_runtime.skills.pointers",
    "skill_pointer_scope": "agent_runtime.skills.pointers",
    "skill_pointers": "agent_runtime.skills.pointers",
    "skill_root_manifests": "agent_runtime.skills.root_registry",
    "skill_root_registry_scope": "agent_runtime.skills.root_registry",
    "skill_runtime_compatibility": "agent_runtime.skills.policy",
    "skill_runtime_scope": "agent_runtime.skills.policy",
    "skill_runtime_snapshot_metadata": "agent_runtime.skills.policy",
    "skill_search": "agent_runtime.skills.search",
    "skill_search_roots": "agent_runtime.skills.resolution",
    "SKILL_SIZE_CEILINGS": "agent_runtime.skills.install",
    "SKILL_SIZE_NO_CEILING": "agent_runtime.skills.install",
    "skill_version": "agent_runtime.skills.freshness",
    "SkillGrantReason": "agent_runtime.skills.refusals",
    "SkillGrantRefused": "agent_runtime.skills.refusals",
    "SkillInspectionError": "agent_runtime.skills.inspection",
    "SkillInstallResult": "agent_runtime.skills.install",
    "SkillPendingError": "agent_runtime.skills.review_words",
    "SkillPendingRefusal": "agent_runtime.skills.review_words",
    "SkillPreparationEpoch": "agent_runtime.skills.frontmatter",
    "SkillResolutionCandidate": "agent_runtime.skills.resolution",
    "SkillShared": "agent_runtime.skills.share",
    "stale_skill": "agent_runtime.skills.freshness",
    "stale_skills": "agent_runtime.skills.freshness",
    "sync_harness_skills": "agent_runtime.skills.install",
    "transform_skill_view_result": "agent_runtime.skills.view_result",
    "TurnRootRegistries": "agent_runtime.skills.root_freshness",
    "workspace_skills": "agent_runtime.skills.workspace",
    "WorkspaceSkills": "agent_runtime.skills.workspace",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
